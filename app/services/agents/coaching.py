import json
import logging
import time
from typing import List, Optional
from sqlalchemy.orm import Session
from app.models.session import AgentRun, CoachingFeedback, CoachingTip
from app.schemas.analysis import IntentSentimentOutput
from app.schemas.coaching import CoachingInput, CoachingOutput
from app.schemas.recommendation import KnowledgeRecommendationOutput
from app.schemas.simulator import ConversationTurn
from app.services.llm.groq_provider import get_llm_provider
from app.services.llm.prompt_manager import PromptManager, get_prompt_manager
from app.services.llm.provider import BaseLLMProvider

logger = logging.getLogger("support_coach.agents.coaching")


class CoachingAgent:
    """
    Generates grounded response suggestions, evaluates communication quality
    (empathy, clarity, tone, accuracy, ownership), and produces actionable coaching tips.
    """

    def __init__(
        self,
        llm_provider: Optional[BaseLLMProvider] = None,
        prompt_manager: Optional[PromptManager] = None,
        temperature: float = 0.3,
    ):
        self._llm_provider = llm_provider
        self.prompt_manager = prompt_manager or get_prompt_manager()
        self.temperature = temperature

    def _resolve_provider(self) -> BaseLLMProvider:
        if self._llm_provider is not None:
            return self._llm_provider
        return get_llm_provider()

    @staticmethod
    def format_conversation_history(history: List[ConversationTurn]) -> str:
        if not history:
            return "No prior conversation history (opening customer message)."
        return "\n".join(
            f"[Turn {t.turn_number}] {t.sender.capitalize()}: {t.text.strip()}"
            for t in history
        )

    @staticmethod
    def format_intent_sentiment(analysis: IntentSentimentOutput) -> str:
        return (
            f"Intent: {analysis.intent} (confidence={analysis.confidence:.2f}) | "
            f"Sentiment: {analysis.sentiment} | "
            f"Emotional State: {analysis.emotional_state} | "
            f"Frustration Level: {analysis.frustration_level:.1f}/10 | "
            f"Satisfaction Trend: {analysis.satisfaction_trend}"
        )

    @staticmethod
    def format_retrieved_knowledge(rec_output: KnowledgeRecommendationOutput) -> str:
        if rec_output.retrieval_status != "success" or not rec_output.recommendations:
            return (
                "NO RELEVANT KNOWLEDGE BASE EVIDENCE RETRIEVED (retrieval_status=no_evidence). "
                "You must NOT invent policies, timelines, or technical instructions; set insufficient_knowledge=true."
            )
        lines = []
        for item in rec_output.recommendations:
            section_label = item.section or "General"
            lines.append(
                f"[Rank {item.rank} | Source: {item.source} (p.{item.page_number}) | "
                f"Section: {section_label} | Score: {item.relevance_score:.2f}]\n{item.content}"
            )
        return "\n\n".join(lines)

    async def generate_coaching(
        self,
        coaching_input: CoachingInput,
        *,
        db: Optional[Session] = None,
        session_id: Optional[str] = None,
        message_id: Optional[int] = None,
        agent_message_id: Optional[int] = None,
    ) -> CoachingOutput:
        """Generates and validates coaching output, optionally persisting CoachingFeedback & CoachingTips."""
        started = time.perf_counter()
        provider = self._resolve_provider()

        has_evidence = (
            coaching_input.knowledge_recommendations.retrieval_status == "success"
            and len(coaching_input.knowledge_recommendations.recommendations) > 0
        )

        messages = self.prompt_manager.render(
            "coaching_suggestion",
            product_context=(coaching_input.product_context or "General Customer Support").strip(),
            customer_message=coaching_input.customer_message,
            draft_agent_reply=(
                coaching_input.draft_agent_reply.strip()
                if coaching_input.draft_agent_reply
                else "None provided (generate optimal next reply)."
            ),
            intent_sentiment_summary=self.format_intent_sentiment(coaching_input.intent_sentiment),
            retrieved_knowledge=self.format_retrieved_knowledge(coaching_input.knowledge_recommendations),
            conversation_history=self.format_conversation_history(coaching_input.conversation_history),
        )

        logger.info(
            "Generating coaching feedback (has_evidence=%s, message_id=%s)",
            has_evidence,
            message_id,
        )

        try:
            output = await provider.generate_structured(
                messages=messages,
                response_model=CoachingOutput,
                temperature=self.temperature,
                max_repair_retries=1,
            )

            # Enforce explicit insufficient-knowledge signaling when RAG returned no evidence
            if not has_evidence and not output.insufficient_knowledge:
                output = output.model_copy(
                    update={
                        "insufficient_knowledge": True,
                        "knowledge_gap_note": output.knowledge_gap_note
                        or "No relevant knowledge-base evidence was retrieved for this query.",
                    }
                )
        except Exception as exc:
            latency_ms = int((time.perf_counter() - started) * 1000)
            if db is not None:
                self._record_agent_run(
                    db=db,
                    session_id=session_id,
                    message_id=message_id,
                    status="failed",
                    latency_ms=latency_ms,
                    input_payload=coaching_input.model_dump(),
                    error_message=str(exc),
                )
            raise

        latency_ms = int((time.perf_counter() - started) * 1000)
        if db is not None:
            if message_id is not None:
                self.persist_feedback(
                    db=db,
                    message_id=message_id,
                    output=output,
                    agent_message_id=agent_message_id,
                )
            self._record_agent_run(
                db=db,
                session_id=session_id,
                message_id=message_id,
                status="success",
                latency_ms=latency_ms,
                input_payload=coaching_input.model_dump(),
                output_payload=output.model_dump(),
            )

        return output

    @staticmethod
    def persist_feedback(
        db: Session,
        message_id: int,
        output: CoachingOutput,
        agent_message_id: Optional[int] = None,
        commit: bool = True,
    ) -> CoachingFeedback:
        """Persists or updates CoachingFeedback and associated CoachingTip rows."""
        existing = db.query(CoachingFeedback).filter(CoachingFeedback.message_id == message_id).first()
        if existing:
            existing.agent_message_id = agent_message_id
            existing.suggested_reply = output.suggested_reply
            existing.tone_score = output.tone_score
            existing.clarity_score = output.clarity_score
            db.query(CoachingTip).filter(CoachingTip.feedback_id == existing.id).delete()
            feedback = existing
        else:
            feedback = CoachingFeedback(
                message_id=message_id,
                agent_message_id=agent_message_id,
                suggested_reply=output.suggested_reply,
                tone_score=output.tone_score,
                clarity_score=output.clarity_score,
            )
            db.add(feedback)
            db.flush()

        for idx, tip in enumerate(output.coaching_tips, start=1):
            db.add(
                CoachingTip(
                    feedback_id=feedback.id,
                    category=tip.category,
                    tip_text=tip.tip_text,
                    position=idx,
                )
            )

        if commit:
            db.commit()
            db.refresh(feedback)
        else:
            db.flush()
        return feedback

    @staticmethod
    def _record_agent_run(
        db: Session,
        session_id: Optional[str],
        message_id: Optional[int],
        status: str,
        latency_ms: int,
        input_payload: Optional[dict] = None,
        output_payload: Optional[dict] = None,
        error_message: Optional[str] = None,
        commit: bool = True,
    ) -> None:
        run = AgentRun(
            session_id=session_id,
            message_id=message_id,
            agent_name="coaching_suggestion",
            status=status,
            attempts=1,
            latency_ms=latency_ms,
            input_json=json.dumps(input_payload) if input_payload is not None else None,
            output_json=json.dumps(output_payload) if output_payload is not None else None,
            error_message=error_message,
        )
        db.add(run)
        if commit:
            db.commit()
        else:
            db.flush()
