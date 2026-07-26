"""
test_db.py

Tests the logging layer in isolation, no API key required. Verifies:
- table creation works
- a row from each branch type can be inserted without error
- branch-specific fields actually differ between rows (the real distinctness check)

Run: python test_db.py
"""

from db import init_db, log_request, get_all_requests, DB_PATH
import os

# Start clean each run so results are easy to read
if DB_PATH.exists():
    os.remove(DB_PATH)

init_db()

# Simulate one row per branch, using realistic branch_result shapes
log_request(
    "My order arrived broken", 
    {"type": "complaint", "urgency": "high", "confidence": 0.9, "needs_review": False},
    {"generated_message": "Sorry to hear that...", "escalation_flag": 1, "follow_up_due_at": "2026-07-25T10:00:00", "actions_taken": ["ack", "flag set"]}
)

log_request(
    "What are your hours?",
    {"type": "general_enquiry", "urgency": "low", "confidence": 0.95, "needs_review": False},
    {"generated_message": "We're open Mon-Sat...", "sub_topic": "support_hours", "resolved_status": "resolved", "actions_taken": ["classified", "resolved"]}
)

log_request(
    "Please cancel my plan",
    {"type": "service_request", "urgency": "medium", "confidence": 0.9, "needs_review": False},
    {"generated_message": "Confirmed...", "department": "Billing", "sla_deadline": "2026-07-26T10:00:00", "extracted_details": {"category": "cancellation"}, "actions_taken": ["routed", "confirmed"]}
)

log_request(
    "Urgent safety issue",
    {"type": "escalation", "urgency": "critical", "confidence": 0.95, "needs_review": False},
    {"generated_message": "This has been flagged...", "human_review_flag": 1, "supervisor_notified": 1, "auto_resolution_paused": 1, "actions_taken": ["flagged", "notified"]}
)

log_request(
    "hey any update",
    {"type": "needs_review", "urgency": "unknown", "confidence": 0.7, "needs_review": True},
    {"generated_message": None, "actions_taken": ["routed to review"]}
)

rows = get_all_requests()
assert len(rows) == 5, f"Expected 5 rows, got {len(rows)}"

# The actual distinctness check: confirm each branch populated DIFFERENT columns
complaint_row = next(r for r in rows if r["type"] == "complaint")
enquiry_row = next(r for r in rows if r["type"] == "general_enquiry")
service_row = next(r for r in rows if r["type"] == "service_request")
escalation_row = next(r for r in rows if r["type"] == "escalation")

assert complaint_row["escalation_flag"] == 1 and complaint_row["department"] is None
assert enquiry_row["sub_topic"] == "support_hours" and enquiry_row["escalation_flag"] is None
assert service_row["department"] == "Billing" and service_row["human_review_flag"] is None
assert escalation_row["human_review_flag"] == 1 and escalation_row["sub_topic"] is None

print("PASS: all 5 branch types logged correctly")
print("PASS: branch-specific columns are populated distinctly (complaint's escalation_flag "
      "is not set on enquiry rows, enquiry's sub_topic is not set on service rows, etc.)")
print(f"\nTotal rows in DB: {len(rows)}")
