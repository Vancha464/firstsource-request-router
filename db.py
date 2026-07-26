"""
db.py

SQLite audit trail with branch-specific columns rather than a single
generic status/notes field.
"""

import sqlite3
import json
from datetime import datetime, timedelta
from pathlib import Path

DB_PATH = Path(__file__).parent / "logs" / "audit_trail.db"

# Two agents per queue where meaningful (so round-robin actually rotates),
# one for lower-volume/senior queues.
AGENT_SEED = [
    ("Rina Shah", "Logistics"),
    ("Wei Zhang", "Logistics"),
    ("Carlos Mendez", "Billing"),
    ("Aisha Khan", "Billing"),
    ("Tom O'Brien", "Account Security"),
    ("Priya Nair", "Sales"),
    ("Sam Okafor", "General Operations"),
    ("Dana Kim", "Complaints Queue"),
    ("Leo Fischer", "Complaints Queue"),
    ("Nina Torres", "Product Quality Team"),
    ("Meera Iyer", "Escalation Desk"),
    ("Jordan Lee", "Manual Classification Queue"),
]


def init_db():
    """Creates the table if it doesn't exist. Safe to call on every app startup."""
    DB_PATH.parent.mkdir(exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            request_text TEXT NOT NULL,
            type TEXT NOT NULL,
            urgency TEXT NOT NULL,
            sentiment TEXT,
            language TEXT,
            confidence REAL,
            needs_review INTEGER NOT NULL,

            -- Complaint-branch-specific fields
            escalation_flag INTEGER,
            escalation_notification TEXT,
            follow_up_due_at TEXT,

            -- General enquiry-specific fields
            sub_topic TEXT,
            resolved_status TEXT,

            -- Service request-specific fields
            extracted_details TEXT,          -- JSON blob
            department TEXT,
            sla_deadline TEXT,
            priority_routing_flag INTEGER,

            -- Escalation-specific fields
            human_review_flag INTEGER,
            supervisor_notified INTEGER,
            auto_resolution_paused INTEGER,

            -- Shared across all branches
            generated_message TEXT,
            actions_taken TEXT,               -- JSON list, human-readable summary for the UI

            -- Intake metadata (customer-provided, not classification-derived)
            customer_name TEXT,
            customer_phone TEXT,
            customer_email TEXT,
            product TEXT,

            -- Queue/agent assignment
            assigned_queue TEXT,
            assigned_agent TEXT,

            -- Post-assignment resolution tracking, updated by an agent after
            -- working the request — separate from the branch's own automated
            -- fields, since this reflects human follow-up, not the AI's output.
            resolution_status TEXT DEFAULT 'Open',
            resolution_notes TEXT
        )
    """)

    # Agents table — separate from requests, since an agent is a distinct
    # entity referenced by many requests, not a property of one request.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS agents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            department TEXT NOT NULL,
            active INTEGER DEFAULT 1
        )
    """)

    # Seed agents only if the table is empty — avoids duplicating rows on
    # every app restart.
    existing_count = conn.execute("SELECT COUNT(*) FROM agents").fetchone()[0]
    if existing_count == 0:
        conn.executemany(
            "INSERT INTO agents (name, department, active) VALUES (?, ?, 1)",
            AGENT_SEED,
        )
    conn.commit()
    conn.close()


def get_agents(department: str):
    """Active agents in a given department/queue, ordered by id for stable rotation."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT * FROM agents WHERE department = ? AND active = 1 ORDER BY id",
        (department,),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def assign_agent(department: str):
    """
    Round-robin assignment within a department/queue. Rather than keeping
    separate counter state (which would need its own table and its own
    reset-on-schema-change handling), this counts how many requests have
    already been assigned to this queue and picks the next agent in rotation
    modulo the agent count — deterministic, and correct even after restarts.
    """
    agents = get_agents(department)
    if not agents:
        return None
    conn = sqlite3.connect(DB_PATH)
    prior_count = conn.execute(
        "SELECT COUNT(*) FROM requests WHERE assigned_queue = ?", (department,)
    ).fetchone()[0]
    conn.close()
    return agents[prior_count % len(agents)]["name"]


def log_request(request_text: str, classification: dict, branch_result: dict, contact: dict = None):
    """
    Writes one row per processed request. branch_result is whatever the
    branch handler returns — its keys map to the columns above. Unused
    columns for a given branch stay NULL. contact is optional (phone, email,
    product) so existing callers that don't pass it keep working unchanged.
    """
    contact = contact or {}
    # Auto-resolved requests (general_enquiry, or a service_request handled
    # without a human queue) start pre-closed; everything else starts Open,
    # awaiting an agent to work it.
    default_status = "Auto-Resolved" if not branch_result.get("assigned_queue") else "Open"

    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        INSERT INTO requests (
            timestamp, request_text, type, urgency, sentiment, language, confidence, needs_review,
            escalation_flag, escalation_notification, follow_up_due_at,
            sub_topic, resolved_status,
            extracted_details, department, sla_deadline, priority_routing_flag,
            human_review_flag, supervisor_notified, auto_resolution_paused,
            generated_message, actions_taken,
            customer_name, customer_phone, customer_email, product,
            assigned_queue, assigned_agent,
            resolution_status, resolution_notes
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        datetime.now().isoformat(),
        request_text,
        classification["type"],
        classification["urgency"],
        classification.get("sentiment"),
        classification.get("language"),
        classification.get("confidence"),
        int(classification["needs_review"]),
        branch_result.get("escalation_flag"),
        branch_result.get("escalation_notification"),
        branch_result.get("follow_up_due_at"),
        branch_result.get("sub_topic"),
        branch_result.get("resolved_status"),
        json.dumps(branch_result.get("extracted_details")) if branch_result.get("extracted_details") else None,
        branch_result.get("department"),
        branch_result.get("sla_deadline"),
        branch_result.get("priority_routing_flag"),
        branch_result.get("human_review_flag"),
        branch_result.get("supervisor_notified"),
        branch_result.get("auto_resolution_paused"),
        branch_result.get("generated_message"),
        json.dumps(branch_result.get("actions_taken", [])),
        contact.get("name"),
        contact.get("phone"),
        contact.get("email"),
        contact.get("product"),
        branch_result.get("assigned_queue"),
        branch_result.get("assigned_agent"),
        default_status,
        None,
    ))
    conn.commit()
    conn.close()


def update_resolution(request_id: int, status: str, notes: str):
    """
    Updates the resolution status/notes for a specific logged request —
    the record of what an agent did after the automated pipeline handed
    it off. Separate from every other field here, since this is the one
    piece of data that comes from a human after the fact, not from the
    classification or branch logic.
    """
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "UPDATE requests SET resolution_status = ?, resolution_notes = ? WHERE id = ?",
        (status, notes, request_id),
    )
    conn.commit()
    conn.close()


def get_all_requests():
    """Returns all logged requests, most recent first. Used by the dashboard."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT * FROM requests ORDER BY id DESC").fetchall()
    conn.close()
    return [dict(row) for row in rows]


def get_priority_queue(limit: int = 15):
    """
    Returns requests ranked by what a human agent should look at next:
    1. needs_review items first (no confirmed classification yet)
    2. within each tier, higher urgency first
    3. within the same urgency, oldest first

    General enquiries are excluded (unless flagged needs_review) since
    they're auto-resolved from the FAQ KB.
    """
    URGENCY_RANK = {"critical": 4, "high": 3, "medium": 2, "low": 1, "unknown": 0}

    rows = get_all_requests()
    queue = [r for r in rows if r["type"] != "general_enquiry" or r["needs_review"]]

    queue.sort(key=lambda r: (
        0 if r["needs_review"] else 1,
        -URGENCY_RANK.get(r["urgency"], 0),
        r["timestamp"],
    ))
    return queue[:limit]


def now_plus(hours: int) -> str:
    """Returns an ISO timestamp `hours` from now — used for deadline fields."""
    return (datetime.now() + timedelta(hours=hours)).isoformat()