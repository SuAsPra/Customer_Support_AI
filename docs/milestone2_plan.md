# Milestone 2 Plan — Simulator, Sentiment, and Knowledge Agents

## Status

The code foundation is in place: prompt files, schema-validated LLM calls with one output-validation retry, the three agent services, context-enriched retrieval, parallel sentiment/retrieval execution, persistence, and turn/reply API endpoints. The evaluation assets are now prepared: 36 sentiment cases, a 32-question retrieval set, an isolated retrieval evaluator, a 12-run simulator matrix, and independent reviewer-sheet generators.

The milestone is **not yet complete**. The sentiment labels are provisional until two reviewers annotate and disagreements are adjudicated. The new evaluation suites and simulator matrix have not yet produced final quality results. A prior live smoke test connected to the configured OpenRouter-compatible endpoint, but that is not a measured benchmark. Do not treat draft labels, smoke checks, or code tests as quality evidence.

## Work plan

| Phase | Work | Evidence / exit criteria | Owner |
|---|---|---|---|
| 1. Configure and smoke-test | Select an OpenAI-compatible provider or Ollama model; keep credentials in local `.env`; index the ShopNest documents; run one manual and one simulator turn through `/docs`. | Successful structured outputs; source-linked KB chunks or explicit no-match; outputs saved; API key absent from Git. | Integration owner |
| 2. Simulator quality | Confirm at least 3 scenarios and 2 personas; for each scenario/persona combination run two scripted 8-turn conversations, one helpful/empathetic and one dismissive/unhelpful. Have two teammates score consistency, persona, emotional progression, naturalness, and variety from 1–5. | At least 12 conversations / 96 turns; paired scores and failures recorded; evidence that helpful replies calm the customer and poor replies worsen the interaction. | Simulator owner + reviewers |
| 3. Sentiment evaluation | Prepared `sentiment_test_set.jsonl` with 36 cases (12 tuning / 24 held-out), independent reviewer sheets, and a reconciliation tool. Two teammates label independently, reconcile disagreements, run the agent, and calculate per-field accuracy plus frustration error within one point. | Still pending: reviewed labels, error analysis, and measured results. Draft labels are not a pass condition. | Sentiment owner + two labelers |
| 4. Retrieval evaluation | Extended the existing questions to 32, including five vague conversational turns with history and four explicitly unanswerable questions. `evaluate_retrieval_m2.py` compares latest-message-only, history-enriched, and optional LLM-rewritten queries. | Initial local comparisons at two top-k/chunk-size settings are recorded in the report. Threshold trade-offs remain unresolved, and the optional LLM rewrite comparison is pending. | Knowledge owner |
| 5. End-to-end and report | Run repeatable tests, measure analysis/retrieval latency per turn, inspect persistence and schema failures, fix failures one variable at a time, and prepare the 8+ turn demo. | Honest report with methods, dataset sizes, numeric results, failure examples, decisions, and a complete demo; analysis/retrieval target is about 5 seconds per turn. | Whole team |

## Prepared evaluation assets

Keep the following under `data/evaluation/` and `docs/`:

- `data/evaluation/sentiment_test_set.jsonl`: 36 fictional cases, draft labels, challenge tags, and tuning/held-out split. Draft labels must not be reported as human-reviewed.
- `data/evaluation/test_questions.json`: 32 retrieval questions with expected source/section, context for vague follow-ups, and four unanswerable cases.
- `data/evaluation/simulator_run_plan.json`: three scenarios, two personas per scenario, and helpful/unhelpful scripted replies.
- `data/evaluation/prepare_review_sheets.py`: creates separate sentiment and simulator sheets for two reviewers.
- `data/evaluation/reconcile_sentiment.py`: preserves independent labels and requires a reasoned human decision for disagreements.
- `data/evaluation/evaluate_sentiment.py`, `evaluate_retrieval_m2.py`, and `run_simulator.py`: Milestone 2 evaluators/harnesses; the original `evaluate_retrieval.py` remains the Milestone 1 top-1/top-4 evaluator. Live LLM quality tests are not run automatically by unit tests.
- `data/evaluation/ANNOTATION_GUIDE.md`: annotation definitions and run instructions.
- `docs/milestone2_test_report.md`: use as the evidence log; populate only with runs and reviews that actually happened.

Do not tune prompts on the held-out test cases. Keep customer examples fictional or appropriately anonymized.

## Suggested two-week schedule

### Week 3

1. Review Milestone 1 feedback and choose/configure the LLM endpoint.
2. Verify simulator personas and emotional progression through the API.
3. Generate reviewer sheets, independently label the sentiment set, and adjudicate disagreements.
4. Run initial sentiment and simulator checks; record defects before changing prompts.

### Week 4

1. Run latest-message-only and history-enriched retrieval comparisons; test a second top-k setting.
2. Fix the highest-impact failures, changing one prompt/configuration at a time.
3. Run all final evaluations, calculate latency and accuracy metrics, and complete the report.
4. Rehearse the 8+ turn end-to-end demo and have every teammate explain at least two agents and their tests.

## Evaluation commands

Run these from the repository root with the project virtual environment active:

```powershell
python data/evaluation/prepare_review_sheets.py
python data/evaluation/run_simulator.py --list-runs
python data/evaluation/run_simulator.py --run-id duplicate_charge__impatient__helpful
python data/evaluation/evaluate_retrieval_m2.py --mode latest --top-k 3
python data/evaluation/evaluate_retrieval_m2.py --mode context --top-k 3
python data/evaluation/evaluate_retrieval_m2.py --mode context --top-k 5
```

`--mode rewrite` performs one LLM call per retrieval question and should be run only when the configured provider is available. The sentiment evaluator defaults to adjudicated labels and refuses to score while they are missing; use `--use-draft-labels` only for an explicitly provisional smoke check. See `data/evaluation/ANNOTATION_GUIDE.md` for the review and reconciliation steps.

## Current API flow

1. Create a session with `POST /api/sessions`.
2. For simulator mode, call `POST /api/sessions/{session_id}/turns` with `{}`. For manual/replay messages, include `{"customer_message":"..."}`.
3. Review the sentiment analysis, recommendations, intended simulator emotion, and elapsed time returned by the turn endpoint.
4. Submit the human or scripted response to `POST /api/sessions/{session_id}/messages/{message_id}/reply`.
5. Repeat until the simulator indicates resolved, escalated, or abandoned.

The endpoint reports intended simulator emotion for evaluation and persists it separately. The sentiment agent receives only the conversation text and previous frustration scores.
