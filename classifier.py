"""
classifier.py

Classifies an incoming customer request by type, urgency, and sentiment
using the Groq API.

Notes:
- response_format=json_object forces structurally valid JSON, which avoids
  most "model wrapped the answer in a sentence" parse failures.
- One retry on parse/validation failure, then falls back to needs_review
  rather than crashing or retrying indefinitely.
- CONFIDENCE_THRESHOLD (0.85) is tuned against observed confidence output,
  not an arbitrary default — ambiguous inputs cluster at 0.70-0.80,
  confident ones at 0.90+.
"""

import json
import os
from groq import Groq

CONFIDENCE_THRESHOLD = 0.85

VALID_TYPES = {"complaint", "general_enquiry", "service_request", "escalation"}
VALID_SENTIMENTS = {"neutral", "frustrated", "angry"}

CLASSIFICATION_PROMPT = """You are a request classifier for a BPO customer operations team.

Classify the customer request below into exactly one of these types:
- complaint: customer is unhappy about something that already happened
- general_enquiry: customer is asking a question, no problem to fix
- service_request: customer wants something done (change, setup, action needed)
- escalation: urgent/critical issue needing IMMEDIATE human attention — reserve this for: safety hazards, legal threats, major financial impact (large incorrect charges, account compromise), OR a pattern of 3+ prior unresolved contact attempts on the SAME issue explicitly stated in the text. A complaint mentioning something happened "again" or "a second time" is still just a complaint (elevated urgency, not escalation) unless it explicitly states repeated failed contact attempts with the company.

Also assign an urgency level based on operational impact and time-sensitivity,
not simply whether the customer sounds unhappy:
- low: minor inconvenience with no real operational impact — a single unhelpful
  interaction, a small cosmetic issue, mild dissatisfaction with no lasting effect
- medium: a genuine problem that needs fixing but doesn't require expedited
  handling — most everyday complaints and routine service requests
- high: meaningful impact on the customer (money, time, or a repeated pattern)
  that should be handled sooner than routine
- critical: safety risk, legal exposure, major financial harm, or requires
  action today

Being upset does not by itself raise urgency — a customer can be annoyed about
something genuinely minor, and that should still be low urgency.

Also assign a sentiment: neutral, frustrated, or angry. This is separate from
urgency — urgency reflects how severe/time-critical the situation is, sentiment
reflects how emotionally upset the customer sounds. A calmly-worded report of
a serious issue can be high urgency + neutral sentiment. An angrily-worded
minor issue can be low urgency + angry sentiment.

Also detect the language the request is written in — respond with the English
name of the language (e.g. "English", "Spanish", "Hindi"). If uncertain, use
your best guess rather than leaving it blank.

Respond ONLY with a JSON object in this exact shape, no other text:
{{
  "type": "<one of: complaint, general_enquiry, service_request, escalation>",
  "urgency": "<one of: low, medium, high, critical>",
  "sentiment": "<one of: neutral, frustrated, angry>",
  "language": "<English name of the detected language>",
  "confidence": <float between 0 and 1, how confident you are in this classification>,
  "reasoning": "<one short sentence explaining the classification>"
}}

Customer request:
\"\"\"{request_text}\"\"\"
"""


def _call_groq(request_text: str, client: Groq) -> dict:
    """Single raw call to Groq. Raises on failure — caller handles retry."""
    response = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[
            {"role": "user", "content": CLASSIFICATION_PROMPT.format(request_text=request_text)}
        ],
        response_format={"type": "json_object"},
        temperature=0.1,
    )
    raw = response.choices[0].message.content
    parsed = json.loads(raw)

    if parsed.get("type") not in VALID_TYPES:
        raise ValueError(f"Invalid type returned: {parsed.get('type')}")
    if not isinstance(parsed.get("confidence"), (int, float)):
        raise ValueError(f"Invalid confidence returned: {parsed.get('confidence')}")

    # Sentiment and language are soft-validated — normalize rather than retry,
    # since neither is load-bearing for routing.
    if parsed.get("sentiment") not in VALID_SENTIMENTS:
        parsed["sentiment"] = "neutral"
    if not parsed.get("language") or not isinstance(parsed.get("language"), str):
        parsed["language"] = "English"

    return parsed


def classify_request(request_text: str, client: Groq = None) -> dict:
    """
    Returns a dict with a consistent shape whether classification succeeded,
    failed, or came back low-confidence:

    {
        "type": str,                 # one of VALID_TYPES, or "needs_review"
        "urgency": str,
        "sentiment": str,
        "confidence": float,
        "reasoning": str,
        "needs_review": bool,
        "review_reason": str | None
    }
    """
    if client is None:
        client = Groq(api_key=os.environ.get("GROQ_API_KEY"))

    last_error = None
    for attempt in range(2):
        try:
            result = _call_groq(request_text, client)
            confidence = float(result["confidence"])

            if confidence < CONFIDENCE_THRESHOLD:
                return {
                    **result,
                    "needs_review": True,
                    "review_reason": f"Low confidence ({confidence:.2f} < {CONFIDENCE_THRESHOLD})",
                }

            return {
                **result,
                "needs_review": False,
                "review_reason": None,
            }

        except (json.JSONDecodeError, ValueError, KeyError) as e:
            last_error = e
            continue
        except Exception as e:
            # API-level failure (network, auth, rate limit) — don't retry blindly.
            last_error = e
            break

    return {
        "type": "needs_review",
        "urgency": "unknown",
        "sentiment": "unknown",
        "language": "unknown",
        "confidence": 0.0,
        "reasoning": None,
        "needs_review": True,
        "review_reason": f"Classification failed after retry: {last_error}",
    }