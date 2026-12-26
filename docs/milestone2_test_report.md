# Milestone 2 Consolidated Test and Evaluation Report

Report date: 2026-12-12

## Automated regression suite

Command: `py -m pytest -q`

Result: **98 passed, 0 failed, 0 skipped**, with 5,747 warnings, in 22.68 seconds. Warnings were primarily deprecations in the current Python/pytest-asyncio and SQLAlchemy stack, plus a pytest cache warning on Windows. No warning was treated as a test failure.

### Historical count reconciliation

The previous implementation summary stated 88 tests: 35 Milestone 1 and 53 Milestone 2. The listed Milestone 2 files actually contain 56 tests: `test_orchestration.py` has five rather than three, and `test_api_turns.py` has four rather than three. Therefore the established baseline was 91 (35 + 56). This work added seven regression tests: four evaluation asset/scoring tests and three prompt-file tests. The resulting suite has 98 tests.

## Live eight-turn demonstration

The real Groq run used `openai/gpt-oss-120b` and completed eight customer turns for a ShopNest delayed-refund scenario with an impatient persona. It used isolated temporary SQLite and ChromaDB storage. All eight turns produced fixed-label intent/sentiment outputs, successful source-linked retrieval, coaching and escalation outputs. The persisted record counts were eight customer messages, eight replies, eight turn analyses, eight coaching records, eight escalation records, 32 orchestration agent runs, and 30 recommendation records.

The runner measured simulator generation, total orchestration, and individual agent latency for every turn. The full transcript, per-turn results, timing tables, and persistence checks are in `docs/evaluation/eight_turn_conversation.md` and `.json`. Across the seven transitions following an agent reply, the simulator's frustration score moved in the expected direction after all three scripted unhelpful replies and all four scripted helpful replies. This is a single model-generated demonstration; reaction quality was not independently human-rated.

Earlier live attempts encountered provider rate limiting/timeouts, and one attempt exceeded a 1,024-token completion budget. The completed run used demo-process-only settings of 2,048 completion tokens, a 90-second timeout, and 60-second gaps between requests. Application defaults and `.env` were not changed for those settings. These retries and operating constraints are retained here to explain the final run conditions.

## Knowledge Recommendation evaluation

The isolated benchmark evaluated 41 questions: 31 specific answerable questions, five vague questions, and five unanswerable questions. Results:

- Overall expected-outcome accuracy: 38/41 (92.7%).
- Specific source hit@4: 31/31 (100%).
- Specific section hit@4: 30/31 (96.8%).
- No-evidence accuracy for vague and unanswerable questions: 7/10 (70%).
- Failures: V005, U004, and U005 returned evidence where the expected outcome was no evidence.

The per-question evidence and exact retrieved source/section/score are in `docs/evaluation/recommendation_evaluation_report.md`. The benchmark is limited to the included sample knowledge bases and expected annotations.

## Sentiment evaluation

All 30 candidate customer messages have human-reviewed gold labels, reviewed by Shashank Sekhar Jena on 2026-12-13. The saved `openai/gpt-oss-120b` predictions cover the same 30 unique message IDs. Running `py data/evaluation/evaluate_sentiment.py --use-saved-predictions` produced accuracy 0.9000, macro precision 0.9074, macro recall 0.9167, and macro F1 0.9025. Per-class precision/recall/F1 and the confusion matrix are in `docs/evaluation/sentiment_evaluation_report.md`. Misclassifications: S007 (Neutral → Negative), S025 (Neutral → Positive), and S028 (Neutral → Negative). The dataset contains synthetic candidate utterances and is too small to establish production performance.

## Engineering decisions and limitations

- Prompt strings were moved unchanged into ten separate UTF-8 files. Regression tests compare SHA-256 hashes of the loaded strings to the original strings and exercise template formatting.
- Recommendation evaluation builds isolated temporary relational and vector stores and cleans them after execution; benchmark ingestion did not alter application databases.
- False-positive no-evidence retrievals are reported as failures and were not hidden by changing labels or thresholds.
- Sentiment evaluation is complete for this 30-message synthetic set, and the user confirms the team walkthrough is complete. Walkthrough attendance details, date, and specific explanations were not supplied and are not recorded. See `docs/evaluation/milestone2_acceptance_checklist.md` and `docs/team_agent_walkthrough.md`.
- Evaluation results characterize these fixed datasets and a single fictional live demonstration. They do not establish production quality or broad model performance.
