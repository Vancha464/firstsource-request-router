"""
test_agents.py

Tests agent seeding and round-robin assignment logic in isolation — no API
key required. Verifies:
- agents table seeds correctly and doesn't duplicate on repeated init
- round-robin actually rotates between agents as requests are logged
- a department with no agents returns None instead of erroring

Run: python test_agents.py
"""

import os
from db import init_db, get_agents, assign_agent, log_request, DB_PATH

if DB_PATH.exists():
    os.remove(DB_PATH)

init_db()
init_db()  # call twice deliberately — confirms seeding doesn't duplicate

logistics_agents = get_agents("Logistics")
assert len(logistics_agents) == 2, f"Expected 2 Logistics agents, got {len(logistics_agents)}"
print(f"PASS: agent seeding correct, no duplication ({len(logistics_agents)} Logistics agents)")

# Round robin depends on counting PRIOR LOGGED rows for that queue — so to
# test rotation for real, actually log rows via log_request, the same path
# the app uses, rather than calling assign_agent in a loop with nothing logged.
expected_order = [a["name"] for a in logistics_agents]  # e.g. [Rina, Wei]
picks = []
for i in range(4):
    agent = assign_agent("Logistics")
    picks.append(agent)
    # simulate what route_and_execute + log_request would do for a real request
    log_request(
        f"test request {i}",
        {"type": "service_request", "urgency": "low", "sentiment": "neutral",
         "language": "English", "confidence": 0.9, "needs_review": False},
        {"actions_taken": [], "assigned_queue": "Logistics", "assigned_agent": agent},
    )

expected = (expected_order * 2)[:4]  # rotates A, B, A, B for a 2-agent queue
assert picks == expected, f"Expected rotation {expected}, got {picks}"
print(f"PASS: round-robin rotates correctly across 4 assignments: {picks}")

empty = assign_agent("Nonexistent Department")
assert empty is None
print("PASS: unknown department returns None instead of erroring")

# Resolution update — new capability, not exercised by any other test
from db import update_resolution, get_all_requests
rows_before = get_all_requests()
target_id = rows_before[0]["id"]
update_resolution(target_id, "Resolved", "Confirmed with customer, closing.")
rows_after = get_all_requests()
updated_row = next(r for r in rows_after if r["id"] == target_id)
assert updated_row["resolution_status"] == "Resolved"
assert updated_row["resolution_notes"] == "Confirmed with customer, closing."
# Confirm it only touched the target row, not others
other_row = next(r for r in rows_after if r["id"] != target_id)
assert other_row["resolution_status"] != "Resolved" or other_row["id"] == target_id
print("PASS: update_resolution updates only the targeted row")

print("\nAll agent tests passed.")