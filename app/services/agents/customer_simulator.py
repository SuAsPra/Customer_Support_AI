from typing import List, Optional

from app.models.session import Message, Session
from app.schemas.agents import SimulatorOutput
from app.services.agents.llm import LLMClient, load_prompt


class CustomerSimulatorAgent:
    def __init__(self, llm_client: Optional[LLMClient] = None):
        self.llm_client = llm_client or LLMClient()

    async def generate_next_message(
        self, session: Session, history: List[Message], turn_number: int
    ) -> SimulatorOutput:
        conversation_history = [
            {"sender": message.sender, "text": message.text}
            for message in history
        ]
        return await self.llm_client.complete_json(
            agent_name="customer_simulator",
            system_prompt=load_prompt("customer_simulator.md"),
            user_payload={
                "product_context": session.product_context,
                "scenario": session.scenario,
                "persona": session.persona,
                "emotional_progression": session.emotional_progression,
                "conversation_history": conversation_history,
                "turn_number": turn_number,
            },
            response_model=SimulatorOutput,
            temperature=0.7,
        )
