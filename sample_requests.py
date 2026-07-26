"""
sample_requests.py

20 synthetic customer requests for testing the classifier.
- 4 per type (complaint, general_enquiry, service_request, escalation) = 16 clear cases
- 4 deliberately ambiguous cases, to verify the low-confidence -> Needs Human Review
  path actually fires. Don't skip these — a classifier that's only tested on easy
  examples will surprise you during the live demo.

Each entry: (id, text, expected_type_or_None)
expected_type is None for the ambiguous ones on purpose — there's no "correct"
answer, the point is to check they trigger low confidence, not to check they
match a label.
"""

SAMPLE_REQUESTS = [
    # --- Complaint (4) ---
    ("C1", "I ordered a laptop 2 weeks ago and it arrived with a cracked screen. This is unacceptable and I want a full refund immediately.", "complaint"),
    ("C2", "Your delivery driver was extremely rude to me today and left my package in the rain even though I was home. I'm very unhappy with this service.", "complaint"),
    ("C3", "The dress I ordered looked completely different from the photos on your website — the color and fabric quality were nowhere close to what was advertised. Pretty disappointed.", "complaint"),
    ("C4", "The replacement product you sent me is also defective. This is the second time now and I'm losing patience with your company.", "complaint"),

    # --- General Enquiry (4) ---
    ("E1", "What are your customer support hours on weekends?", "general_enquiry"),
    ("E2", "Do you ship internationally, and if so what are the shipping costs to Canada?", "general_enquiry"),
    ("E3", "Can you tell me what payment methods are accepted on your website?", "general_enquiry"),
    ("E4", "I want to know more about your loyalty rewards program before I sign up.", "general_enquiry"),

    # --- Service Request (4) ---
    ("S1", "I need to update the shipping address on my account before my next order goes out.", "service_request"),
    ("S2", "Please cancel my subscription starting next billing cycle.", "service_request"),
    ("S3", "Can you help me reset my account password? I no longer have access to my old email.", "service_request"),
    ("S4", "I'd like to upgrade my current plan to the premium tier, please process this for my account.", "service_request"),

    # --- Escalation (4) ---
    ("X1", "I was charged $4,800 instead of $48 for my order and my account is now overdrawn. I need this fixed today, this is a financial emergency.", "escalation"),
    ("X2", "There is a safety issue with the product I received — it's sparking when plugged in. I need someone to call me back urgently.", "escalation"),
    ("X3", "I have contacted support 6 times over 3 weeks about the same unresolved billing error and nobody has fixed it. I am considering legal action.", "escalation"),
    ("X4", "My account was compromised and someone made unauthorized purchases. I need this locked down immediately.", "escalation"),

    # --- Deliberately ambiguous (4) — should trigger low confidence / Needs Review ---
    ("A1", "hey so about my thing from before, any update?", None),
    ("A2", "this is ridiculous can someone help", None),
    ("A3", "I think I might want to change something on my order but not sure yet, what are my options", None),
    ("A4", "not happy but also just wondering what you guys can do about it", None),
]
