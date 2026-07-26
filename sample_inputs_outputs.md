# Sample Inputs & Outputs

One real, tested example per branch, showing the exact request and the system's actual output — captured from live testing, not fabricated.

---

## 1. Complaint

**Input:**
> Customer: Vancha Garg · Product: NovaBook Pro Laptop
> "I ordered a laptop 2 weeks ago and it arrived with a cracked screen. This is unacceptable and I want a full refund immediately."

**Output:**
- Type: `complaint` · Urgency: `high` · Sentiment: `angry` · Language: `English` · Confidence: `0.90`
- Actions taken:
  - Complaint category classified: `product_quality` → Product Quality Team
  - Generated acknowledgement message (tone adjusted for angry sentiment)
  - Escalation flag set: `True` — escalation notification generated
  - Logged to priority log
  - Follow-up reminder set for +2 hours
  - Assigned to **Nina Torres** (Product Quality Team)
- Generated message: *"I want to start by apologizing sincerely for the unacceptable condition of your NovaBook Pro Laptop, specifically the cracked screen, which was not the product you should have received. We understand how frustrating this must be for you, and we're truly sorry for the inconvenience and disappointment this has caused. A member of our team will be in touch with you shortly to discuss this further and work towards a resolution."*
- Escalation notification: *"[ESCALATION] Complaint routed to senior handler. Urgency: high | Sentiment: angry | Product: NovaBook Pro Laptop | Flagged at intake, awaiting senior review."*

---

## 2. General Enquiry

**Input:**
> "Do you ship internationally, and if so what are the shipping costs to Canada?"

**Output:**
- Type: `general_enquiry` · Urgency: `low`
- Actions taken:
  - Sub-topic classified: `shipping`
  - Answer retrieved from FAQ knowledge base
  - Marked resolved
- Generated message: *"We ship internationally to most countries. Rates vary by destination and are calculated at checkout."*
- Queue: none — auto-resolved, no human involvement needed.

---

## 3. Service Request (auto-resolved)

**Input:**
> Product: Premium Membership Plan
> "Please cancel my subscription starting next billing cycle."

**Output:**
- Type: `service_request` · Urgency: `low`
- Actions taken:
  - Extracted details: "The customer wants to cancel their subscription starting with the next billing cycle."
  - Auto-resolved (cancellation) — no human queue required
  - Generated confirmation message (templated, not LLM-generated)
- Generated message: *"Your request has been processed: The customer wants to cancel their subscription starting with the next billing cycle. This update is now complete. If you need further assistance, please contact us."*
- Queue: none · Status: Auto-Resolved

---

## 4. Service Request (human-routed)

**Input:**
> "I need to update the shipping address on my account before my next order goes out."

**Output:**
- Type: `service_request` · Urgency: `medium`
- Actions taken:
  - Extracted details, category: `address_change`
  - Routed to department: **Logistics**
  - Generated confirmation message
  - SLA timer set for +24 hours
  - Assigned to **Rina Shah** (Logistics)

---

## 5. Escalation

**Input:**
> "I was charged $4,800 instead of $48 for my order and my account is now overdrawn. I need this fixed today, this is a financial emergency."

**Output:**
- Type: `escalation` · Urgency: `critical` · Sentiment: `frustrated` · Confidence: `0.95`
- Actions taken:
  - Flagged for human review
  - Generated urgent draft acknowledgement
  - [SIMULATED] Supervisor notified
  - Auto-resolution paused
- Generated message: *"We have immediately escalated your critical issue to our dedicated support team for urgent attention. Your case has been flagged as a high-priority matter due to the significant financial impact it has caused. We are working to resolve this issue as quickly as possible."*

---

## 6. Needs Review (confidence-gated override)

**Input:**
> "hey so about my thing from before, any update?"

**Output:**
- Type: `general_enquiry` (model's best guess) · Confidence: `0.80` — below the 0.85 threshold
- Actions taken:
  - Routed to human review: Low confidence (0.80 < 0.85)
  - No automated action taken — awaiting manual classification
- This demonstrates the system declining to force a classification it isn't confident in, rather than guessing.
