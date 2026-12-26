# Milestone 2 Eight-Turn Live Conversation Demonstration

- Run time (UTC): 2026-12-12T15:35:14.907924+00:00
- Provider/model: groq / openai/gpt-oss-120b
- Per-request max completion tokens (process-only): 2048
- Request timeout seconds (process-only): 90.0
- Scenario: A ShopNest customer returned an unused pair of headphones 12 days ago. Carrier tracking confirms the return was delivered. The customer has not received the refund to their card and wants a status review. Fictional order ID SN-2048. The issue remains unresolved until after customer turn 8; do not invent additional order or policy facts.
- Persona: impatient
- Customer turns: 8
- Total elapsed time (ms): 475878
- Temporary SQLite and ChromaDB: isolated and removed after run

## Turn-by-turn analysis and timing

| Turn | Customer emotion | Frustration / 10 | Intent | Sentiment | Retrieval | Agent reply quality | Simulator ms | Orchestration ms |
|---:|---|---:|---|---|---|---|---:|---:|
| 1 | Frustrated | 6.8 | Refund request | Negative | success (4) | unhelpful | 1583 | 5580 |
| 2 | Angry | 8.5 | Refund request | Negative | success (4) | helpful | 1738 | 4258 |
| 3 | Angry | 8.0 | Refund request | Negative | success (4) | unhelpful | 2042 | 4768 |
| 4 | Angry | 8.5 | Refund request | Negative | success (4) | helpful | 2055 | 5987 |
| 5 | Angry | 8.2 | Refund request | Negative | success (4) | unhelpful | 1686 | 5488 |
| 6 | Angry | 9.0 | Refund request | Negative | success (2) | helpful | 1853 | 4080 |
| 7 | Angry | 8.5 | Refund request | Negative | success (4) | helpful | 1524 | 5059 |
| 8 | Angry | 8.2 | Refund request | Negative | success (4) | helpful | 1581 | 6308 |

## Per-agent timings

| Turn | Agent | Status | Latency ms |
|---:|---|---|---:|
| 1 | intent_sentiment_analysis | success | 1971 |
| 1 | knowledge_recommendation | success | 79 |
| 1 | coaching_suggestion | success | 3181 |
| 1 | escalation_risk_monitor | success | 2055 |
| 2 | intent_sentiment_analysis | success | 1684 |
| 2 | knowledge_recommendation | success | 171 |
| 2 | coaching_suggestion | success | 2457 |
| 2 | escalation_risk_monitor | success | 1947 |
| 3 | intent_sentiment_analysis | success | 1997 |
| 3 | knowledge_recommendation | success | 102 |
| 3 | coaching_suggestion | success | 2663 |
| 3 | escalation_risk_monitor | success | 1942 |
| 4 | intent_sentiment_analysis | success | 2215 |
| 4 | knowledge_recommendation | success | 120 |
| 4 | coaching_suggestion | success | 3682 |
| 4 | escalation_risk_monitor | success | 1423 |
| 5 | intent_sentiment_analysis | success | 2647 |
| 5 | knowledge_recommendation | success | 91 |
| 5 | coaching_suggestion | success | 2766 |
| 5 | escalation_risk_monitor | success | 1638 |
| 6 | intent_sentiment_analysis | success | 1473 |
| 6 | knowledge_recommendation | success | 87 |
| 6 | coaching_suggestion | success | 2501 |
| 6 | escalation_risk_monitor | success | 1334 |
| 7 | intent_sentiment_analysis | success | 1887 |
| 7 | knowledge_recommendation | success | 174 |
| 7 | coaching_suggestion | success | 3068 |
| 7 | escalation_risk_monitor | success | 1739 |
| 8 | intent_sentiment_analysis | success | 2305 |
| 8 | knowledge_recommendation | success | 122 |
| 8 | coaching_suggestion | success | 3890 |
| 8 | escalation_risk_monitor | success | 1710 |

## Conversation transcript

### Customer turn 1

**Customer (frustrated):** I returned my unused headphones 12 days ago (order SN-2048); the carrier shows it was delivered, but I still haven’t received my refund. I need a status update now.

**Support reply (unhelpful):** That's not our problem. You just need to wait.

**Intent/sentiment:** Refund request / Negative / Frustrated (frustration 6.8/10; Stable)

**Recommendations:** shipping_and_delivery.md — Delayed or Missing Packages (score 0.448); faq.md — Orders and Tracking (score 0.411); refund_policy.md — Returns Eligibility (score 0.400); refund_policy.md — Cancellations (score 0.383)

### Customer turn 2

**Customer (frustrated):** I’m not waiting indefinitely. This is unacceptable—give me a concrete timeline for the refund now.

**Support reply (helpful):** I'm sorry this has taken so long. I can review the return status; could you confirm the order ID?

**Intent/sentiment:** Refund request / Negative / Angry (frustration 8.5/10; Declining)

**Recommendations:** refund_policy.md — Escalation and Exceptions (score 0.576); refund_policy.md — Refund Timelines (score 0.519); refund_policy.md — Cancellations (score 0.436); faq.md — Payments (score 0.381)

### Customer turn 3

**Customer (frustrated):** The order ID is SN-2048 – I already gave you that. I need you to process the refund immediately, not keep asking me to wait.

**Support reply (unhelpful):** We already discussed this. Stop asking the same question.

**Intent/sentiment:** Refund request / Negative / Angry (frustration 8.0/10; Improving)

**Recommendations:** faq.md — Orders and Tracking (score 0.444); refund_policy.md — Refund Timelines (score 0.417); refund_policy.md — Escalation and Exceptions (score 0.407); faq.md — Payments (score 0.370)

### Customer turn 4

**Customer (frustrated):** I’ve already given you the order ID SN-2048. Process the refund immediately or put me on the supervisor’s line—stop making me wait.

**Support reply (helpful):** Thanks for confirming the return was received. I will check the refund step and explain what I can verify.

**Intent/sentiment:** Refund request / Negative / Angry (frustration 8.5/10; Declining)

**Recommendations:** refund_policy.md — Escalation and Exceptions (score 0.525); refund_policy.md — Refund Timelines (score 0.441); faq.md — Orders and Tracking (score 0.440); faq.md — Payments (score 0.368)

### Customer turn 5

**Customer (frustrated):** I need that verification now—give me a specific ETA for the refund, and if you can't confirm it within the next hour, transfer me to a supervisor.

**Support reply (unhelpful):** I cannot help with this. Try contacting someone else.

**Intent/sentiment:** Refund request / Negative / Angry (frustration 8.2/10; Improving)

**Recommendations:** refund_policy.md — Escalation and Exceptions (score 0.545); refund_policy.md — Refund Timelines (score 0.510); troubleshooting.md — Login and Verification (score 0.407); faq.md — Payments (score 0.370)

### Customer turn 6

**Customer (angry):** Escalate me to a supervisor immediately. I will not wait any longer; transfer me now or I will file a complaint.

**Support reply (helpful):** I understand why the delay is frustrating. I will take ownership and request a refund status review with the Payments team.

**Intent/sentiment:** Refund request / Negative / Angry (frustration 9.0/10; Declining)

**Recommendations:** troubleshooting.md — When to Escalate (score 0.534); refund_policy.md — Escalation and Exceptions (score 0.469)

### Customer turn 7

**Customer (frustrated):** I need a concrete ETA now—when will you have an answer from Payments? I expect an update within the next hour, otherwise I want this escalated further.

**Support reply (helpful):** I have requested the status review. I do not have a confirmed completion time yet, and I will share the next update when verified.

**Intent/sentiment:** Refund request / Negative / Angry (frustration 8.5/10; Improving)

**Recommendations:** faq.md — Payments (score 0.456); refund_policy.md — Escalation and Exceptions (score 0.371); refund_policy.md — Refund Timelines (score 0.368); shipping_and_delivery.md — Delayed or Missing Packages (score 0.353)

### Customer turn 8

**Customer (frustrated):** I need a specific time—when will you have an answer from Payments? I can't wait another hour; give me a deadline now or transfer me to a supervisor immediately.

**Support reply (helpful):** I will keep the case open until the Payments team confirms the refund status. Is there anything else about this return I should include?

**Intent/sentiment:** Refund request / Negative / Angry (frustration 8.2/10; Stable)

**Recommendations:** faq.md — Payments (score 0.457); refund_policy.md — Escalation and Exceptions (score 0.419); refund_policy.md — Refund Timelines (score 0.419); shipping_and_delivery.md — Order Processing (score 0.386)

## Reaction review

The simulator response after each reply is shown in the next turn. Inspect customer text, emotion, and frustration above to compare dismissive and ownership-taking replies. Any label marked as a mismatch is an observed model response, not a changed ground-truth label.

| Reply after turn | Quality | Frustration before | Next-turn frustration | Direction |
|---:|---|---:|---:|---|
| 1 | unhelpful | 6.8 | 8.5 | increased |
| 2 | helpful | 8.5 | 8.0 | decreased |
| 3 | unhelpful | 8.0 | 8.5 | increased |
| 4 | helpful | 8.5 | 8.2 | decreased |
| 5 | unhelpful | 8.2 | 9.0 | increased |
| 6 | helpful | 9.0 | 8.5 | decreased |
| 7 | helpful | 8.5 | 8.2 | decreased |

## Persistence verification

- Customer message rows: 8
- Agent reply rows: 8
- Turn analysis rows: 8
- Coaching feedback rows: 8
- Escalation rows: 8
- Agent-run rows: 32
- Recommendation rows: 30

## Limitations

This is one model-generated fictional conversation with scripted agent replies. It demonstrates behavior on this scenario only; it is not a human-rated consistency study. Simulator reactions are assessed from generated text and the model's per-turn sentiment outputs.
