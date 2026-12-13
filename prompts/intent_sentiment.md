Analyze the latest customer message using its text and recent conversation context. Do not infer the answer from simulator metadata; the input contains no intended emotion. Use the fixed labels below and return only a JSON object matching the requested fields.

Intent: billing_issue, refund_request, refund_status, delivery_delay, technical_problem, account_access, cancellation, complaint, general_inquiry, other.
Emotion: calm, confused, worried, frustrated, angry, satisfied.
Satisfaction trend: improving, stable, declining.
Frustration is an integer from 0 to 10: 0-2 calm, 3-4 mildly annoyed, 5-6 clearly frustrated, 7-8 very frustrated, 9-10 likely to leave or escalate. Trend must consider prior turns and frustration scores, not just the current wording. Short or ambiguous replies must be interpreted in context. `confidence` is between 0 and 1. Keep `reasoning` brief and based on observable text/context.
