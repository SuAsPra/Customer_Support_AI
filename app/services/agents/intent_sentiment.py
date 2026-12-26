import asyncio
import json
import logging
import time
from typing import List, Optional
from sqlalchemy.orm import Session
from app.models.session import AgentRun, TurnAnalysis
from app.schemas.analysis import (
    IntentClassificationOutput,
    IntentSentimentInput,
    IntentSentimentOutput,
    SentimentAnalysisOutput,
)
from app.schemas.simulator import ConversationTurn
from app.services.llm.groq_provider import get_llm_provider
from app.services.llm.prompt_manager import PromptManager, get_prompt_manager
from app.services.llm.provider import BaseLLMProvider

logger = logging.getLogger("support_coach.agents.intent_sentiment")


class IntentSentimentAnalysisAgent:
    """
    Analyzes customer support messages to classify intent, sentiment,
    emotional state, numerical frustration level (0-10), and satisfaction trend.
    """

    def __init__(
        self,
        llm_provider: Optional[BaseLLMProvider] = None,
        prompt_manager: Optional[PromptManager] = None,
        temperature: float = 0.2,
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
        """Formats prior conversation history chronologically for analysis context."""
        if not history:
            return "No prior conversation history (opening message)."
        return "\n".join(
            f"[Turn {turn.turn_number}] {turn.sender.capitalize()}: {turn.text.strip()}"
            for turn in history
        )

    async def classify_intent(self, analysis_input: IntentSentimentInput) -> IntentClassificationOutput:
        """Classifies the customer message intent using the intent_classification prompt."""
        provider = self._resolve_provider()
        messages = self.prompt_manager.render(
            "intent_classification",
            product_context=(analysis_input.product_context or "General Customer Support").strip(),
            customer_message=analysis_input.customer_message,
            conversation_history=self.format_conversation_history(analysis_input.conversation_history),
        )
        return await provider.generate_structured(
            messages=messages,
            response_model=IntentClassificationOutput,
            temperature=self.temperature,
            max_repair_retries=1,
        )

    async def analyze_sentiment(self, analysis_input: IntentSentimentInput) -> SentimentAnalysisOutput:
        """Analyzes sentiment, emotional state, frustration level, and satisfaction trend."""
        provider = self._resolve_provider()
        prev_frustration = (
            f"{analysis_input.previous_frustration_level:.1f}/10"
            if analysis_input.previous_frustration_level is not None
            else "Unknown (no prior score)"
        )
        messages = self.prompt_manager.render(
            "sentiment_analysis",
            product_context=(analysis_input.product_context or "General Customer Support").strip(),
            previous_frustration_level=prev_frustration,
            customer_message=analysis_input.customer_message,
            conversation_history=self.format_conversation_history(analysis_input.conversation_history),
        )
        return await provider.generate_structured(
            messages=messages,
            response_model=SentimentAnalysisOutput,
            temperature=self.temperature,
            max_repair_retries=1,
        )

    async def analyze_turn(
        self,
        analysis_input: IntentSentimentInput,
        *,
        db: Optional[Session] = None,
        session_id: Optional[str] = None,
        message_id: Optional[int] = None,
    ) -> IntentSentimentOutput:
        """
        Runs intent classification and sentiment analysis concurrently, validates
        combined output with Pydantic, and optionally persists TurnAnalysis / AgentRun.
        """
        started = time.perf_counter()
        logger.info(
            "Analyzing customer turn (history_len=%d, message_id=%s)",
            len(analysis_input.conversation_history),
            message_id,
        )

        try:
            intent_res, sentiment_res = await asyncio.gather(
                self.classify_intent(analysis_input),
                self.analyze_sentiment(analysis_input),
            )

            rationale_parts = [
                part.strip()
                for part in (intent_res.rationale, sentiment_res.rationale)
                if part and part.strip()
            ]
            combined = IntentSentimentOutput(
                intent=intent_res.intent,
                sentiment=sentiment_res.sentiment,
                emotional_state=sentiment_res.emotional_state,
                frustration_level=sentiment_res.frustration_level,
                satisfaction_trend=sentiment_res.satisfaction_trend,
                confidence=intent_res.confidence,
                rationale=" | ".join(rationale_parts) if rationale_parts else None,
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
                    input_payload=analysis_input.model_dump(),
                    error_message=str(exc),
                )
            raise

        latency_ms = int((time.perf_counter() - started) * 1000)
        if db is not None:
            if message_id is not None:
                self.persist_analysis(db=db, message_id=message_id, output=combined)
            self._record_agent_run(
                db=db,
                session_id=session_id,
                message_id=message_id,
                status="success",
                latency_ms=latency_ms,
                input_payload=analysis_input.model_dump(),
                output_payload=combined.model_dump(),
            )

        return combined

    @staticmethod
    def persist_analysis(
        db: Session,
        message_id: int,
        output: IntentSentimentOutput,
        commit: bool = True,
    ) -> TurnAnalysis:
        """Persists or updates TurnAnalysis for the given customer message."""
        existing = db.query(TurnAnalysis).filter(TurnAnalysis.message_id == message_id).first()
        if existing:
            existing.intent = output.intent
            existing.emotion = output.emotional_state
            existing.frustration_level = output.frustration_level
            existing.satisfaction_trend = output.satisfaction_trend.lower()
            existing.confidence = output.confidence
            record = existing
        else:
            record = TurnAnalysis(
                message_id=message_id,
                intent=output.intent,
                emotion=output.emotional_state,
                frustration_level=output.frustration_level,
                satisfaction_trend=output.satisfaction_trend.lower(),
                confidence=output.confidence,
            )
            db.add(record)

        if commit:
            db.commit()
            db.refresh(record)
        else:
            db.flush()
        return record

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
    ) -> None:
        run = AgentRun(
            session_id=session_id,
            message_id=message_id,
            agent_name="intent_sentiment_analysis",
            status=status,
            attempts=1,
            latency_ms=latency_ms,
            input_json=json.dumps(input_payload) if input_payload is not None else None,
            output_json=json.dumps(output_payload) if output_payload is not None else None,
            error_message=error_message,
        )
        db.add(run)
        db.commit()
