# Milestone 2 Test Report

> **Status: Evaluation assets prepared; final quality evaluation pending.** This report separates prior smoke observations from unrun milestone benchmarks. Draft sentiment labels are not human gold labels. Do not mark the milestone complete until the pending reviewer and evaluation work is recorded below.

## Test environment and evidence

- Python: 3.12.6 in the project `.venv`.
- LLM: prior live smoke test used the configured OpenRouter-compatible endpoint and `nvidia/nemotron-3-ultra-550b-a55b:free`. Credentials are intentionally not recorded.
- Knowledge base: prior smoke test confirmed four indexed ShopNest Markdown documents. The offline retrieval evaluation uses four generated ApexGear PDFs and an isolated temporary database/vector index.
- Current automated tests: `pytest -q` passed 44 tests; the focused evaluation-asset tests passed 5 tests after the final dataset assertions. Pytest emitted 50 existing deprecation/configuration warnings. Unit tests do not establish model-quality results.
- Current asset counts: 36 sentiment messages (12 tuning / 24 held-out), 32 retrieval questions (including five contextual follow-ups and four unanswerable cases), and 12 planned simulator runs.
- Human-reviewed labels, completed simulator transcripts/scores, and aggregate M2 accuracy measurements: **not yet available**.

## Prior live smoke observations — not a benchmark

The earlier live smoke run confirmed a successful provider connection and end-to-end agent/API calls after correcting the OpenRouter base URL. It was not a controlled or repeated evaluation.

- A sample response to a helpful agent reply did not reduce observed frustration: the score moved from 5 to 6. This is a quality issue to investigate, not an aggregate result.
- Retrieval returned one strong match plus tangential results in a sample. No hit@3 or no-answer accuracy was calculated.
- Three sample turn latencies were approximately 17.6 s, 40.3 s, and 8.1 s (the last was a no-match case). This sample is too small for a mean/p95 claim and is well above the approximately 5 s target in at least two cases.
- The previous full automated test run passed 39 tests. Automated test success does not establish sentiment accuracy, simulator realism, or retrieval quality.

Do not include API keys, `.env` contents, or screenshots that expose credentials in evidence.

## Customer simulator realism

### Method and assets

`data/evaluation/simulator_run_plan.json` defines 3 scenarios × 2 personas × 2 scripted-response conditions = 12 runs. Each run should generate at least 8 customer turns. `run_simulator.py` calls the simulator only; it does not call sentiment or retrieval, so the planned model-call load is lower than a full API turn.

Two reviewers independently score scenario consistency, persona consistency, emotional progression, naturalness, and variety from 1–5 using the generated sheets. Record specific transcript turns for each score.

### Results

| Metric | Helpful replies | Unhelpful replies | Status |
|---|---:|---:|---|
| Completed 8+ customer-turn runs | TBD | TBD | Not yet run |
| Mean scenario consistency | TBD | TBD | Not yet reviewed |
| Mean persona consistency | TBD | TBD | Not yet reviewed |
| Mean emotional progression | TBD | TBD | Not yet reviewed |
| Mean naturalness | TBD | TBD | Not yet reviewed |
| Mean variety | TBD | TBD | Not yet reviewed |
| Reviewer agreement / notes | TBD | TBD | Not yet reviewed |

### Failures and changes

Pending simulator runs and independent reviews. The prior smoke observation that frustration rose from 5 to 6 after a helpful reply should be investigated with the controlled paired runs.

## Intent and sentiment accuracy

### Method and assets

`data/evaluation/sentiment_test_set.jsonl` contains 36 fictional cases, with 12 tuning and 24 held-out examples. The `draft_labels` are provisional and must not be reported as final accuracy. Two reviewers should annotate separately, then disagreements must be adjudicated with a rationale. Use the reviewed JSONL as the evaluator input.

### Results

| Field | Correct / total | Accuracy or error | Status |
|---|---:|---:|---|
| Intent | TBD | TBD | Awaiting independent labels and held-out evaluation |
| Emotion | TBD | TBD | Awaiting independent labels and held-out evaluation |
| Satisfaction trend | TBD | TBD | Awaiting independent labels and held-out evaluation |
| Frustration within 1 point | TBD | TBD | Awaiting independent labels |
| Frustration MAE | TBD | TBD | Awaiting independent labels |
| Reviewer disagreements / adjudications | TBD | TBD | Awaiting two completed sheets |

### Errors and changes

Pending human annotations and held-out model evaluation. Do not tune prompts against the 24 held-out messages.

## Knowledge recommendation retrieval

### Method and assets

The retrieval set has 32 questions: 28 answerable questions grounded in the ApexGear sample PDFs and four unanswerable questions. Five answerable cases use vague latest messages with conversation history. The evaluator reports source hit@k and source-plus-section hit@k separately, as well as no-answer accuracy and false positives.

Run latest-message-only and context-enriched comparisons at two top-k or chunk-size settings. Optional LLM query rewriting costs one model request per question and is a separate comparison. The script creates an isolated temporary vector index and does not alter the application's existing KB index.

### Results

The following local retrieval runs were executed against the generated ApexGear PDFs with a fresh temporary index per run. `source hit@k` and `section hit@k` use only the 28 answerable questions; no-answer accuracy uses only the four unanswerable questions. These are sample-document retrieval results, not production KB or answer-generation results.

| Query mode / top-k / chunk size / threshold | Questions | Source hit@k | Section hit@k | No-answer accuracy | Mean retrieval ms |
|---|---:|---:|---:|---:|---:|
| Latest-only / 3 / 180 / 0.35 | 32 | 85.7% (24/28) | 85.7% (24/28) | 50% (2/4) | 37.3 |
| Context / 3 / 180 / 0.35 | 32 | 100% (28/28) | 100% (28/28) | 0% (0/4) | 36.7 |
| Context / 5 / 240 / 0.35 | 32 | 100% (28/28) | 100% (28/28) | 0% (0/4) | 37.3 |
| Context / 3 / 180 / 0.65 | 32 | 75% (21/28) | 71.4% (20/28) | 100% (4/4) | 37.2 |
| LLM rewrite | 32 | TBD | TBD | TBD | Not run; would make 32 provider calls |

At threshold 0.35, context enrichment recovered all answerable sections but returned evidence for all four unanswerable questions. Raising the threshold to 0.65 prevented those four false positives but reduced answerable source/section hits. This trade-off means there is no selected production setting yet; inspect the per-question result JSON and review abstention behavior before deciding.

### Misses and changes

The context/0.35 false positives are the four account/store-specific questions Q29–Q32. The 0.65 run abstained on all four but missed seven answerable sources and eight expected sections. No production threshold change has been made. Results are saved in `data/evaluation/retrieval_results_*.json`; the LLM rewrite comparison remains unrun to avoid spending 32 model calls without an explicit decision to use provider quota.

## Per-turn latency and persistence

| Metric | Result | Status / target |
|---|---:|---|
| Prior sample turn latency | ~17.6 s, ~40.3 s, ~8.1 s | Three smoke calls only; not mean/p95 |
| Local retrieval + query embedding latency, mean | ~37 ms | Measured for the retrieval evaluator only; excludes LLM analysis/recommendation |
| Analysis + recommendation latency, mean | TBD | Target about 5 s or less |
| Analysis + recommendation latency, p95 | TBD | Requires larger controlled run |
| Schema validation failures / retries | TBD | Capture from final evaluation |
| Persistence failures | TBD | Re-run integration tests |

## Reproducible commands

Run from the repository root using the project virtual environment:

```powershell
python data/evaluation/prepare_review_sheets.py
python data/evaluation/run_simulator.py --list-runs
python data/evaluation/run_simulator.py --run-id duplicate_charge__impatient__helpful
python data/evaluation/evaluate_retrieval_m2.py --mode latest --top-k 3 --chunk-size 180
python data/evaluation/evaluate_retrieval_m2.py --mode context --top-k 3 --chunk-size 180
python data/evaluation/evaluate_retrieval_m2.py --mode context --top-k 5 --chunk-size 240
python data/evaluation/evaluate_retrieval_m2.py --mode rewrite --top-k 3
```

The sentiment evaluator refuses to score without adjudicated labels. After completing/reconciling both sheets:

```powershell
python data/evaluation/reconcile_sentiment.py
python data/evaluation/evaluate_sentiment.py --dataset data/evaluation/sentiment_test_set_reviewed.jsonl --split held_out
```

The reconciliation command may first create `review_sheets/sentiment_adjudication.csv` and exit with disagreements still unresolved. Fill in an agreed label and rationale for each row, then rerun with `--adjudication-csv data/evaluation/review_sheets/sentiment_adjudication.csv`.

## Overall conclusion and remaining risks

Milestone 2 is not complete. The test assets and execution paths are prepared, but human review and controlled model evaluations remain. Prior live checks identified at least one emotional-progression miss, tangential retrieval results, and slow sample latency. Complete the paired simulator runs, sentiment adjudication, retrieval-setting comparisons, and final latency/persistence checks before claiming the acceptance targets are met.
