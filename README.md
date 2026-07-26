# Digital First Request Router

An AI-powered prototype for BPO customer operations that classifies incoming requests along four independent axes, routes each one into a branch-specific remediation workflow, and manages the full ticket lifecycle through to human resolution, built and validated end-to-end against both clean and deliberately adversarial input.

## At a glance

| | |
|---|---|
| **Request types handled** | 4 branches (Complaint, General Enquiry, Service Request, Escalation) + confidence-gated human review |
| **Classification reliability** | 20/20 successful parses on real-API validation |
| **Review-routing accuracy** | 19/20 correct decisions on a mixed clear/ambiguous test set |
| **Type accuracy** | 16/16 on unambiguous test cases |
| **Actions per branch** | 3–4 distinct downstream steps, writing to distinct database fields |
| **Auto-resolution** | Simple, low-risk service requests (cancellations, address changes) resolve with zero human involvement |
| **Ticket lifecycle** | Full intake (name, contact, product) → queue/agent assignment (round-robin) → agent resolution tracking, in one system |
| **Stack** | Python, Streamlit, Groq API, SQLite |

## Overview

Customer operations teams receive a continuous stream of requests — complaints, questions, service asks, and urgent issues — that today require a human to manually read, interpret, and route. This prototype automates that first-pass triage: an LLM classifies each request by type, urgency, sentiment, and language in a single call, a confidence gate decides whether the system is certain enough to act autonomously, and a branch-specific handler executes the appropriate remediation sequence — generating customer-facing messages, setting SLA timers, flagging escalations, and logging everything to a structured audit trail.

The design goal throughout was **structural distinctness, not cosmetic distinctness**: every branch was built to touch genuinely different logic and different database fields, rather than sharing one generic "classify → generate text → log" path with different labels applied on top.

## Architecture

```
Request Input (Streamlit form)
        ↓
AI Classification — type · urgency · sentiment · language · confidence
        ↓
   confidence < 0.85 ? ──yes──→ Needs Human Review (no automated action)
        │ no
        ↓
Branch Router
        ↓
 ┌───────────┬──────────────────┬──────────────────┬─────────────┐
Complaint   General Enquiry   Service Request    Escalation
        ↓
Audit Trail (SQLite — branch-specific fields, not a shared status field)
        ↓
Priority Queue + Dashboard
```

## Classification engine

Each request is classified along four axes in one LLM call, deliberately judged **independently** of one another:

- **Type** — complaint, general_enquiry, service_request, or escalation
- **Urgency** — low / medium / high / critical, reflecting severity and time-sensitivity
- **Sentiment** — neutral / frustrated / angry, reflecting emotional tone. A calm report of a serious billing error can be *critical urgency + neutral sentiment*; an angry complaint about a minor issue can be *low urgency + angry sentiment*. Treating these as one signal would lose real information either direction.
- **Language** — detected input language, currently used as classification metadata (see Roadmap)

**Confidence threshold (0.85):** rather than defaulting to an arbitrary cutoff, this value was derived from the model's own observed output distribution — genuinely ambiguous requests consistently score 0.70–0.85, while unambiguous ones score 0.90 and above. Requests below the threshold are routed to a human-review queue instead of being force-classified, directly implementing the brief's suggested "escalation override mechanism for edge cases the AI is uncertain about."

**Escalation criteria** are intentionally narrow: reserved for safety hazards, legal threats, major financial impact, or an explicitly stated pattern of three or more prior unresolved contact attempts — not simply any mention of a recurring issue. This precision was arrived at through targeted validation testing (see below), which is a large part of why the branching logic holds up reliably under real, varied phrasing rather than only on textbook examples.

## Branch-by-branch remediation strategy

| Branch | Trigger | Remediation actions | Fields written |
|---|---|---|---|
| **Complaint** | type = complaint | Classify the complaint category (billing / delivery / product quality / other) and route to the matching department — the same routing sophistication as Service Request, not a single undifferentiated queue · generate a sentiment-adjusted acknowledgement · flag and generate a distinct escalation notification on high/critical urgency · log to the priority log · set a 2-hour follow-up deadline | `department`, `escalation_flag`, `escalation_notification`, `follow_up_due_at` |
| **General Enquiry** | type = general_enquiry | Classify the sub-topic · retrieve the answer from a curated FAQ knowledge base (deliberately not LLM-generated, to avoid hallucinated policy statements) · mark resolved | `sub_topic`, `resolved_status` |
| **Service Request** | type = service_request | For low-risk categories (cancellation, address change): auto-resolve with a templated confirmation, no human queue. For everything else: extract structured details via LLM · route to department · generate confirmation · set urgency-aware SLA (4h critical / 8h high / 24h standard) with a priority-routing flag | `extracted_details`, `department`, `sla_deadline`, `priority_routing_flag` |
| **Escalation** | type = escalation | Immediate human-review flag · urgent draft acknowledgement · simulated supervisor notification · pause all auto-resolution | `human_review_flag`, `supervisor_notified`, `auto_resolution_paused` |
| **Needs Review** | confidence < 0.85 | Log the review reason; no automated customer-facing action is taken | minimal by design — visibly distinct from the other four branches |

## Ticket lifecycle: intake through resolution

Beyond classification and routing, the system manages a full ticket lifecycle — closing the loop from a raw request to a documented human resolution, not just a one-shot classification.

- **Structured intake** — every request captures customer name, phone, email, and the product/service it concerns, not just free text. This is required at submission, not optional metadata bolted on after the fact.
- **Queue and agent assignment** — every branch that needs a human resolves to a named queue (Complaints Queue, Escalation Desk, a specific department for service requests, or a Manual Classification Queue for low-confidence cases). Agents are assigned via round-robin within their queue, verified to actually rotate rather than always picking the same person — general enquiries and auto-resolved service requests correctly receive no queue and no agent, since no human involvement is needed.
- **Agent resolution tracking** — a dedicated interface lets an agent record what happened after the automated pipeline hands a ticket off: status (Open / In Progress / Resolved / Escalated Further) and free-text notes, persisted separately from the AI-generated fields since this reflects human follow-up, not automated output. The audit trail surfaces resolution status alongside every other field, so a supervisor can see a request's entire history — classification, routing, assignment, and outcome — in one place.

This was built deliberately as a second phase, after the core classification/branching logic was already tested and verified reliable — the assignment and resolution-tracking logic is new state that doesn't touch or risk the already-validated classification pipeline.

## Differentiating features

Beyond the core classify-and-route requirement, four additional mechanisms were built to address gaps identified through testing and domain review:

- **Sentiment-aware messaging** — generated message tone shifts based on detected sentiment, independent of the urgency-driven routing logic. Confirmed on real test input: *"THIS IS ABSOLUTELY RIDICULOUS..."* scored urgency: low despite the strongly negative tone, since the underlying issue carried no real severity — proving the two axes are judged independently, not conflated.
- **Priority Queue** — ranks unresolved requests for a human agent: needs-review items first, then by urgency, then oldest-first. The visual urgency indicator is overridden for angry-sentiment requests specifically, since urgency alone can under-signal a request that needs empathetic handling ahead of its queue position.
- **Urgency-aware SLA on service requests** — a request tied to a safety-related repair now receives a shortened SLA and priority-routing flag, rather than the same flat handling as a routine plan change.
- **Product-aware personalization** — when a customer names a specific product at intake, generated messages and department-routing decisions reference it directly, rather than reading generically. Deliberately scoped to message generation and category-routing calls only — the core type/urgency/sentiment/confidence classification stays untouched, protecting the already-validated decision that the confidence threshold and escalation criteria were tuned against.

## Validation methodology

The system was validated in three progressively realistic layers, rather than relying on a single pass:

1. **Unit-level control-flow testing** — a mocked Groq client verifies retry logic, fallback behavior, and threshold handling without any API dependency, catching structural issues before they cost API calls.
2. **Real-API checkpoint** — a 20-request set (16 unambiguous, 4 deliberately ambiguous) run against the live model, reporting parse reliability, review-routing correctness, and type accuracy as three separate metrics rather than one blended score, so a weakness in one dimension can't hide behind strength in another.
3. **Live adversarial testing** — realistic, non-synthetic phrasing run through the full UI, including boundary cases specifically designed to probe the edge of the escalation criteria and the confidence threshold.

This layered approach surfaced and resolved several precise, real edge cases prior to submission — including a case where escalation criteria needed tightening to avoid over-triggering on ordinary repeat-mention complaints, a case where a knowledge-base topic classifier needed explicit scope definitions to avoid force-matching unrelated questions, and a case where urgency lacked defined tier criteria entirely and was implicitly defaulting ordinary complaints to "medium" regardless of actual severity — fixed by giving the model explicit operational-impact definitions per tier, which correctly separated a low-severity complaint (an unhelpful interaction) from a high-severity one (a duplicate charge) that had previously been scored identically. Each of these was root-caused and fixed at the source (prompt design or logic), not patched around — the kind of refinement that a single-pass build wouldn't have surfaced at all.

## Example walkthroughs

- **Complaint** — *"The [product] I received is defective..."* with product set at intake → category classified as product_quality, routed to the Product Quality Team (not a generic complaints bucket), and the generated acknowledgement references the specific product by name rather than reading generically.
- **General Enquiry** — *"Do you ship internationally?"* → sub-topic: shipping, answer retrieved from the FAQ knowledge base, marked resolved automatically.
- **Service Request (auto-resolved)** — *"Please cancel my subscription starting next billing cycle."* → category: cancellation, resolved immediately with a templated confirmation, no human queue, no agent assigned — the response closes with "if you need further assistance, please contact us."
- **Service Request (human-routed)** — *"I need to reset my password, I've lost access to my email."* → category: password_reset (deliberately excluded from auto-resolution given the security exposure), routed to Account Security with a standard SLA.
- **Escalation** — *"I was charged $4,800 instead of $48 and my account is now overdrawn..."* → type: escalation, urgency: critical, sentiment: frustrated, supervisor notified (simulated), auto-resolution paused, distinct escalation notification generated alongside the customer-facing acknowledgement.
- **Needs Review** — *"hey so about my thing from before, any update?"* → confidence 0.80, below threshold, routed to human review with no automated action — the system declines to guess rather than force a low-confidence classification.

## Engineering decisions worth noting

- **Two-tier model routing** — classification and structured-extraction calls (which feed actual routing decisions) stay on the larger model; message-generation calls (acknowledgements, confirmations, drafts) run on a smaller, higher-quota model, preserving API headroom without compromising decisions that affect correctness.
- **Domain review** — mid-build, the workflow design was reviewed with someone experienced in BPO operations. Six suggested enhancements were evaluated directly against the official evaluation rubric rather than built wholesale on the spot: the lowest-risk items were implemented first (language detection, urgency-aware service SLA), and as remaining time allowed, ticket metadata, auto-resolution for low-risk service categories, and queue/agent assignment were added incrementally — each verified against the already-tested core before being trusted. The one item still genuinely deferred is availability-aware skill tiering (see Roadmap), which would meaningfully change assignment logic and wasn't worth the risk this close to submission.
- **Distinct data, not distinct labels** — every branch writes to different database columns, a structural choice made specifically to avoid the most common failure mode in a system like this: four branches that look different but all reduce to the same underlying logic.

## Tools used

Python · Streamlit (interface) · Groq API — `llama-3.3-70b-versatile` (classification, structured extraction) and `llama-3.1-8b-instant` (message generation) · SQLite (audit trail)

## Roadmap — with more time

- **Availability-aware skill tiering** — the current agent assignment is round-robin within a queue; a fuller version would route to standard-tier staff first and escalate to senior agents only when the standard tier is unavailable, protecting senior capacity for genuinely critical work.
- **Review-gated service confirmations** — send confirmation only once a department marks a request reviewed, rather than immediately at routing.
- **Full semantic knowledge base** — replace the fixed FAQ dictionary with real search over a larger content set.
- **Region tagging** — product tagging is implemented; region metadata is not, since it's rarely stated explicitly in request text and would otherwise require forcing an extraction where none exists.
- **Language-matched responses** — generate replies natively in the customer's detected language rather than defaulting to English.
- **Batch processing** — handle multiple incoming requests in a single pass.
- **Model migration** — Groq has announced deprecation of the models used here; a production version would migrate ahead of the cutoff (`openai/gpt-oss-120b` / `gpt-oss-20b` are the suggested successors), re-validating prompt calibration against the new models' output distribution.

## Running locally

```bash
pip install -r requirements.txt
cp .env.example .env   # add your GROQ_API_KEY
streamlit run app.py
```
