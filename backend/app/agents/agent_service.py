
from app.services.llm_service import llm_service

from app.services.rag_service import retrieve_knowledge

from app.agents.prompts import (
    INTENT_ANALYSIS_PROMPT,
    KNOWLEDGE_PROMPT,
    COACHING_PROMPT,
    ESCALATION_PROMPT,
    CUSTOMER_SIMULATOR_PROMPT,
    SUMMARY_PROMPT,
    AGENT_EVALUATION_PROMPT
)


# --------------------------------------------------
# AGENT 1: INTENT AND SENTIMENT ANALYSIS
# --------------------------------------------------



def analyze_customer_message(
    customer_message: str,
    conversation_history: list[dict] | None = None,
    session_metadata: dict | None = None
) -> dict:

    conversation_history = conversation_history or []
    session_metadata = session_metadata or {}

    result = llm_service.generate_json(
        system_prompt=INTENT_ANALYSIS_PROMPT,
        user_prompt=f"""
LATEST CUSTOMER MESSAGE:

{customer_message}

PREVIOUS CONVERSATION HISTORY:

{conversation_history}

AVAILABLE SESSION METADATA:

{session_metadata}

INSTRUCTIONS:

1. Classify the latest customer message using conversation context.
2. Extract entities explicitly mentioned in the message.
3. Use available session metadata for missing entities.
4. Do not overwrite an entity explicitly extracted from the message.
5. Do not invent information.
6. Classify urgency based on the customer's actual situation.

Return the required JSON structure.
"""
    )

    if not isinstance(result, dict):
        raise ValueError("Intent agent returned invalid output.")

    allowed_intents = {
        "order_tracking", "delayed_delivery", "cancellation",
        "refund", "return", "damaged_product", "payment_issue",
        "product_information", "complaint", "general_inquiry", "other"
    }

    allowed_sentiments = {"positive", "neutral", "negative"}

    allowed_emotions = {
        "happy", "frustrated", "angry", "confused",
        "worried", "disappointed", "neutral"
    }

    allowed_urgencies = {"low", "medium", "high"}

    intent = str(result.get("intent", "other")).lower()
    sentiment = str(result.get("sentiment", "neutral")).lower()
    emotion = str(result.get("emotion", "neutral")).lower()
    urgency = str(result.get("urgency", "medium")).lower()

    result["intent"] = (
        intent if intent in allowed_intents else "other"
    )
    result["sentiment"] = (
        sentiment if sentiment in allowed_sentiments else "neutral"
    )
    result["emotion"] = (
        emotion if emotion in allowed_emotions else "neutral"
    )
    result["urgency"] = (
        urgency if urgency in allowed_urgencies else "medium"
    )

    try:
        confidence = float(result.get("confidence", 0))
    except (TypeError, ValueError):
        confidence = 0.0

    result["confidence"] = max(0.0, min(1.0, confidence))

    if not isinstance(result.get("entities"), dict):
        result["entities"] = {}

    entities = result["entities"]

    # Use session metadata when the LLM did not extract an entity.
    metadata_mapping = {
        "order_id": "order_id",
        "product": "product",
        "date": "date",
        "amount": "amount",
        "payment_method": "payment_method",
        "tracking_number": "tracking_number"
    }

    for entity_key, metadata_key in metadata_mapping.items():
        if not entities.get(entity_key):
            metadata_value = session_metadata.get(metadata_key)

            if metadata_value is not None:
                entities[entity_key] = metadata_value

    entities.setdefault("other", [])

    if not isinstance(entities["other"], list):
        entities["other"] = []

    if not isinstance(result.get("analysis_summary"), str):
        result["analysis_summary"] = ""

    return result




# --------------------------------------------------
# AGENT 2: KNOWLEDGE RECOMMENDATION
# --------------------------------------------------

def knowledge_recommendation(
    customer_message: str,
    intent: str,
    top_k: int = 5
) -> dict:

    # Retrieve relevant documents using RAG.
    retrieved_chunks = retrieve_knowledge(
        query=customer_message,
        top_k=top_k
    )

    # Format retrieved information safely.
    knowledge_context = "\n\n".join(
        [
            (
                f"Source: {chunk.get('metadata', {}).get('document_title', 'Unknown')}\n"
                f"Content: {chunk.get('content', '')}"
            )
            for chunk in retrieved_chunks
        ]
    )

    if not knowledge_context:
        knowledge_context = (
            "No relevant knowledge base information was found."
        )

    result = llm_service.generate_json(
        system_prompt=KNOWLEDGE_PROMPT,
        user_prompt=f"""
Customer message:

{customer_message}

Customer intent:

{intent}

Retrieved knowledge:

{knowledge_context}

Identify the relevant policy information and determine
whether the retrieved knowledge is sufficient.
"""
    )

    result["retrieved_chunks"] = retrieved_chunks

    return result


# --------------------------------------------------
# AGENT 3: COACHING AND RESPONSE SUGGESTION
# --------------------------------------------------

def coaching_and_response(
    customer_message: str,
    analysis: dict,
    knowledge: dict,
    conversation_history: list[dict] | None = None,
    customer_name: str | None = None
) -> dict:

    conversation_history = conversation_history or []

    customer_name = (
        customer_name.strip()
        if isinstance(customer_name, str)
        else ""
    )

    if not customer_name:
        customer_name = "Not provided"

    # Extract relevant knowledge without unnecessary
    # vector metadata.
    retrieved_chunks = knowledge.get(
        "retrieved_chunks",
        []
    )

    knowledge_context = "\n\n".join(
        [
            (
                f"Source: {chunk.get('metadata', {}).get('document_title', 'Unknown')}\n"
                f"Content: {chunk.get('content', '')}"
            )
            for chunk in retrieved_chunks
        ]
    )

    if not knowledge_context:
        knowledge_context = (
            knowledge.get("knowledge_summary")
            or "No relevant knowledge base information found."
        )

    result = llm_service.generate_json(
        system_prompt=COACHING_PROMPT,
        user_prompt=f"""
CUSTOMER NAME:

{customer_name}

LATEST CUSTOMER MESSAGE:

{customer_message}

CUSTOMER INTENT AND SENTIMENT:

{analysis}

KNOWLEDGE RECOMMENDATION:

{knowledge.get('knowledge_summary', '')}

KNOWLEDGE SUFFICIENCY:

{knowledge.get('knowledge_sufficient', False)}

RELEVANT SHOP EASE KNOWLEDGE:

{knowledge_context}

CONVERSATION HISTORY:

{conversation_history}

YOUR TASK:

Understand the customer's actual concern using all
the information above.

Generate a personalised, accurate and natural response
that directly addresses the customer's latest message.

Use the provided customer name naturally when appropriate.
Do not ask for information already available.

Keep the suggested customer response to 2-3 sentences
and approximately 40 words maximum.

Do not invent policies, order information or promises.

Return the required JSON structure.
"""
    )

    # Keep a predictable response structure.
    if not isinstance(result, dict):
        result = {}

    result.setdefault("suggested_response", "")
    result.setdefault("tone", "professional")
    result.setdefault("clarity_score", 0)
    result.setdefault("empathy_score", 0)
    result.setdefault("professionalism_score", 0)
    result.setdefault("scores", {})
    result.setdefault("strengths", [])
    result.setdefault("improvement_areas", [])
    result.setdefault("feedback", "")

    return result


# --------------------------------------------------
# AGENT 4: ESCALATION RISK MONITOR
# --------------------------------------------------

def monitor_escalation_risk(
    customer_message: str,
    analysis: dict,
    conversation_history: list[dict] | None = None
) -> dict:

    conversation_history = conversation_history or []

    result = llm_service.generate_json(
        system_prompt=ESCALATION_PROMPT,
        user_prompt=f"""
Customer message:

{customer_message}

Intent and sentiment analysis:

{analysis}

Conversation history:

{conversation_history}

Evaluate the customer's escalation risk objectively.
"""
    )

    # Ensure risk score is within valid range.
    score = float(
        result.get("risk_score", 0)
    )

    score = max(
        0,
        min(100, score)
    )

    result["risk_score"] = score

    # Normalize risk levels.
    if score <= 30:
        result["risk_level"] = "low"

    elif score <= 60:
        result["risk_level"] = "medium"

    elif score <= 80:
        result["risk_level"] = "high"

    else:
        result["risk_level"] = "critical"

    return result


# --------------------------------------------------
# AGENT 5: CUSTOMER SIMULATOR
# --------------------------------------------------


def simulate_customer_message(
    scenario: str,
    customer_name: str | None,
    difficulty: str = "medium",
    behavior: str = "realistic",
    conversation_history: list[dict] | None = None
) -> dict:

    conversation_history = conversation_history or []

    # Calculate the next customer turn.
    turn_number = sum(
        1 for message in conversation_history
        if message.get("role") == "customer"
    ) + 1

    prompt = CUSTOMER_SIMULATOR_PROMPT

    prompt = prompt.replace(
        "{scenario}",
        scenario or "General customer support issue"
    )
    prompt = prompt.replace(
        "{customer_name}",
        customer_name or "Unknown customer"
    )
    prompt = prompt.replace(
        "{difficulty}",
        difficulty or "medium"
    )
    prompt = prompt.replace(
        "{behavior}",
        behavior or "realistic"
    )

    result = llm_service.generate_json(
        system_prompt=prompt,
        user_prompt=f"""
CUSTOMER TURN NUMBER: {turn_number}

CONVERSATION HISTORY:
{conversation_history}

Generate only the next customer message.

Consider how the customer should naturally react
to the support agent's previous response.
"""
    )

    if not isinstance(result, dict):
        raise ValueError("Simulator returned an invalid JSON structure.")

    customer_message = result.get("customer_message")

    if not isinstance(customer_message, str) or not customer_message.strip():
        raise ValueError("Simulator did not generate a valid customer message.")

    # Normalize the output structure.
    result["customer_message"] = customer_message.strip()
    result["customer_emotion"] = str(
        result.get("customer_emotion", "neutral")
    ).lower()

    result["turn_goal"] = str(
        result.get("turn_goal", "Explain the issue and seek assistance.")
    )

    result["issue_resolved"] = (
        result.get("issue_resolved", False) is True
    )

    result["turn_number"] = turn_number

    return result



# --------------------------------------------------
# AGENT 6: POST-INTERACTION SUMMARY
# --------------------------------------------------

def generate_session_summary(
    conversation_history: list[dict],
    coaching_records: list[dict],
    escalation_records: list[dict]
) -> dict:

    result = llm_service.generate_json(
        system_prompt=SUMMARY_PROMPT,
        user_prompt=f"""
Complete conversation:

{conversation_history}

Coaching records:

{coaching_records}

Escalation records:

{escalation_records}

Generate an objective session summary.
"""
    )

    return result
# --------------------------------------------------
# AGENT RESPONSE EVALUATION
# --------------------------------------------------

def evaluate_agent_response(
    customer_message: str,
    agent_response: str,
    conversation_history: list[dict] | None = None,
    knowledge: dict | None = None
) -> dict:

    conversation_history = conversation_history or []

    knowledge = knowledge or {}

    user_prompt = f"""
CUSTOMER'S LATEST MESSAGE:

{customer_message}

AGENT'S ACTUAL RESPONSE:

{agent_response}

CONVERSATION HISTORY:

{conversation_history}

RELEVANT KNOWLEDGE BASE INFORMATION:

{knowledge}

Evaluate the actual agent response for:

1. Clarity
2. Empathy
3. Professionalism
4. Accuracy
5. Relevance

Return all scores between 0 and 100.

Follow the required JSON structure in the system prompt.
"""

    result = llm_service.generate_json(
        system_prompt=AGENT_EVALUATION_PROMPT,
        user_prompt=user_prompt
    )

    return result
