"""
test_classifier_real.py

Reliability checkpoint against the live Groq API — run this whenever the
classification prompt changes. Checks three things separately:
1. Parse reliability: did the API call + JSON parsing succeed (target >=18/20)
2. Review routing: are ambiguous cases (A1-A4) flagged, clear cases not
3. Type accuracy on the 16 clear cases (informational — a prompt tuning
   signal, not a reliability signal)

Run: python test_classifier_real.py
Requires: .env file with GROQ_API_KEY set (see .env.example)
"""

import os
from dotenv import load_dotenv
from groq import Groq

from classifier import classify_request
from sample_requests import SAMPLE_REQUESTS

load_dotenv()


def run_checkpoint():
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key or api_key == "your_key_here":
        print("ERROR: GROQ_API_KEY not set. Copy .env.example to .env and add your key.")
        return

    client = Groq(api_key=api_key)

    parse_failures = 0
    correct_needs_review_routing = 0
    incorrect_needs_review_routing = 0
    type_correct = 0
    type_total = 0

    print(f"Running {len(SAMPLE_REQUESTS)} requests against the real Groq API...\n")
    print(f"{'ID':<4} {'Expected':<18} {'Got Type':<18} {'Urgency':<10} {'Conf':<6} {'Review?':<8}")
    print("-" * 75)

    for req_id, text, expected_type in SAMPLE_REQUESTS:
        result = classify_request(text, client)

        # Track parse failures specifically (not low-confidence, actual technical failure)
        is_technical_failure = (
            result["type"] == "needs_review"
            and result["review_reason"]
            and "failed after retry" in result["review_reason"]
        )
        if is_technical_failure:
            parse_failures += 1

        # Track review routing correctness
        should_review = expected_type is None  # ambiguous cases (A1-A4)
        did_review = result["needs_review"]
        if should_review == did_review:
            correct_needs_review_routing += 1
        else:
            incorrect_needs_review_routing += 1

        # Track type accuracy on clear cases only
        if expected_type is not None:
            type_total += 1
            if result["type"] == expected_type:
                type_correct += 1

        conf_str = f"{result['confidence']:.2f}" if isinstance(result['confidence'], (int, float)) else "N/A"
        print(f"{req_id:<4} {str(expected_type):<18} {result['type']:<18} {result['urgency']:<10} {conf_str:<6} {str(result['needs_review']):<8}")

    total = len(SAMPLE_REQUESTS)
    parse_success = total - parse_failures

    print("\n" + "=" * 75)
    print("CHECKPOINT RESULTS")
    print("=" * 75)
    print(f"1. Parse reliability:  {parse_success}/{total}  (target: >=18/20)")
    print(f"   {'PASS' if parse_success >= 18 else 'FAIL - fix prompt/error handling before proceeding'}")

    print(f"\n2. Review routing sane: {correct_needs_review_routing}/{total} correct")
    print(f"   (ambiguous cases correctly flagged, clear cases not over-flagged)")
    print(f"   {'PASS' if correct_needs_review_routing >= 16 else 'CHECK - may need to tune CONFIDENCE_THRESHOLD'}")

    print(f"\n3. Type accuracy (clear cases only): {type_correct}/{type_total}")
    print(f"   Informational — low score here means tune the prompt, not the retry logic")

    print("\n" + "=" * 75)
    if parse_success >= 18:
        print("Reliability check passed.")
    else:
        print("Reliability check failed — review the prompt/parsing before relying on these results.")


if __name__ == "__main__":
    run_checkpoint()