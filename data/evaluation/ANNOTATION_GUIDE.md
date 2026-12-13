# Milestone 2 Evaluation and Review Guide

## Dataset status

`sentiment_test_set.jsonl` contains 36 fictional cases: 12 tuning cases and 24 held-out cases. Its `draft_labels` are provisional reference suggestions, not human annotations or final gold labels. Keep them out of the reviewer sheets. Do not tune prompts on held-out examples.

Run `python data/evaluation/prepare_review_sheets.py` to create two independent sentiment sheets and two independent simulator scoring sheets under `data/evaluation/review_sheets/`. Give one reviewer each file pair. Reviewers should work separately and must not see the draft labels or each other's entries before submission.

## Sentiment labels

Use the fixed labels below. Choose the customer's primary intent and current expressed emotion, not an emotion attributed to the simulator or inferred only from the scenario.

### Intent

| Label | Meaning |
|---|---|
| `billing_issue` | Charge, payment, authorization hold, or billing discrepancy |
| `refund_request` | Asking to initiate or issue a refund |
| `refund_status` | Asking about the progress or status of an existing refund |
| `delivery_delay` | Shipping, tracking, late, lost, or missing delivery |
| `technical_problem` | Product setup, malfunction, or troubleshooting |
| `account_access` | Sign-in, password reset, locked account, or account access |
| `cancellation` | Asking to cancel an order or subscription |
| `complaint` | General dissatisfaction or repeated service failure without a more specific primary intent |
| `general_inquiry` | General product, policy, or service question |
| `other` | Not covered by the support intents above |

### Emotion

Choose one current emotion: `calm`, `confused`, `worried`, `frustrated`, `angry`, or `satisfied`. Sarcasm and polite wording do not automatically mean calm; use the full message and relevant history.

### Frustration and satisfaction trend

- `frustration_level_0_to_10`: integer from 0 (no expressed frustration) to 10 (extreme frustration). Score the current customer message in context.
- `satisfaction_trend`: `improving`, `stable`, or `declining` relative to the preceding conversation. With no meaningful evidence of change, choose `stable`.
- Add a short note for ambiguous, mixed-emotion, sarcastic, or context-dependent cases.

After both reviewers finish, use the reconciliation tool to compare their labels. It automatically carries through exact agreements and writes a CSV containing only disagreements. Discuss those rows, enter the agreed value and rationale, then rerun the tool with that CSV. Preserve original reviewer sheets; do not overwrite either independent submission.

## Simulator scoring

The run plan contains 3 scenarios × 2 personas × 2 reply conditions = 12 conversations. Generate each run with `python data/evaluation/run_simulator.py --run-id <run_id>`; list IDs with `--list-runs`. A complete run needs at least 8 customer turns. If the simulator ends early, mark it incomplete and do not score it as a completed run.

Each reviewer scores the same transcript independently from 1 to 5:

- **Scenario consistency** — customer facts and goal remain coherent.
- **Persona consistency** — voice and behavior fit the assigned persona.
- **Emotional progression** — the customer reacts plausibly to helpful versus unhelpful agent replies.
- **Naturalness** — messages sound like plausible customer chat.
- **Variety** — messages do not repeat the same wording or point without reason.

For each score, include at least one concrete transcript turn as evidence. Compare helpful and unhelpful runs for the same scenario/persona pair. Do not invent scores for runs that were not generated and reviewed.

## Running evaluations

From the repository root, with the project environment active:

```powershell
python data/evaluation/evaluate_sentiment.py --split held_out
python data/evaluation/evaluate_sentiment.py --split held_out --use-draft-labels
python data/evaluation/evaluate_retrieval_m2.py --mode latest --top-k 3
python data/evaluation/evaluate_retrieval_m2.py --mode context --top-k 3
python data/evaluation/evaluate_retrieval_m2.py --mode rewrite --top-k 3
```

The first sentiment command intentionally refuses to score until adjudicated labels are present. The draft-label option is only for a provisional smoke check. The rewrite retrieval mode makes one LLM request per question; compare its output with `context`, which uses conversation history without an LLM rewrite. Retrieval indexing uses a fresh temporary vector store, so existing application indexes are not modified.

The original `evaluate_retrieval.py` remains the Milestone 1 top-1/top-4 evaluator for Q01–Q16. Use `evaluate_retrieval_m2.py` for the expanded set, contextual queries, hit@k, and no-answer metrics.

For final sentiment evaluation, reconcile and then pass the reviewed file explicitly:

```powershell
python data/evaluation/reconcile_sentiment.py
python data/evaluation/reconcile_sentiment.py --adjudication-csv data/evaluation/review_sheets/sentiment_adjudication.csv
python data/evaluation/evaluate_sentiment.py --dataset data/evaluation/sentiment_test_set_reviewed.jsonl --split held_out
```

The retrieval evaluator reports source/section hit@k and correct no-match accuracy separately. It is not a measure of answer-generation correctness. Record model, prompt, top-k, threshold, and date with each evaluation. Do not put credentials in results.
