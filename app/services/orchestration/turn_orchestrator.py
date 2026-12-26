import asyncio
import json
import logging
import time
from typing import Any, Awaitable, List, Optional, Tuple, TypeVar
from sqlalchemy.orm import Session
from app.models.session import AgentRun, Message as MessageModel, Session as SessionModel
from app.schemas.analysis import IntentSentimentInput
from app.schemas.coaching import CoachingInput
from app.schemas.escalation import EscalationInput
from app.schemas.recommendation import KnowledgeRecommendationInput
from app.schemas.simulator import ConversationTurn
from app.schemas.turn import (
    AgentExecutionInfo,
    MessageCreateRequest,
    MessageSummary,
    TurnPipelineResult,
)
from app.services.agents.coaching import CoachingAgent
from app.services.agents.escalation_risk import EscalationRiskMonitorAgent
from app.services.agents.intent_sentiment import IntentSentimentAnalysisAgent
from app.services.agents.knowledge_recommendation import KnowledgeRecommendationAgent

logger = logging.getLogger("support_coach.orchestration.turn")

T = TypeVar("T")


class OrchestrationError(Exception):
    """Raised when turn orchestration fails due to an unexpected internal error."""
    pass


class TurnOrchestrator:
    """
    Coordinates the real-time per-turn coaching pipeline:
    1. Persist incoming message
    2. Stage A (concurrent): Intent & Sentiment Analysis + Knowledge Recommendation (RAG)
    3. Stage B (concurrent): Coaching & Response Suggestion + Escalation Risk Monitor
    4. Persist all turn outputs and AgentRun audit records atomically
    5. Return aggregated TurnPipelineResult
    """

    def __init__(
        self,
        intent_sentiment_agent: Optional[IntentSentimentAnalysisAgent] = None,
        knowledge_agent: Optional[KnowledgeRecommendationAgent] = None,
        coaching_agent: Optional[CoachingAgent] = None,
        escalation_agent: Optional[EscalationRiskMonitorAgent] = None,
    ):
        self.intent_sentiment_agent = intent_sentiment_agent or IntentSentimentAnalysisAgent()
        self.knowledge_agent = knowledge_agent or KnowledgeRecommendationAgent()
        self.coaching_agent = coaching_agent or CoachingAgent()
        self.escalation_agent = escalation_agent or EscalationRiskMonitorAgent()

    @staticmethod
    async def _timed_execute(agent_name: str, coro: Awaitable[T]) -> Tuple[str, T, int]:
        started = time.perf_counter()
        result = await coro
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        return agent_name, result, elapsed_ms

    @staticmethod
    def _next_customer_turn(messages: List[MessageModel]) -> int:
        return max((m.turn_number for m in messages if m.sender == "customer"), default=0) + 1

    @staticmethod
    def _next_agent_turn(messages: List[MessageModel]) -> int:
        customer_turns = [m.turn_number for m in messages if m.sender == "customer"]
        agent_turns = {m.turn_number for m in messages if m.sender == "agent"}
        target = max(customer_turns) if customer_turns else 1
        while target in agent_turns:
            target += 1
        return target

    @staticmethod
    def _build_history(messages: List[MessageModel]) -> List[ConversationTurn]:
        ordered = sorted(messages, key=lambda m: (m.turn_number, m.id or 0))
        return [
            ConversationTurn(sender=m.sender, text=m.text, turn_number=m.turn_number)
            for m in ordered
        ]

    @staticmethod
    def _extract_prior_metrics(
        messages: List[MessageModel],
    ) -> Tuple[Optional[float], List[float]]:
        ordered = sorted(messages, key=lambda m: (m.turn_number, m.id or 0))
        prev_frustration: Optional[float] = None
        prev_risk_scores: List[float] = []
        for msg in ordered:
            if msg.sender == "customer":
                if msg.turn_analysis is not None:
                    prev_frustration = msg.turn_analysis.frustration_level
                if msg.escalation_score is not None:
                    prev_risk_scores.append(msg.escalation_score.score)
        return prev_frustration, prev_risk_scores

    async def process_message(
        self,
        db: Session,
        session: SessionModel,
        request: MessageCreateRequest,
    ) -> TurnPipelineResult:
        """Executes the turn workflow for an incoming customer or agent message."""
        turn_started = time.perf_counter()

        existing_messages = (
            db.query(MessageModel)
            .filter(MessageModel.session_id == session.id)
            .order_by(MessageModel.turn_number.asc(), MessageModel.id.asc())
            .all()
        )

        # Agent messages are recorded directly without running customer-turn coaching agents
        if request.sender == "agent":
            agent_turn = self._next_agent_turn(existing_messages)
            agent_msg = MessageModel(
                session_id=session.id,
                sender="agent",
                text=request.text,
                turn_number=agent_turn,
            )
            db.add(agent_msg)
            if session.status == "created":
                session.status = "active"
            db.commit()
            db.refresh(agent_msg)

            total_ms = int((time.perf_counter() - turn_started) * 1000)
            return TurnPipelineResult(
                session_id=session.id,
                session_status=session.status,
                message=MessageSummary.model_validate(agent_msg),
                agent_executions=[],
                total_execution_time_ms=total_ms,
            )

        # Step 1 & 2: Prepare context & persist customer message inside transaction
        history = self._build_history(existing_messages)
        prev_frustration, prev_risk_scores = self._extract_prior_metrics(existing_messages)
        next_turn = self._next_customer_turn(existing_messages)

        customer_msg = MessageModel(
            session_id=session.id,
            sender="customer",
            text=request.text,
            turn_number=next_turn,
        )
        db.add(customer_msg)
        db.flush()

        analysis_input = IntentSentimentInput(
            customer_message=request.text,
            conversation_history=history,
            product_context=session.product_context,
            previous_frustration_level=prev_frustration,
        )
        rec_input = KnowledgeRecommendationInput(
            customer_message=request.text,
            intent=None,
            product_domain=request.product_domain,
            top_k=request.top_k,
            score_threshold=request.score_threshold,
        )

        try:
            # Step 3: Stage A concurrent execution (Intent & Sentiment + Knowledge Retrieval)
            (
                (name_a1, analysis_out, lat_a1),
                (name_a2, knowledge_out, lat_a2),
            ) = await asyncio.gather(
                self._timed_execute(
                    "intent_sentiment_analysis",
                    self.intent_sentiment_agent.analyze_turn(analysis_input),
                ),
                self._timed_execute(
                    "knowledge_recommendation",
                    self.knowledge_agent.recommend(rec_input),
                ),
            )

            # Step 4: Stage B concurrent execution (Coaching + Escalation Risk)
            coaching_input = CoachingInput(
                customer_message=request.text,
                conversation_history=history,
                product_context=session.product_context,
                intent_sentiment=analysis_out,
                knowledge_recommendations=knowledge_out,
                draft_agent_reply=request.draft_agent_reply,
            )
            escalation_input = EscalationInput(
                customer_message=request.text,
                conversation_history=history,
                product_context=session.product_context,
                intent_sentiment=analysis_out,
                previous_risk_scores=prev_risk_scores,
            )

            (
                (name_b1, coaching_out, lat_b1),
                (name_b2, escalation_out, lat_b2),
            ) = await asyncio.gather(
                self._timed_execute(
                    "coaching_suggestion",
                    self.coaching_agent.generate_coaching(coaching_input),
                ),
                self._timed_execute(
                    "escalation_risk_monitor",
                    self.escalation_agent.assess_risk(escalation_input),
                ),
            )

            # Step 5: Persist all agent outputs and audit records atomically
            self.intent_sentiment_agent.persist_analysis(
                db=db, message_id=customer_msg.id, output=analysis_out, commit=False
            )
            if knowledge_out.recommendations:
                self.knowledge_agent.persist_recommendations(
                    db=db, message_id=customer_msg.id, output=knowledge_out, commit=False
                )
            self.coaching_agent.persist_feedback(
                db=db, message_id=customer_msg.id, output=coaching_out, commit=False
            )
            self.escalation_agent.persist_escalation(
                db=db, message_id=customer_msg.id, output=escalation_out, commit=False
            )

            executions = [
                (name_a1, analysis_input.model_dump(), analysis_out.model_dump(), lat_a1),
                (name_a2, rec_input.model_dump(), knowledge_out.model_dump(), lat_a2),
                (name_b1, coaching_input.model_dump(), coaching_out.model_dump(), lat_b1),
                (name_b2, escalation_input.model_dump(), escalation_out.model_dump(), lat_b2),
            ]
            for agent_name, in_payload, out_payload, lat_ms in executions:
                db.add(
                    AgentRun(
                        session_id=session.id,
                        message_id=customer_msg.id,
                        agent_name=agent_name,
                        status="success",
                        attempts=1,
                        latency_ms=lat_ms,
                        input_json=json.dumps(in_payload),
                        output_json=json.dumps(out_payload),
                    )
                )

            if session.status == "created":
                session.status = "active"

            db.commit()
            db.refresh(customer_msg)

        except Exception as exc:
            db.rollback()
            logger.error(
                "Turn orchestration failed for session '%s': %s",
                session.id,
                str(exc),
                exc_info=True,
            )
            raise

        total_ms = int((time.perf_counter() - turn_started) * 1000)
        agent_exec_infos = [
            AgentExecutionInfo(agent_name=name, status="success", latency_ms=lat)
            for name, _, _, lat in executions
        ]

        logger.info(
            "Turn %d orchestrated for session '%s' in %dms (intent=%s, risk=%.1f/%s)",
            customer_msg.turn_number,
            session.id,
            total_ms,
            analysis_out.intent,
            escalation_out.risk_score,
            escalation_out.risk_level,
        )

        # Step 6: Return structured response
        return TurnPipelineResult(
            session_id=session.id,
            session_status=session.status,
            message=MessageSummary.model_validate(customer_msg),
            intent_sentiment=analysis_out,
            knowledge_recommendations=knowledge_out,
            coaching=coaching_out,
            escalation=escalation_out,
            agent_executions=agent_exec_infos,
            total_execution_time_ms=total_ms,
        )
