# Milestone 2: Run, Demo, and Explain the Project

This runbook is for demonstrating the Customer Support AI backend from Windows PowerShell. The backend is used through Swagger; a separate frontend is not required.

## What Milestone 2 demonstrates

For each customer turn, the application:

1. In **Simulator** mode, asks the customer simulator for the next customer message and its intended emotion/state.
2. Runs **intent and sentiment analysis** on the customer message and available conversation history.
3. Searches the indexed knowledge base and returns **ranked evidence with source and section**. If evidence is found, the knowledge agent also explains why it is relevant.
4. Saves the turn analysis and recommendations. The human/scripted support-agent reply is saved separately and becomes context for the next simulator turn.

The application provides coaching evidence; it does **not** automatically write or send the support agent's reply. The simulator's `intended_emotion` is a reference label and is not supplied to the sentiment analyzer.

## 1. Start from the project root

Open PowerShell:

```powershell
cd C:\Customer_Support_AI
```

The project has already been set up with Python 3.12 and `.venv`. Confirm that the virtual-environment interpreter exists:

```powershell
.\.venv\Scripts\python.exe --version
```

Expected: Python 3.12.x. Use this interpreter for every command below so you do not accidentally run a different Python installation.

### First-time setup only

Skip this section if `.venv` and the project dependencies are already installed.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

The local embedding model may download the first time the app indexes or searches documents. Allow the download to finish.

## 2. Check LLM configuration without exposing credentials

The project reads `.env` from the repository root. **Do not overwrite an existing `.env`; do not paste it into chat, terminal output, screenshots, or Git.**

If `.env` does not exist, create it once:

```powershell
if (-not (Test-Path .env)) {
    Copy-Item .env.example .env
}
```

Open `.env` privately in VS Code and check that your chosen provider, model, base URL, and key match that provider. For an OpenRouter-compatible setup, the values should follow this shape:

```dotenv
LLM_PROVIDER="openai-compatible"
LLM_API_KEY="<your-private-provider-key>"
LLM_BASE_URL="https://openrouter.ai/api/v1"
LLM_MODEL="<a-model-id-supported-by-your-provider>"
LLM_TIMEOUT_SECONDS=60
KNOWLEDGE_QUERY_REWRITE=False
```

Use the model ID that is already working for your account; do not copy the placeholder key above. The endpoint must support OpenAI-compatible Chat Completions and JSON-object responses. Ollama can also be used with its OpenAI-compatible `/v1` endpoint. The app does not directly implement native Gemini or Anthropic APIs.

`KNOWLEDGE_QUERY_REWRITE=False` avoids an additional provider call for every knowledge query. Do not change working `.env` settings just for the demo. The sample `.env.example` uses the OpenRouter `/api/v1` URL; the user's existing `.env` is not changed by this runbook.

## 3. Run the tests

Before the presentation, run:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Expected: **44 passed**. Deprecation/configuration warnings may appear; they are not test failures. These tests use fakes for LLM calls, so passing tests do not prove the live provider is reachable or that model quality targets are met.

## 4. Start the backend

In PowerShell, from `C:\Customer_Support_AI`:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Keep this terminal open. Wait until Uvicorn says the application is ready. In a browser, open:

- Swagger: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
- Health check: [http://127.0.0.1:8000/api/health](http://127.0.0.1:8000/api/health)

If port 8000 is already in use, stop the other server or start this one with `--port 8001`, then use port 8001 in the browser.

## 5. Confirm the app and knowledge base

In Swagger:

1. Expand **GET `/api/health`**.
2. Select **Try it out**, then **Execute**.
3. Expect HTTP 200 and `"status": "healthy"`. This checks the app only; it does not check the LLM provider.
4. Expand **GET `/api/kb/documents**, select **Try it out**, then **Execute**.
5. Confirm the four ShopNest Markdown documents show `"status": "indexed"` and a positive `chunk_count`:
   - `faq.md`
   - `refund_policy.md`
   - `shipping_and_delivery.md`
   - `troubleshooting.md`

Do not upload the same documents again if they are already indexed. If the list is empty, use **POST `/api/kb/documents`** in Swagger to upload the four files from `sample_kb\shopnest\`. The app infers Markdown from `.md`; use product domain `ecommerce`.

## 6. Demo A — manual customer turn (controlled example)

This demonstrates analysis and knowledge retrieval without asking the simulator to invent the first customer message.

### A. Create a manual session

1. Expand **POST `/api/sessions`**.
2. Select **Try it out**.
3. Enter:

```json
{
  "mode": "manual",
  "product_context": "ShopNest e-commerce support",
  "scenario": "The customer wants to check the status of a card refund after returning an order.",
  "persona": "concerned customer",
  "emotional_progression": "The customer is initially concerned; respond to clear and empathetic help naturally."
}
```

4. Select **Execute**. Expect HTTP 201.
5. Copy the `id` from the response. It looks like `sess-...`; this is the `session_id` used in the next requests.

### B. Submit the customer's message

1. Expand **POST `/api/sessions/{session_id}/turns`**.
2. Select **Try it out** and paste the copied session ID into `session_id`.
3. For a manual session, use this request body:

```json
{
  "customer_message": "My return shows as delivered, but I don't see the refund yet. Where can I check whether it has been approved? I paid by card."
}
```

4. Select **Execute**. Expect HTTP 200. Allow extra time for the configured LLM.
5. In the response, point out:
   - `customer_message`: the exact message analyzed.
   - `analysis.intent`: expected to be related to `refund_status`.
   - `analysis.emotion`, `frustration_level`, `satisfaction_trend`, and `confidence`: the model's estimates; exact values can vary.
   - `knowledge.recommendations`: retrieved evidence, including source, section, snippet, and relevance score. For this example, relevant evidence should come from `refund_policy.md`.
   - `knowledge.no_relevant_result`: whether the retriever found evidence above its configured threshold.
   - `elapsed_ms`: sentiment/recommendation processing time; simulator generation is not included.
   - `intended_emotion`: `null` because this is a manually supplied message, not a simulator-generated one.

The refund policy says to check **Orders > select the order > Refund Status**. After approval, card posting typically takes **5–7 business days**. Do not claim a specific refund was approved; the app has no access to the customer's account.

### C. Save the support agent's reply

Use **POST `/api/sessions/{session_id}/messages/{message_id}/reply`**:

- `session_id`: same session ID.
- `message_id`: the `message_id` from the turn response.
- Body:

```json
{
  "text": "I can help you check the refund status in Orders. If it is approved, a card refund can take 5–7 business days to appear. Please don't send card numbers, CVV, PINs, or OTPs here."
}
```

Expect HTTP 201. This saves the support reply; it does not send a message to a real customer.

## 7. Demo B — customer simulator and the next turn

This demonstrates how the simulator reacts to the support reply. Create a second session so the demo starts cleanly.

### A. Create a simulator session

Use **POST `/api/sessions`** with:

```json
{
  "mode": "simulator",
  "product_context": "ShopNest e-commerce support",
  "scenario": "The customer returned an order and is concerned that the card refund has not appeared.",
  "persona": "impatient but polite",
  "emotional_progression": "Start concerned and somewhat frustrated. React naturally to the agent's helpfulness or lack of help; do not assume the issue is resolved."
}
```

Execute and copy the returned `id`.

### B. Generate the first customer turn

Use **POST `/api/sessions/{session_id}/turns`** with the simulator session ID and this body:

```json
{}
```

Expect HTTP 200. The app asks the simulator to create a customer message, then runs sentiment analysis and knowledge retrieval for it. Show:

- `customer_message`
- `intended_emotion` and `conversation_state` from the simulator
- the separate `analysis` result from the sentiment analyzer
- any grounded `knowledge.recommendations`

The intended emotion and analyzed emotion may differ. That is useful to show: the intended label is for evaluation, while the sentiment model independently classifies the conversation.

### C. Reply, then generate another turn

1. Copy `message_id` from the first turn.
2. Call **POST `/api/sessions/{session_id}/messages/{message_id}/reply** with:

```json
{
  "text": "I'm sorry this is taking longer than expected. Please check Orders > Refund Status for the approval date. You don't need to share any payment credentials."
}
```

3. Call **POST `/api/sessions/{session_id}/turns** again with `{}`.
4. Compare the second `customer_message`, `intended_emotion`, sentiment analysis, and recommendations with the first turn. The simulator receives the earlier conversation, including the agent reply.

The model may resolve or escalate the scenario early, and its emotional progression is not guaranteed. Show the actual output rather than promising that every helpful response lowers frustration.

## 8. Explain the three Milestone 2 components

Use this explanation during the demo:

1. **Customer Simulator:** takes the scenario, persona, emotional progression, and conversation history; returns one customer message plus an intended emotion and conversation state.
2. **Intent and Sentiment Agent:** classifies the current customer message using its history and prior frustration levels. It returns one intent, emotion, frustration score from 0–10, satisfaction trend, confidence, and a short reason.
3. **Knowledge Recommendation Agent:** searches local embeddings in Chroma for relevant knowledge-base chunks. It returns source-linked evidence or an explicit no-relevant-result flag. If results exist, the LLM explains why the chunks relate to the query.
4. **Turn pipeline:** in simulator mode, generates the customer message first, then runs sentiment and knowledge work in parallel, validates the outputs, and saves the results. The reply endpoint stores the human/scripted response for later context.

**Important boundary:** recommendations are evidence for the support agent, not an automatically generated customer-facing answer. The system cannot look up a real order, verify a payment, or approve a refund.

## 9. Milestone 2 evaluation work

### Sentiment: two reviewers, then evaluation

The prepared set has 36 fictional cases: 12 tuning and 24 held-out. Draft labels are not reviewed ground truth.

1. If sheets need to be recreated:

   ```powershell
   .\.venv\Scripts\python.exe data\evaluation\prepare_review_sheets.py
   ```

2. Give `review_sheets\sentiment_reviewer_1.csv` to one teammate and `sentiment_reviewer_2.csv` to another. They label independently using [the annotation guide](C:/Customer_Support_AI/data/evaluation/ANNOTATION_GUIDE.md). Do not show either reviewer the draft labels or the other person's sheet.
3. Run reconciliation:

   ```powershell
   .\.venv\Scripts\python.exe data\evaluation\reconcile_sentiment.py
   ```

   If there are disagreements, the script creates `review_sheets\sentiment_adjudication.csv` and exits without claiming labels are final. Discuss each disagreement, fill `adjudicated_value` and `rationale`, then rerun:

   ```powershell
   .\.venv\Scripts\python.exe data\evaluation\reconcile_sentiment.py --adjudication-csv data\evaluation\review_sheets\sentiment_adjudication.csv
   ```

4. After the reviewed file exists, evaluate the held-out split:

   ```powershell
   .\.venv\Scripts\python.exe data\evaluation\evaluate_sentiment.py --dataset data\evaluation\sentiment_test_set_reviewed.jsonl --split held_out
   ```

This makes provider calls. If you use `--use-draft-labels`, report the result only as a **provisional smoke check**, never as final accuracy.

### Retrieval: reproduce the recorded comparisons

The M2 evaluator uses an isolated temporary database/vector index and the generated ApexGear PDFs. It does not modify the ShopNest application index.

```powershell
.\.venv\Scripts\python.exe data\evaluation\evaluate_retrieval_m2.py --mode latest --top-k 3 --chunk-size 180
.\.venv\Scripts\python.exe data\evaluation\evaluate_retrieval_m2.py --mode context --top-k 3 --chunk-size 180
.\.venv\Scripts\python.exe data\evaluation\evaluate_retrieval_m2.py --mode context --top-k 5 --chunk-size 240
.\.venv\Scripts\python.exe data\evaluation\evaluate_retrieval_m2.py --mode context --top-k 3 --chunk-size 180 --threshold 0.65
```

Recorded results on this sample set:

| Setup | Answerable source/section hits | No-answer accuracy |
|---|---:|---:|
| Latest-only, top-3, threshold 0.35 | 24/28 (85.7%) | 2/4 (50%) |
| Context, top-3, threshold 0.35 | 28/28 (100%) | 0/4 (0%) |
| Context, top-3, threshold 0.65 | 21/28 source; 20/28 section | 4/4 (100%) |

This shows a retrieval/abstention trade-off; it does **not** establish that the production KB or generated answers are correct. The optional `--mode rewrite` makes 32 LLM calls for the 32-question set. Run it only if provider quota allows and you need that comparison.

### Simulator: generate and score the 12-run matrix

List the IDs:

```powershell
.\.venv\Scripts\python.exe data\evaluation\run_simulator.py --list-runs
```

Run each listed ID, for example:

```powershell
.\.venv\Scripts\python.exe data\evaluation\run_simulator.py --run-id duplicate_charge__impatient__helpful
```

Each run targets 8 customer turns and saves a transcript under `data\evaluation\simulator_runs\`. This harness calls the simulator only; it does not call sentiment or retrieval. If a conversation ends before 8 turns, the output is marked incomplete and should not be scored as a completed run. The full matrix can require about 96 simulator calls; spread it across sessions/days if your provider has a free-tier limit.

Have two teammates score each completed transcript independently using `review_sheets\simulator_reviewer_1.csv` and `review_sheets\simulator_reviewer_2.csv`. Score scenario consistency, persona consistency, emotional progression, naturalness, and variety from 1–5, and cite transcript turns as evidence. Do not fill scores for runs that were not generated and reviewed.

## 10. Screenshots to capture

Capture these browser/terminal views for the milestone presentation. Hide tokens and credentials; never screenshot `.env` or request headers containing `Authorization`.

1. **App running:** Swagger `/docs` with the API sections visible.
2. **Health and KB:** successful `/api/health` response and `/api/kb/documents` showing the four ShopNest files indexed.
3. **Session setup:** successful manual or simulator session creation with its returned ID. You may blur the ID if required by your course.
4. **Analyzed turn:** expanded turn response showing `analysis`, `knowledge`, `message_id`, and `elapsed_ms`; include a source/section recommendation if returned.
5. **Simulator separation:** simulator response showing `intended_emotion` next to the independently generated `analysis.emotion`.
6. **History/reply loop:** saved reply followed by the next simulator turn.
7. **Evaluation evidence:** the retrieval result table from `docs\milestone2_test_report.md`; include reviewer scores only after reviewers complete them.

Do not present the provisional sentiment draft labels as human-verified results. Do not claim the simulator scoring matrix is complete until the transcripts and both reviewers' scores exist.

## 11. Short presentation script

> “Milestone 2 adds a customer simulator, an intent-and-sentiment analyzer, and source-grounded knowledge recommendations. I create a support session, submit or generate a customer turn, and the system returns structured analysis and relevant knowledge evidence. In simulator mode, I save an agent reply and generate the next customer turn so it can react to the conversation. The intended simulator emotion is stored separately from sentiment analysis. We have 36 sentiment cases, 32 retrieval questions, and a 12-run simulator plan. Our local retrieval tests show strong answerable retrieval but a no-answer trade-off, so we are not claiming final quality until human review and the remaining runs are complete.”

## 12. Troubleshooting

| Symptom | What to check |
|---|---|
| Health endpoint works, but turn returns HTTP 503 | The app is running but `LLM_PROVIDER` or `LLM_MODEL` is missing/disabled. Check `.env` privately. |
| Turn returns HTTP 502 or provider authorization error | Check provider key, exact base URL (OpenRouter uses `/api/v1`), model availability, provider quota, and timeout. Never paste the key into a screenshot. |
| Turn is slow | Hosted free models can be slow. Wait for the request; avoid clicking Execute multiple times, which can create duplicate turns or extra provider calls. |
| Knowledge list is empty or a recommendation is absent | Confirm the four documents are indexed. A no-result response is possible when evidence is below the retrieval threshold; do not invent a source. |
| HTTP 404 on a turn or reply | Use the exact session ID and message ID returned by the immediately preceding responses. |
| HTTP 409 when saving a reply | That customer turn already has an agent reply; generate the next turn instead of submitting another reply. |
| Port 8000 is unavailable | Start Uvicorn on `--port 8001` and open Swagger on port 8001. |
| First search/upload takes a long time | The local embedding model may still be loading/downloading. Wait for the first operation to finish. |

When finished, stop the backend with **Ctrl+C** in the Uvicorn terminal. Do not delete the SQLite database or Chroma directory; they contain the local session and knowledge-base data.
