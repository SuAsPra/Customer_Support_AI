import asyncio
import time
from dataclasses import dataclass
from typing import List, Optional, Protocol

from sqlalchemy.orm import Session as DBSession

from app.models.kb import KBChunk, Recommendation
from app.models.session import Message, Session, TurnAnalysis
from app.schemas.agents import (
    KnowledgeRecommendationOutput,
    SimulatorOutput,
    TurnAnalysisOutput,
)
from app.services.agents.customer_simulator import CustomerSimulatorAgent
from app.services.agents.knowledge import KnowledgeRecommendationAgent
from app.services.agents.sentiment import IntentSentimentAgent


class TurnPipelineError(RuntimeError):
    """Raised when a customer turn cannot be safely persisted."""


class SimulatorPort(Protocol):
    async def generate_next_message(
        self, session: Session, history: List[Message], turn_number: int
    ) -> SimulatorOutput: ...


class SentimentPort(Protocol):
    async def analyze(
        self,
        *,
        current_message: str,
        history: List[dict],
        previous_frustration_levels: List[int],
        product_context: str,
    ) -> TurnAnalysisOutput: ...


class KnowledgePort(Protocol):
    async def recommend(
        self,
        *,
        db: DBSession,
        current_message: str,
        history: List[dict],
        product_context: str,
        scenario: str,
    ) -> KnowledgeRecommendationOutput: ...


@dataclass
class ProcessedTurn:
    message: Message
    intended_emotion: Optional[str]
    conversation_state: Optional[str]
    analysis: TurnAnalysisOutput
    knowledge: KnowledgeRecommendationOutput
    elapsed_ms: float


class TurnPipeline:
    def __init__(
        self,
        simulator: Optional[SimulatorPort] = None,
        sentiment_agent: Optional[SentimentPort] = None,
        knowledge_agent: Optional[KnowledgePort] = None,
    ):
        self.simulator = simulator or CustomerSimulatorAgent()
        self.sentiment_agent = sentiment_agent or IntentSentimentAgent()
        self.knowledge_agent = knowledge_agent or KnowledgeRecommendationAgent()

    async def process_customer_turn(
        self,
        *,
        db: DBSession,
        session: Session,
        customer_message: Optional[str] = None,
    ) -> ProcessedTurn:
        if session.status in {"completed", "abandoned"}:
            raise TurnPipelineError(f"Session '{session.id}' is already {session.status}.")
        if customer_message is not None and not customer_message.strip():
            raise TurnPipelineError("Customer message cannot be empty or whitespace only.")
        if customer_message is None and session.mode != "simulator":
            raise TurnPipelineError("A customer_message is required unless the session is in simulator mode.")

        history = (
            db.query(Message)
            .filter(Message.session_id == session.id)
            .order_by(Message.turn_number.asc(), Message.created_at.asc(), Message.id.asc())
            .all()
        )
        turn_number = max((item.turn_number for item in history), default=0) + 1
        simulator_output: Optional[SimulatorOutput] = None
        if customer_message is None:
            simulator_output = await self.simulator.generate_next_message(
                session=session,
                history=history,
                turn_number=turn_number,
            )
            customer_message = simulator_output.customer_message.strip()
            if not customer_message:
                raise TurnPipelineError("Customer simulator returned an empty message.")
        else:
            customer_message = customer_message.strip()

        history_payload = [{"sender": item.sender, "text": item.text} for item in history]
        previous_frustration = [
            item.frustration_level
            for item in (
                db.query(TurnAnalysis)
                .filter(TurnAnalysis.session_id == session.id)
                .order_by(TurnAnalysis.created_at.asc())
                .all()
            )
        ]
        started_at = time.perf_counter()
        analysis, knowledge = await asyncio.gather(
            self.sentiment_agent.analyze(
                current_message=customer_message,
                history=history_payload,
                previous_frustration_levels=previous_frustration,
                product_context=session.product_context,
            ),
            self.knowledge_agent.recommend(
                db=db,
                current_message=customer_message,
                history=history_payload,
                product_context=session.product_context,
                scenario=session.scenario,
            ),
        )

        chunk_ids = {item.chunk_id for item in knowledge.recommendations}
        if chunk_ids:
            stored_chunk_ids = {
                row[0]
                for row in db.query(KBChunk.id).filter(KBChunk.id.in_(chunk_ids)).all()
            }
            missing_chunk_ids = chunk_ids - stored_chunk_ids
            if missing_chunk_ids:
                raise TurnPipelineError(
                    "Retrieved knowledge references chunks missing from the relational database: "
                    + ", ".join(str(item) for item in sorted(missing_chunk_ids))
                )

        message = Message(
            session_id=session.id,
            sender="customer",
            text=customer_message,
            turn_number=turn_number,
            intended_emotion=(
                simulator_output.current_emotion if simulator_output is not None else None
            ),
        )
        db.add(message)
        try:
            db.flush()
            db.add(
                TurnAnalysis(
                    session_id=session.id,
                    message_id=message.id,
                    intent=analysis.intent,
                    emotion=analysis.emotion,
                    frustration_level=analysis.frustration_level,
                    satisfaction_trend=analysis.satisfaction_trend,
                    confidence=analysis.confidence,
                    reasoning=analysis.reasoning,
                    retrieval_query=knowledge.query_used,
                )
            )
            db.add_all(
                [
                    Recommendation(
                        message_id=message.id,
                        chunk_id=item.chunk_id,
                        relevance_score=item.relevance_score,
                        rank=rank,
                    )
                    for rank, item in enumerate(knowledge.recommendations, start=1)
                ]
            )
            session.status = "active"
            db.commit()
        except Exception:
            db.rollback()
            raise

        return ProcessedTurn(
            message=message,
            intended_emotion=(
                simulator_output.current_emotion if simulator_output is not None else None
            ),
            conversation_state=(
                simulator_output.conversation_state if simulator_output is not None else None
            ),
            analysis=analysis,
            knowledge=knowledge,
            elapsed_ms=(time.perf_counter() - started_at) * 1000,
        )
