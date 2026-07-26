"""
actions.py

One handler function per branch, each returning a dict matching the
branch-specific columns in db.py. Separate functions instead of a single
if/elif dispatcher so each branch's logic stays independently readable.
"""

import os
from datetime import datetime
from groq import Groq
from db import now_plus, assign_agent

# Fixed queue name for escalation — deliberately centralized rather than
# categorized like complaint/service_request, since escalations are urgent
# by definition and benefit from a single senior desk rather than being
# split by category.
QUEUE_BY_TYPE = {
    "escalation": "Escalation Desk",
}


def _assign_queue_and_agent(classification: dict, branch_result: dict) -> dict:
    """
    Runs after branch-specific logic, for every branch — centralized here
    rather than duplicated in each handler, so none of the already-tested
    branch functions needed to change.
    """
    if classification["needs_review"]:
        queue = "Manual Classification Queue"
    elif classification["type"] == "service_request":
        queue = None if branch_result.get("auto_resolved") else branch_result.get("department")
    elif classification["type"] == "complaint":
        queue = branch_result.get("department")  # now content-based, same as service_request
    elif classification["type"] == "general_enquiry":
        queue = None  # auto-resolved — no human queue needed
    else:
        queue = QUEUE_BY_TYPE.get(classification["type"])

    if queue:
        agent = assign_agent(queue)
        branch_result["assigned_queue"] = queue
        branch_result["assigned_agent"] = agent
        branch_result.setdefault("actions_taken", []).append(
            f"Assigned to {agent} ({queue})" if agent else f"Routed to {queue} (no active agent found)"
        )
    else:
        branch_result["assigned_queue"] = None
        branch_result["assigned_agent"] = None

    return branch_result

# Rule-based department routing — deterministic lookup, not an LLM call.
DEPARTMENT_MAP = {
    "address_change": "Logistics",
    "cancellation": "Billing",
    "password_reset": "Account Security",
    "plan_upgrade": "Sales",
    "other": "General Operations",
}

# Hardcoded FAQ knowledge base for the general enquiry branch.
FAQ_KB = {
    "shipping": "We ship internationally to most countries. Rates vary by destination and are calculated at checkout.",
    "support_hours": "Customer support is available Monday-Saturday, 9 AM - 8 PM. Limited support on Sundays.",
    "payment_methods": "We accept all major credit/debit cards, UPI, and net banking.",
    "loyalty_program": "Our loyalty program offers points on every purchase, redeemable for discounts on future orders.",
    "other": "Thanks for your question — a team member will follow up with specific details.",
}

# Complaint category -> department routing. Reuses the same department names
# as service_request (Billing, Logistics) where the underlying team is the
# same one handling that function, rather than inventing a parallel taxonomy.
COMPLAINT_DEPARTMENT_MAP = {
    "billing": "Billing",
    "delivery": "Logistics",
    "product_quality": "Product Quality Team",
    "other": "Complaints Queue",
}


def _get_client():
    return Groq(api_key=os.environ.get("GROQ_API_KEY"))


def _product_context(product):
    """
    Returns a short prompt fragment naming the product, or empty string if
    none was specified. Deliberately NOT fed into the core classifier — only
    into message generation and category/routing calls, so the already-
    validated type/urgency/sentiment/confidence decision stays untouched.
    """
    if product and product != "Not product-specific / Other":
        return f" This request concerns: {product}."
    return ""


def handle_complaint(request_text: str, classification: dict, product: str = None) -> dict:
    """
    Actions: 1) classify complaint category for department routing
             2) generate acknowledgement  3) set escalation flag
             4) priority log entry (implicit via db columns)  5) 2-hour follow-up
    """
    client = _get_client()
    product_note = _product_context(product)

    category_prompt = f"""Classify what this complaint is primarily about:
- billing: charges, payments, refunds, subscription costs
- delivery: shipping, delivery delays, package condition, logistics
- product_quality: the product itself is defective, broken, or doesn't work
- other: staff behavior, general dissatisfaction, or anything not clearly one of the above
{product_note}

Respond with ONLY the category word.

Complaint: "{request_text}" """

    category_response = client.chat.completions.create(
        model="llama-3.3-70b-versatile",  # routing-critical — stays on the larger model
        messages=[{"role": "user", "content": category_prompt}],
        temperature=0.1,
    )
    category = category_response.choices[0].message.content.strip().lower()
    if category not in COMPLAINT_DEPARTMENT_MAP:
        category = "other"
    department = COMPLAINT_DEPARTMENT_MAP[category]

    sentiment = classification.get("sentiment", "neutral")
    tone_note = {
        "angry": "The customer sounds angry — open with a genuine, specific apology before anything else.",
        "frustrated": "The customer sounds frustrated — acknowledge the inconvenience clearly, don't sound scripted.",
        "neutral": "The customer's tone is calm — a professional, straightforward acknowledgement is appropriate.",
    }.get(sentiment, "")

    ack_prompt = f"""Write a brief, empathetic acknowledgement message (2-3 sentences)
for a customer who submitted this complaint. Do not make promises about specific
resolution times or refund amounts. Just acknowledge and reassure a human will follow up.
{tone_note}{product_note} If a product is named above, refer to it naturally in the message.

Respond with EXACTLY ONE message and nothing else. Do not provide alternatives,
options, or multiple drafts. Do not add labels like "Alternatively" or "Or".
Output only the message text itself, no preamble.

Complaint: "{request_text}" """

    response = client.chat.completions.create(
        model="llama-3.1-8b-instant",  # message generation only, not routing-critical — save 70B quota
        messages=[{"role": "user", "content": ack_prompt}],
        temperature=0.4,
    )
    message = response.choices[0].message.content.strip()

    # Urgency-based escalation flag, on top of the type classification.
    is_escalation_flagged = classification["urgency"] in ("high", "critical")

    # Distinct escalation notification artifact — separate from the customer-facing
    # acknowledgement. Templated, not LLM-generated: this is a structured internal
    # note, not creative writing, so a template is both cheaper and more reliable.
    escalation_notification = None
    if is_escalation_flagged:
        product_tag = f" | Product: {product}" if product and product != "Not product-specific / Other" else ""
        escalation_notification = (
            f"[ESCALATION] Complaint routed to senior handler. "
            f"Urgency: {classification['urgency']} | Sentiment: {sentiment}{product_tag} | "
            f"Flagged at intake, awaiting senior review."
        )

    return {
        "generated_message": message,
        "escalation_flag": int(is_escalation_flagged),
        "escalation_notification": escalation_notification,
        "follow_up_due_at": now_plus(2),
        "department": department,
        "actions_taken": [
            f"Complaint category classified: {category} \u2192 {department}",
            "Generated acknowledgement message" + (f" (tone adjusted for {sentiment} sentiment)" if sentiment != "neutral" else ""),
            f"Escalation flag set: {is_escalation_flagged}" + (" — escalation notification generated" if is_escalation_flagged else ""),
            "Logged to priority log",
            "Follow-up reminder set for +2 hours",
        ],
    }


def handle_general_enquiry(request_text: str, classification: dict, product: str = None) -> dict:
    """
    Actions: 1) classify sub-topic  2) look up FAQ answer  3) mark resolved.
    Pulls the answer from a fixed KB rather than generating free text.
    """
    client = _get_client()
    topic_prompt = f"""Classify this customer question into exactly one topic. Use these
precise definitions — only choose a topic if the question clearly matches its scope:

- shipping: delivery times, shipping costs, international shipping, tracking
- support_hours: when customer support is available/open
- payment_methods: what payment types are accepted (cards, UPI, etc.)
- loyalty_program: the points/rewards program specifically — NOT general discounts,
  promotions, or student/senior/military discounts, which do not belong to any
  fixed topic here
- other: anything that doesn't clearly and specifically match one of the above —
  including discounts, promotions, general policy questions, or anything ambiguous.
  When in doubt, choose "other" rather than forcing a loose match.

Respond with ONLY the topic word, nothing else.

Question: "{request_text}" """

    response = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[{"role": "user", "content": topic_prompt}],
        temperature=0.1,
    )
    sub_topic = response.choices[0].message.content.strip().lower()
    if sub_topic not in FAQ_KB:
        sub_topic = "other"

    answer = FAQ_KB[sub_topic]

    return {
        "generated_message": answer,
        "sub_topic": sub_topic,
        "resolved_status": "resolved",
        "actions_taken": [
            f"Sub-topic classified: {sub_topic}",
            "Answer retrieved from FAQ knowledge base",
            "Marked resolved",
        ],
    }


def handle_service_request(request_text: str, classification: dict, product: str = None) -> dict:
    """
    Actions: 1) LLM-extract structured details  2) rule-based department lookup
             3) generate confirmation  4) set SLA timer (24h)
    """
    client = _get_client()
    product_note = _product_context(product)
    extract_prompt = f"""Extract structured details from this service request.
Respond ONLY with JSON in this shape:
{{"request_category": "<one of: address_change, cancellation, password_reset, plan_upgrade, other>",
  "summary": "<one sentence summary of what the customer needs>"}}
{product_note}

Request: "{request_text}" """

    response = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[{"role": "user", "content": extract_prompt}],
        response_format={"type": "json_object"},
        temperature=0.1,
    )
    import json
    extracted = json.loads(response.choices[0].message.content)
    category = extracted.get("request_category", "other")
    department = DEPARTMENT_MAP.get(category, "General Operations")

    # Simple, low-risk account actions are auto-resolved without a human queue —
    # deliberately narrow: only categories with no security or payment exposure.
    # password_reset and plan_upgrade still route to a human.
    AUTO_RESOLVABLE = {"cancellation", "address_change"}

    if category in AUTO_RESOLVABLE:
        summary = extracted.get("summary", request_text)
        product_line = f" (Product: {product})" if product and product != "Not product-specific / Other" else ""
        confirmation = (
            f"Your request has been processed: {summary}{product_line} "
            f"This update is now complete. If you need further assistance, please contact us."
        )
        return {
            "generated_message": confirmation,
            "extracted_details": extracted,
            "department": department,
            "auto_resolved": True,
            "actions_taken": [
                f"Extracted details: {summary}",
                f"Auto-resolved ({category}) — no human queue required",
                "Generated confirmation message (templated, not LLM-generated)",
            ],
        }

    urgency = classification.get("urgency", "medium")
    is_priority = urgency in ("high", "critical")
    sla_hours = 4 if urgency == "critical" else (8 if urgency == "high" else 24)

    confirm_prompt = f"""Write a brief confirmation message (2 sentences) telling the
customer their request has been received and routed to {department}.
{"This has been flagged as a priority request given its urgency — reflect that appropriately in tone." if is_priority else ""}{product_note} If a product is named above, refer to it naturally.

Respond with EXACTLY ONE message and nothing else. Do not provide alternatives,
options, or multiple drafts. Do not add labels like "Alternatively" or "Or".
Output only the message text itself, no preamble.

Request summary: "{extracted.get('summary', request_text)}" """
    confirm_response = client.chat.completions.create(
        model="llama-3.1-8b-instant",  # message generation only, not routing-critical — save 70B quota
        messages=[{"role": "user", "content": confirm_prompt}],
        temperature=0.4,
    )
    confirmation = confirm_response.choices[0].message.content.strip()

    return {
        "generated_message": confirmation,
        "extracted_details": extracted,
        "department": department,
        "sla_deadline": now_plus(sla_hours),
        "priority_routing_flag": int(is_priority),
        "auto_resolved": False,
        "actions_taken": [
            f"Extracted details: {extracted.get('summary', 'n/a')}",
            f"Routed to department: {department}" + (" (priority routing)" if is_priority else ""),
            "Generated confirmation message",
            f"SLA timer set for +{sla_hours} hours" + (" (shortened for high/critical urgency)" if is_priority else ""),
        ],
    }


def handle_escalation(request_text: str, classification: dict, product: str = None) -> dict:
    """
    Actions: 1) flag for human review  2) urgent draft acknowledgement
             3) simulated supervisor notification  4) pause auto-resolution
    """
    client = _get_client()
    product_note = _product_context(product)
    urgent_prompt = f"""Write an urgent, serious-toned draft acknowledgement (2-3 sentences)
for this critical customer issue. Convey that this has been flagged for immediate
human attention. Do not promise a specific resolution.{product_note}

Respond with EXACTLY ONE message and nothing else. Do not provide alternatives,
options, or multiple drafts. Do not add labels like "Alternatively" or "Or".
Output only the message text itself, no preamble.

Issue: "{request_text}" """

    response = client.chat.completions.create(
        model="llama-3.1-8b-instant",  # message generation only, not routing-critical — save 70B quota
        messages=[{"role": "user", "content": urgent_prompt}],
        temperature=0.3,
    )
    message = response.choices[0].message.content.strip()

    # Simulated notification — doesn't hit a real system, logged as its own event.
    supervisor_note = f"[SIMULATED] Supervisor notified at {datetime.now().isoformat()} for escalation."

    return {
        "generated_message": message,
        "human_review_flag": 1,
        "supervisor_notified": 1,
        "auto_resolution_paused": 1,
        "actions_taken": [
            "Flagged for human review",
            "Generated urgent draft acknowledgement",
            supervisor_note,
            "Auto-resolution paused",
        ],
    }


def handle_needs_review(request_text: str, classification: dict, product: str = None) -> dict:
    """
    Low confidence or classification failure. Minimal by design — no
    LLM-generated message, no branch-specific action sequence.
    """
    return {
        "generated_message": None,
        "actions_taken": [
            f"Routed to human review: {classification.get('review_reason', 'unspecified')}",
            "No automated action taken — awaiting manual classification",
        ],
    }


def route_and_execute(request_text: str, classification: dict, product: str = None) -> dict:
    """Single entry point the UI calls — dispatches to the right handler."""
    if classification["needs_review"]:
        result = handle_needs_review(request_text, classification, product)
        return _assign_queue_and_agent(classification, result)

    handlers = {
        "complaint": handle_complaint,
        "general_enquiry": handle_general_enquiry,
        "service_request": handle_service_request,
        "escalation": handle_escalation,
    }
    handler = handlers[classification["type"]]
    result = handler(request_text, classification, product)
    return _assign_queue_and_agent(classification, result)