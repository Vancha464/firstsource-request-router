"""
check_confidence.py

Dumps every logged request's confidence score, sorted lowest-first, so you
can see the real distribution instead of relying on partial copy-pasted results.

Run: python check_confidence.py
"""

from db import get_all_requests

rows = get_all_requests()
rows_sorted = sorted(rows, key=lambda r: r["confidence"] if r["confidence"] is not None else -1)

print(f"{'Confidence':<12} {'Type':<18} {'Urgency':<10} {'Review?':<8} Text")
print("-" * 90)
for r in rows_sorted:
    conf = f"{r['confidence']:.2f}" if r["confidence"] is not None else "N/A"
    review = "YES" if r["needs_review"] else "no"
    print(f"{conf:<12} {r['type']:<18} {r['urgency']:<10} {review:<8} {r['request_text'][:45]}")

print(f"\nTotal: {len(rows)} requests")
below_threshold = [r for r in rows if r["confidence"] is not None and r["confidence"] < 0.85]
print(f"Below 0.85 threshold: {len(below_threshold)}")
