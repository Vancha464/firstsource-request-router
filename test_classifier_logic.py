"""
test_classifier_logic.py

Tests the classifier's control flow (retry, fallback, threshold) using a fake
Groq client. Does not test classification quality — see test_classifier_real.py
for that, which requires a live GROQ_API_KEY.

Run: python test_classifier_logic.py
"""

from classifier import classify_request, CONFIDENCE_THRESHOLD


class FakeChoice:
    def __init__(self, content):
        self.message = type("obj", (), {"content": content})


class FakeResponse:
    def __init__(self, content):
        self.choices = [FakeChoice(content)]


class FakeClient:
    """Simulates Groq client. `responses` is a list of raw strings to return,
    one per call, in order — lets us script multi-call scenarios (e.g. fail then succeed)."""
    def __init__(self, responses):
        self.responses = list(responses)
        self.call_count = 0

        class Chat:
            def __init__(self, outer):
                self.completions = self

            def create(inner_self, **kwargs):
                if not self.responses:
                    raise RuntimeError("FakeClient ran out of scripted responses")
                self.call_count += 1
                content = self.responses.pop(0)
                if content == "__RAISE__":
                    raise ConnectionError("simulated API failure")
                return FakeResponse(content)

        self.chat = Chat(self)


def test_high_confidence_success():
    client = FakeClient([
        '{"type": "complaint", "urgency": "high", "confidence": 0.92, "sentiment": "neutral", "language": "English", "reasoning": "clear complaint"}'
    ])
    result = classify_request("My order arrived broken and I want a refund", client)
    assert result["type"] == "complaint"
    assert result["needs_review"] is False
    assert client.call_count == 1
    print("PASS: high_confidence_success")


def test_low_confidence_routes_to_review():
    client = FakeClient([
        '{"type": "general_enquiry", "urgency": "low", "confidence": 0.4, "sentiment": "neutral", "language": "English", "reasoning": "ambiguous"}'
    ])
    result = classify_request("hey", client)
    assert result["needs_review"] is True
    assert "Low confidence" in result["review_reason"]
    print("PASS: low_confidence_routes_to_review")


def test_malformed_json_retries_then_succeeds():
    client = FakeClient([
        "not valid json at all",
        '{"type": "service_request", "urgency": "medium", "confidence": 0.9, "sentiment": "neutral", "language": "English", "reasoning": "ok"}'
    ])
    result = classify_request("please update my address", client)
    assert result["type"] == "service_request"
    assert result["needs_review"] is False
    assert client.call_count == 2  # confirms it actually retried
    print("PASS: malformed_json_retries_then_succeeds")


def test_repeated_failure_falls_back_to_review():
    client = FakeClient([
        "garbage",
        "still garbage"
    ])
    result = classify_request("???", client)
    assert result["type"] == "needs_review"
    assert result["needs_review"] is True
    assert client.call_count == 2
    print("PASS: repeated_failure_falls_back_to_review")


def test_api_exception_does_not_retry_blindly():
    client = FakeClient(["__RAISE__"])
    result = classify_request("test", client)
    assert result["type"] == "needs_review"
    assert client.call_count == 1  # breaks immediately on API-level exception, no retry
    print("PASS: api_exception_does_not_retry_blindly")


def test_invalid_type_field_treated_as_parse_failure():
    client = FakeClient([
        '{"type": "not_a_real_type", "urgency": "low", "confidence": 0.9, "sentiment": "neutral", "language": "English", "reasoning": "x"}',
        '{"type": "complaint", "urgency": "high", "confidence": 0.9, "sentiment": "neutral", "language": "English", "reasoning": "y"}'
    ])
    result = classify_request("test", client)
    assert result["type"] == "complaint"
    assert client.call_count == 2
    print("PASS: invalid_type_field_treated_as_parse_failure")


if __name__ == "__main__":
    test_high_confidence_success()
    test_low_confidence_routes_to_review()
    test_malformed_json_retries_then_succeeds()
    test_repeated_failure_falls_back_to_review()
    test_api_exception_does_not_retry_blindly()
    test_invalid_type_field_treated_as_parse_failure()
    print(f"\nAll tests passed. CONFIDENCE_THRESHOLD is currently {CONFIDENCE_THRESHOLD}")