import json
import logging
import time
from typing import List, Optional
from sqlalchemy.orm import Session
from app.models.session import AgentRun, EscalationScore
from app.schemas.analysis import IntentSentimentOutput
from app.schemas.escalation import (
    ESCALATION_ALERT_THRESHOLD,
    EscalationInput,
    EscalationOutput,
    derive_risk_level,
)
from app.schemas.simulator import ConversationTurn
from app.services.llm.groq_provider import get_llm_provider
from app.services.llm.prompt_manager import PromptManager, get_prompt_manager
from app.services.llm.provider import BaseLLMProvider

logger = logging.getLogger("support_coach.agents.escalation_risk")


class EscalationRiskMonitorAgent:
    """
    Evaluates customer escalation likelihood (0-100) based on latest message,
    conversation history, frustration level, emotional state, and sentiment trend.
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
        if not history:
            return "No prior conversation history (opening customer message)."
        return "\n".join(
            f"[Turn {t.turn_number}] {t.sender.capitalize()}: {t.text.strip()}"
            for t in history
        )

    @staticmethod
    def format_metrics(
        analysis: IntentSentimentOutput,
        previous_risk_scores: List[float],
    ) -> str:
        prev_scores_text = (
            ", ".join(f"{s:.1f}" for s in previous_risk_scores)
            if previous_risk_scores
            else "None"
        )
        return (
            f"Intent: {analysis.intent} | "
            f"Sentiment: {analysis.sentiment} | "
            f"Emotional State: {analysis.emotional_state} | "
            f"Frustration Level: {analysis.frustration_level:.1f}/10 | "
            f"Satisfaction Trend: {analysis.satisfaction_trend} | "
            f"Prior Escalation Scores: {prev_scores_text}"
        )

    async def assess_risk(
        self,
        esc_input: EscalationInput,
        *,
        db: Optional[Session] = None,
        session_id: Optional[str] = None,
        message_id: Optional[int] = None,
    ) -> EscalationOutput:
        """Evaluates escalation risk and optionally persists EscalationScore and AgentRun."""
        started = time.perf_counter()
        provider = self._resolve_provider()

        messages = self.prompt_manager.render(
            "escalation_risk",
            product_context=(esc_input.product_context or "General Customer Support").strip(),
            customer_message=esc_input.customer_message,
            intent_sentiment_summary=self.format_metrics(
                esc_input.intent_sentiment,
                esc_input.previous_risk_scores,
            ),
            conversation_history=self.format_conversation_history(esc_input.conversation_history),
        )

        logger.info(
            "Assessing escalation risk (frustration=%.1f, trend=%s, message_id=%s)",
            esc_input.intent_sentiment.frustration_level,
            esc_input.intent_sentiment.satisfaction_trend,
            message_id,
        )

        try:
            output = await provider.generate_structured(
                messages=messages,
                response_model=EscalationOutput,
                temperature=self.temperature,
                max_repair_retries=1,
            )

            canonical_level = derive_risk_level(output.risk_score)
            alert = output.risk_score >= ESCALATION_ALERT_THRESHOLD
            if output.risk_level != canonical_level or output.alert_triggered != alert:
                output = output.model_copy(
                    update={"risk_level": canonical_level, "alert_triggered": alert}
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
                    input_payload=esc_input.model_dump(),
                    error_message=str(exc),
                )
            raise

        latency_ms = int((time.perf_counter() - started) * 1000)
        if db is not None:
            if message_id is not None:
                self.persist_escalation(db=db, message_id=message_id, output=output)
            self._record_agent_run(
                db=db,
                session_id=session_id,
                message_id=message_id,
                status="success",
                latency_ms=latency_ms,
                input_payload=esc_input.model_dump(),
                output_payload=output.model_dump(),
            )

        return output

    @staticmethod
    def persist_escalation(
        db: Session,
        message_id: int,
        output: EscalationOutput,
        commit: bool = True,
    ) -> EscalationScore:
        """Persists or updates EscalationScore for the given customer message."""
        action_text = "\n".join(output.recommended_actions)
        existing = db.query(EscalationScore).filter(EscalationScore.message_id == message_id).first()
        if existing:
            existing.score = output.risk_score
            existing.level = output.risk_level
            existing.reasoning = output.reasoning
            existing.recommended_action = action_text
            existing.alert_triggered = output.alert_triggered
            record = existing
        else:
            record = EscalationScore(
                message_id=message_id,
                score=output.risk_score,
                level=output.risk_level,
                reasoning=output.reasoning,
                recommended_action=action_text,
                alert_triggered=output.alert_triggered,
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
        commit: bool = True,
    ) -> None:
        run = AgentRun(
            session_id=session_id,
            message_id=message_id,
            agent_name="escalation_risk_monitor",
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
