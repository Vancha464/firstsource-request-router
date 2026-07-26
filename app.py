"""
app.py — Streamlit interface for the request classifier/router.

Pipeline: classify -> route to branch handler -> execute actions -> log -> display.
The needs_review check happens before the branch router, not inside it —
low-confidence classifications don't have a reliable type to route on.

Run: streamlit run app.py
"""

import streamlit as st
from dotenv import load_dotenv
from classifier import classify_request
from actions import route_and_execute
from db import init_db, log_request, get_all_requests, get_priority_queue, update_resolution

load_dotenv()
init_db()

st.set_page_config(page_title="Digital-First Request Router", layout="centered")

st.title("Digital-First Request Router")
st.caption("Full pipeline: classify -> route -> execute branch actions -> log")

PRODUCTS = [
    "NovaBook Pro Laptop",
    "AudioWave Wireless Earbuds",
    "HomeSync Smart Hub",
    "Premium Membership Plan",
    "Express Shipping Add-on",
    "Not product-specific / Other",
]

col_a, col_b = st.columns(2)
with col_a:
    customer_name = st.text_input("Customer name")
    customer_phone = st.text_input("Phone number", placeholder="+91 98765 43210")
with col_b:
    customer_email = st.text_input("Email address", placeholder="customer@example.com")

selected_product = st.selectbox("Product/service this request concerns", PRODUCTS)

request_text = st.text_area(
    "Incoming request text",
    height=120,
    placeholder="Paste or type a customer request here...",
)

if st.button("Process Request", type="primary"):
    if not request_text.strip():
        st.warning("Enter some request text first.")
    elif not customer_name.strip() or not customer_phone.strip() or not customer_email.strip():
        st.warning("Name, phone number, and email are required to raise a ticket.")
    else:
        with st.spinner("Classifying..."):
            classification = classify_request(request_text)

        with st.spinner("Executing branch actions..."):
            branch_result = route_and_execute(request_text, classification, selected_product)

        contact = {
            "name": customer_name.strip(),
            "phone": customer_phone.strip(),
            "email": customer_email.strip(),
            "product": selected_product,
        }
        log_request(request_text, classification, branch_result, contact)

        # --- Display ---
        if classification["needs_review"]:
            st.warning(f"⚠️ NEEDS HUMAN REVIEW — {classification['review_reason']}")
        else:
            branch_labels = {
                "complaint": "🔴 Complaint",
                "general_enquiry": "🔵 General Enquiry",
                "service_request": "🟡 Service Request",
                "escalation": "🚨 Escalation",
            }
            st.success(f"Routed to: {branch_labels.get(classification['type'], classification['type'])}")

        col1, col2, col3, col4, col5 = st.columns(5)
        col1.metric("Type", classification["type"])
        col2.metric("Urgency", classification["urgency"])
        col3.metric("Sentiment", classification.get("sentiment", "n/a"))
        col4.metric("Language", classification.get("language", "n/a"))
        conf = classification.get("confidence")
        col5.metric("Confidence", f"{conf:.2f}" if isinstance(conf, (int, float)) else "N/A")

        st.markdown("**Actions taken:**")
        for action in branch_result.get("actions_taken", []):
            st.markdown(f"- {action}")

        if branch_result.get("assigned_queue"):
            qcol1, qcol2 = st.columns(2)
            qcol1.metric("Assigned Queue", branch_result["assigned_queue"])
            qcol2.metric("Assigned Agent", branch_result.get("assigned_agent") or "Unassigned")

        if branch_result.get("generated_message"):
            st.markdown("**Generated message:**")
            st.info(branch_result["generated_message"])

        if branch_result.get("escalation_notification"):
            st.markdown("**Escalation notification:**")
            st.error(branch_result["escalation_notification"])

        # Branch-specific fields, shown only when present
        extra_fields = {k: v for k, v in branch_result.items()
                         if k not in ("generated_message", "actions_taken", "escalation_notification") and v is not None}
        if extra_fields:
            with st.expander("Branch-specific data"):
                st.json(extra_fields)

        with st.expander("Raw classifier output (debug)"):
            st.json(classification)

st.divider()
st.subheader("Priority Router Queue")
st.caption("What a human agent should look at next — needs-review items first, then by urgency, then oldest first. General enquiries excluded (auto-resolved).")
queue = get_priority_queue()
if queue:
    URGENCY_ICON = {"critical": "🔴", "high": "🟠", "medium": "🟡", "low": "🟢", "unknown": "⚪"}
    for r in queue:
        if r["needs_review"]:
            icon = "⚠️"
        elif r.get("sentiment") == "angry":
            icon = "😠"  # sentiment overrides urgency color for visibility
        else:
            icon = URGENCY_ICON.get(r["urgency"], "⚪")
        sentiment_tag = f" · {r['sentiment']}" if r.get("sentiment") and r["sentiment"] != "neutral" else ""
        assignment_tag = f" \u2192 {r['assigned_queue']} ({r['assigned_agent']})" if r.get("assigned_queue") else ""
        st.markdown(f"{icon} **{r['type']}** ({r['urgency']}{sentiment_tag}) — {r['request_text'][:80]}{assignment_tag}")
else:
    st.caption("Queue is empty.")

st.divider()
st.subheader("Dashboard")
rows = get_all_requests()
if rows:
    from collections import Counter

    type_counts = Counter(r["type"] for r in rows)
    urgency_counts = Counter(r["urgency"] for r in rows)
    review_count = sum(1 for r in rows if r["needs_review"])
    total = len(rows)

    dcol1, dcol2, dcol3 = st.columns(3)
    dcol1.metric("Total Processed", total)
    dcol2.metric("Needs Review Rate", f"{review_count}/{total} ({review_count/total:.0%})")
    dcol3.metric("Distinct Types Seen", len(type_counts))

    dchart1, dchart2 = st.columns(2)
    with dchart1:
        st.caption("Requests by type")
        max_count = max(type_counts.values()) if type_counts else 1
        for t, count in sorted(type_counts.items(), key=lambda x: -x[1]):
            st.markdown(f"**{t}** — {count}")
            st.progress(count / max_count)
    with dchart2:
        st.caption("Requests by urgency")
        max_u = max(urgency_counts.values()) if urgency_counts else 1
        for u, count in sorted(urgency_counts.items(), key=lambda x: -x[1]):
            st.markdown(f"**{u}** — {count}")
            st.progress(count / max_u)
else:
    st.caption("No data yet — process a few requests to populate the dashboard.")

st.divider()
st.subheader("Audit Trail")
rows = get_all_requests()
if rows:
    st.caption(f"{len(rows)} requests logged")
    table_lines = ["| Time | Type | Urgency | Queue | Status | Review? | Text |", "|---|---|---|---|---|---|---|"]
    for r in rows:
        review_mark = "⚠️" if r["needs_review"] else ""
        text_preview = r["request_text"][:50].replace("|", "-")
        queue_display = r["assigned_queue"] or "\u2014"
        table_lines.append(f"| {r['timestamp'][:19]} | {r['type']} | {r['urgency']} | {queue_display} | {r['resolution_status']} | {review_mark} | {text_preview} |")
    st.markdown("\n".join(table_lines))

    with st.expander("View full request details (customer info, agent, resolution)"):
        for r in rows:
            review_note = " \u2014 needs review" if r["needs_review"] else ""
            st.markdown(f"**#{r['id']} \u00b7 {r['timestamp'][:19]} \u00b7 {r['type']} \u00b7 {r['urgency']}{review_note}**")
            st.markdown(f"> {r['request_text']}")
            st.markdown(
                f"Customer: {r['customer_name'] or '\u2014'} \u00b7 {r['customer_phone'] or '\u2014'} \u00b7 "
                f"{r['customer_email'] or '\u2014'} \u00b7 Product: {r['product'] or '\u2014'}"
            )
            st.markdown(f"Queue: {r['assigned_queue'] or '\u2014'} \u00b7 Agent: {r['assigned_agent'] or '\u2014'}")
            st.markdown(f"Resolution: **{r['resolution_status']}**" + (f" \u2014 {r['resolution_notes']}" if r["resolution_notes"] else ""))
            st.markdown("---")

    st.divider()
    st.subheader("Update Resolution")
    st.caption("Record what an agent did after working a request \u2014 not part of the automated pipeline.")

    updatable = [r for r in rows if r["assigned_queue"]]  # only queued (human-handled) requests need this
    if updatable:
        options = {f"#{r['id']} \u2014 {r['type']} \u00b7 {r['assigned_queue']} \u00b7 {r['request_text'][:40]}": r["id"] for r in updatable}
        selected_label = st.selectbox("Select a request", list(options.keys()))
        selected_id = options[selected_label]
        current = next(r for r in updatable if r["id"] == selected_id)

        status_options = ["Open", "In Progress", "Resolved", "Escalated Further"]
        current_index = status_options.index(current["resolution_status"]) if current["resolution_status"] in status_options else 0
        new_status = st.selectbox("Status", status_options, index=current_index)
        new_notes = st.text_area("Resolution notes", value=current["resolution_notes"] or "", height=80)

        if st.button("Save Resolution"):
            update_resolution(selected_id, new_status, new_notes.strip() or None)
            st.success(f"Updated #{selected_id} to {new_status}.")
            st.rerun()
    else:
        st.caption("No human-queued requests yet \u2014 process a request that isn't auto-resolved to use this.")
else:
    st.caption("No requests logged yet.")