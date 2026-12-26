# Milestone 2 Agent Technical Walkthrough

**Status:** The user confirms that the team walkthrough has been completed. No attendee names, date, or specific explanation notes were supplied, so this document does not invent or record them.

## Purpose and architecture

The walkthrough explains two existing agents and how their outputs fit into one support turn. `TurnOrchestrator` runs Intent & Sentiment Analysis and Knowledge Recommendation concurrently in Stage A. Coaching and Escalation Risk run concurrently in Stage B after Stage A completes. The simulator supplies one customer message at a time. Pydantic schemas validate structured results, and the turn transaction persists the successful outputs.

## Agent 1: Intent & Sentiment Analysis

- **Role:** Classifies a customer message into the fixed intent and sentiment label sets and extracts relevant signals.
- **Input:** Current message plus the available turn/session context passed by the orchestrator.
- **Prompt files:** `app/services/llm/prompts/intent_classification.system.txt`, `intent_classification.user.txt`, `sentiment_analysis.system.txt`, and `sentiment_analysis.user.txt`.
- **Validation/output:** Pydantic `IntentClassificationOutput` and `SentimentAnalysisOutput`, combined for turn analysis. The persisted turn analysis records the validated labels and fields; an `AgentRun` captures agent execution status/metadata.
- **Tests:** `tests/test_intent_sentiment_agent.py`, `tests/test_prompt_files.py`, and orchestrator/API turn tests.
- **Questions for discussion:** What makes a fixed label useful to downstream agents? How should ambiguous or mixed sentiment be handled? Which tests distinguish schema failure from a valid classification?

## Agent 2: Knowledge Recommendation

- **Role:** Retrieves relevant knowledge-base evidence for the customer message and its classified intent.
- **Input:** Current customer message, intent/context, and indexed knowledge documents.
- **Prompt/configuration:** Retrieval uses the local embedding and ChromaDB pipeline; it is not a duplicate agent-level LLM prompt. The retrieval settings and evidence formatting live in the existing service implementation.
- **Validation/output:** Pydantic recommendation output contains source-linked evidence when retrieval finds relevant content, or an explicit no-evidence result. Recommendation rows and `AgentRun` metadata are persisted with the turn.
- **Tests:** `tests/test_knowledge_recommendation_agent.py`, `tests/test_retriever.py`, `tests/test_vector_store.py`, and `tests/test_milestone2_evaluation_assets.py`.
- **Evaluation evidence:** `data/evaluation/recommendation_acceptance_questions.json` covers specific, vague, and unanswerable cases; the report lists all three false-positive no-evidence results.
- **Questions for discussion:** How do source/section metadata help a coach verify advice? What does a no-evidence result mean? Which failure examples should inform a future retrieval change?

## Suggested 10-minute agenda

1. Trace one customer turn through both orchestration stages (2 minutes).
2. Inspect the two agents' input/output schemas and prompt/retrieval sources (3 minutes).
3. Review the relevant unit and integration tests (2 minutes).
4. Review the eight-turn demo timing/persistence and retrieval evaluation failures (2 minutes).
5. Ask the attendee to explain each agent's responsibility and one limitation in their own words (1 minute).

## Participation record

- Attendee(s): not supplied; not recorded
- Walkthrough date: not supplied; not recorded
- Actual completion: user confirmed complete; date not supplied
- Explanation evidence / notes: user confirmed the activity was completed; no specific explanations were supplied or recorded
