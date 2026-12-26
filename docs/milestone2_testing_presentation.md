# Milestone 2 Testing: College Presentation Guide

## Verified result

The latest full regression run was:

```text
98 passed, 0 failed, 0 skipped
```

The run reported 5,747 warnings, primarily Python 3.14/pytest-asyncio and SQLAlchemy deprecations, plus Windows pytest cache warnings. The warnings did not fail tests.

The 98 tests comprise 35 Milestone 1 tests and 63 Milestone 2 tests. The Milestone 2 files below contain 63 tests.

## Milestone 2 test-file inventory

| File | Tests | Main checks |
|---|---:|---|
| `tests/test_customer_simulator.py` | 11 | Valid and invalid output/retry, persona/scenario consistency, no invented policies, history propagation, simulator API multi-turn completion, wrong-mode rejection, and API error mapping. |
| `tests/test_intent_sentiment_agent.py` | 8 | Intent and sentiment cases, emotion/frustration, history in prompts, malformed/missing output fields, Pydantic validation, and turn-analysis/AgentRun persistence. |
| `tests/test_knowledge_recommendation_agent.py` | 6 | Local real-RAG retrieval and persistence, ranking/deduplication, no evidence, invalid retrieval output, and input validation. |
| `tests/test_coaching_agent.py` | 5 | Structured coaching and knowledge grounding, insufficient evidence, malformed-output retry, provider failure recording, and feedback/tips/AgentRun persistence. |
| `tests/test_escalation_agent.py` | 6 | Risk levels, escalating signals, schema validation, malformed output, provider failure, and persistence. |
| `tests/test_llm_provider.py` | 9 | Provider response, missing key, authentication failure without secret leakage, timeouts, rate limits, malformed JSON, repair retry, and prompt rendering. |
| `tests/test_orchestration.py` | 5 | Complete turn persistence, Stage A concurrency, duplicate turn avoidance, rollback, clean retry, timing, and history propagation. |
| `tests/test_api_turns.py` | 4 | Message/list/detail endpoints, invalid IDs/ownership, timeout response, and an 11-step simulator-session workflow. |
| `tests/test_models_day3.py` | 2 | Coaching/tips/escalation persistence, uniqueness, foreign keys, and cascade deletion. |
| `tests/test_milestone2_evaluation_assets.py` | 4 | Human-reviewed labels/metadata, recommendation benchmark shape, metric/error calculation, and dataset builder source preservation. |
| `tests/test_prompt_files.py` | 3 | Prompt content hashes, loading all ten prompt files, and placeholder rendering. |

The files have overlapping test types. For example, agent files mostly test component behavior but also include database persistence; the recommendation-agent file includes real local RAG integration.

### Test categories

- **Unit/component:** the five agent suites and `test_llm_provider.py` test individual behavior and error handling. Their LLM responses are mocked.
- **Integration:** `test_orchestration.py` exercises the two-stage turn pipeline, database writes, rollback, and retry. The real-RAG tests in `test_knowledge_recommendation_agent.py` integrate local embeddings, ChromaDB, and SQLite.
- **API:** `test_api_turns.py` tests the turn API. Three simulator endpoint tests are also in `test_customer_simulator.py`.
- **Persistence:** orchestration, agent persistence tests, API workflow, and `test_models_day3.py` check database records and relationships.
- **Regression:** `test_milestone2_evaluation_assets.py` and `test_prompt_files.py` protect evaluation data and externalized prompt behavior.

`tests/test_api_session.py` covers session setup/transcript APIs; `tests/test_api_kb.py` covers knowledge-base APIs. Those are Milestone 1 tests. `tests/test_live_api.py` and `tests/verify_persistence.py` are standalone Milestone 1 scripts and are not part of the 98 collected pytest tests.

## Agent and provider details

- **Customer Simulator:** tests JSON output and retry, scenario/persona consistency, history, and simulator endpoints.
- **Intent & Sentiment Analysis:** tests fixed-label outputs, frustration/emotion, context propagation, schema errors, and persistence.
- **Knowledge Recommendation:** tests evidence retrieval, ordering/deduplication, explicit no-evidence, invalid retrieval, and persisted source links.
- **Coaching:** tests structured and grounded suggestions, insufficient-evidence handling, repair/retry behavior, and persistence.
- **Escalation Risk Monitor:** tests risk levels and signals, output validation, retry/error behavior, and persisted escalation records.

All five agents and provider tests use mocked LLM responses in pytest. `GroqProvider` behavior is tested through a mocked async Groq client; these tests do **not** call Groq. Real Groq inference was verified separately and is represented by the saved sentiment predictions and eight-turn transcript. The sentiment scoring command below uses those saved predictions and makes no LLM request.

The two-stage pipeline tests use delayed fake calls to verify concurrency and timing logic. They do not measure live Groq latency. Persistence tests use temporary/test SQLite and ChromaDB fixtures.

## Exact PowerShell commands

Run from the project root:

```powershell
Set-Location 'D:\ai assistant'
```

Run all 63 Milestone 2 tests:

```powershell
py -m pytest -q tests/test_customer_simulator.py tests/test_intent_sentiment_agent.py tests/test_knowledge_recommendation_agent.py tests/test_coaching_agent.py tests/test_escalation_agent.py tests/test_llm_provider.py tests/test_orchestration.py tests/test_api_turns.py tests/test_models_day3.py tests/test_milestone2_evaluation_assets.py tests/test_prompt_files.py
```

Run each agent’s tests:

```powershell
py -m pytest -q tests/test_customer_simulator.py
py -m pytest -q tests/test_intent_sentiment_agent.py
py -m pytest -q tests/test_knowledge_recommendation_agent.py
py -m pytest -q tests/test_coaching_agent.py
py -m pytest -q tests/test_escalation_agent.py
```

Run Groq-provider, orchestration, API, persistence, and regression groups:

```powershell
py -m pytest -q tests/test_llm_provider.py
py -m pytest -q tests/test_orchestration.py
py -m pytest -q tests/test_api_turns.py tests/test_customer_simulator.py
py -m pytest -q tests/test_models_day3.py tests/test_intent_sentiment_agent.py::test_intent_sentiment_persists_turn_analysis_and_agent_run tests/test_knowledge_recommendation_agent.py::test_persist_recommendations_and_agent_run_with_real_rag tests/test_coaching_agent.py::test_coaching_persistence_feedback_tips_and_agent_run tests/test_escalation_agent.py::test_escalation_provider_failure_and_persistence
py -m pytest -q tests/test_milestone2_evaluation_assets.py tests/test_prompt_files.py
```

Run the complete suite (verified result: 98 passed):

```powershell
py -m pytest -q
```

### Sentiment evaluation using saved predictions

This version writes its report to the Windows temp directory so the demonstration does not overwrite the project report:

```powershell
$sentimentReport = Join-Path $env:TEMP 'milestone2-sentiment-demo.md'
py data/evaluation/evaluate_sentiment.py --use-saved-predictions --report $sentimentReport
Get-Content $sentimentReport | Select-String 'Scored messages|Accuracy|Macro F1|S007|S025|S028'
```

Expected results: 30 scored messages, 0.9000 accuracy, 0.9025 macro F1, and errors S007, S025, and S028. The standard command `py data/evaluation/evaluate_sentiment.py --use-saved-predictions` writes to `docs/evaluation/sentiment_evaluation_report.md` instead.

### Recommendation evaluation

This runs local embedding/retrieval against the 41-question dataset using temporary SQLite and ChromaDB storage. The report is directed to temp:

```powershell
$recommendationReport = Join-Path $env:TEMP 'milestone2-recommendation-demo.md'
py data/evaluation/evaluate_recommendations.py --report $recommendationReport
Get-Content $recommendationReport | Select-String 'Questions:|Overall expected-outcome accuracy|Specific source hit|Vague/unanswerable|Failures'
```

Recorded result: 38/41 overall expected-outcome accuracy (92.7%); specific source hit@4 31/31; vague/unanswerable no-evidence accuracy 7/10. Three false-positive evidence results are listed in the report.

## Five-minute terminal demonstration

The following sequence demonstrates parallel work, persistence/API behavior, mocked provider handling, and real saved-prediction scoring. It avoids live Groq requests.

**1. Set the project directory**

```powershell
Set-Location 'D:\ai assistant'
```

**2. Show concurrency and history/timing tests**

```powershell
py -m pytest -q tests/test_orchestration.py::test_orchestrator_runs_stage_a_concurrently_and_avoids_duplicate_turns tests/test_orchestration.py::test_orchestrator_concurrent_stage_timing_and_history_propagation
```

Expected: 2 passed. Say: “Independent Stage A work runs concurrently, and the tests check turn timing and context propagation.”

**3. Show API workflow and transaction retry**

```powershell
py -m pytest -q tests/test_api_turns.py::test_complete_simulator_session_11_step_api_workflow tests/test_orchestration.py::test_orchestrator_rolls_back_on_stage_b_failure_and_allows_clean_retry
```

Expected: 2 passed. Say: “The API workflow persists agent outputs, while a failed Stage B turn rolls back and can be retried cleanly.”

**4. Show provider behavior with mock responses**

```powershell
py -m pytest -q tests/test_llm_provider.py
```

Expected: 9 passed. Say: “These cover Groq request handling and failure cases with a mocked client, so this step makes no API request.”

**5. Show the 30-message sentiment evaluation**

```powershell
$sentimentReport = Join-Path $env:TEMP 'milestone2-sentiment-demo.md'
py data/evaluation/evaluate_sentiment.py --use-saved-predictions --report $sentimentReport
Get-Content $sentimentReport | Select-String 'Accuracy|Macro F1|S007|S025|S028'
```

Expected: 30 scored; accuracy 0.9000; macro F1 0.9025; three misclassifications. Say: “The labels are human-reviewed; this compares them with saved real-model predictions.”

**6. Show the full-suite result**

```powershell
py -m pytest -q
```

Expected: 98 passed, 0 failed, 0 skipped. This full-suite command has been verified; allow time for the local environment’s pytest startup and RAG tests.

The eight-turn Groq demo command is `py data/evaluation/run_eight_turn_demo.py`. It makes live model requests, writes transcript outputs unless alternate paths are supplied, and waits 60 seconds between customer turns. It takes longer than five minutes, so use the saved transcript for this presentation rather than rerunning it live.

## Results to present

- **Full regression suite:** 98 passed, 0 failed, 0 skipped (5,747 warnings).
- **Sentiment:** 30 human-reviewed messages; 0.9000 accuracy; 0.9025 macro F1; three errors.
- **Knowledge recommendation:** 41 questions; 38/41 expected outcomes; specific source hit@4 31/31; vague/unanswerable no-evidence accuracy 7/10.
- **Interpretation:** These are fixed local test/evaluation sets. The sentiment examples are synthetic, and these results do not establish general production performance.
