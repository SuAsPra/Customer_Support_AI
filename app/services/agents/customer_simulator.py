import logging
from typing import Dict, List, Optional
from app.models.session import Message as MessageModel, Session as SessionModel
from app.schemas.simulator import ConversationTurn, SimulatorInput, SimulatorOutput
from app.services.llm.groq_provider import get_llm_provider
from app.services.llm.prompt_manager import PromptManager, get_prompt_manager
from app.services.llm.provider import BaseLLMProvider

logger = logging.getLogger("support_coach.agents.customer_simulator")

PERSONA_GUIDELINES: Dict[str, str] = {
    "patient": (
        "You are Patient: polite, calm, cooperative, and willing to share details or follow "
        "troubleshooting steps carefully without rushing."
    ),
    "impatient": (
        "You are Impatient: direct, brief, and time-sensitive. You want quick resolution and clear "
        "timelines, and become noticeably irritated by delays or repetitive questions."
    ),
    "confused": (
        "You are Confused: uncertain about technical terms, order details, or next steps. You ask "
        "clarifying questions and need simple, step-by-step explanations."
    ),
    "angry": (
        "You are Angry: strongly dissatisfied, sharp in tone, and vocal about the inconvenience. "
        "You may demand a refund or supervisor unless the agent shows clear empathy and ownership."
    ),
}


class CustomerSimulatorAgent:
    """
    Generates realistic turn-by-turn customer messages for Simulator-mode sessions
    using structured LLM outputs validated by Pydantic.
    """

    def __init__(
        self,
        llm_provider: Optional[BaseLLMProvider] = None,
        prompt_manager: Optional[PromptManager] = None,
        temperature: float = 0.7,
    ):
        self._llm_provider = llm_provider
        self.prompt_manager = prompt_manager or get_prompt_manager()
        self.temperature = temperature

    def _resolve_provider(self) -> BaseLLMProvider:
        if self._llm_provider is not None:
            return self._llm_provider
        return get_llm_provider()

    @staticmethod
    def get_persona_guidance(persona: str) -> str:
        """Returns behavioral guidance for supported or custom personas."""
        key = (persona or "impatient").strip().lower()
        if key in PERSONA_GUIDELINES:
            return PERSONA_GUIDELINES[key]
        return f"Adopt the '{persona.strip()}' customer persona consistently in tone and phrasing."

    @staticmethod
    def format_conversation_history(history: List[ConversationTurn]) -> str:
        """Formats prior conversation turns into readable chronological transcript text."""
        if not history:
            return "No prior messages. Generate the opening customer message for Turn 1."
        lines = [
            f"[Turn {turn.turn_number}] {turn.sender.capitalize()}: {turn.text.strip()}"
            for turn in history
        ]
        return "\n".join(lines)

    async def generate_turn(self, sim_input: SimulatorInput) -> SimulatorOutput:
        """Generates and validates a single simulated customer turn."""
        provider = self._resolve_provider()
        persona = (sim_input.persona or "impatient").strip()
        emotional_progression = (
            sim_input.emotional_progression.strip()
            if sim_input.emotional_progression
            else "natural progression based on agent helpfulness"
        )

        messages = self.prompt_manager.render(
            "customer_simulator",
            persona_guidance=self.get_persona_guidance(persona),
            turn_number=sim_input.turn_number,
            product_context=sim_input.product_context.strip(),
            scenario=sim_input.scenario.strip(),
            persona=persona,
            emotional_progression=emotional_progression,
            conversation_history=self.format_conversation_history(sim_input.conversation_history),
        )

        logger.info(
            "Generating simulated customer turn %d (persona=%s, history_len=%d)",
            sim_input.turn_number,
            persona,
            len(sim_input.conversation_history),
        )

        output = await provider.generate_structured(
            messages=messages,
            response_model=SimulatorOutput,
            temperature=self.temperature,
            max_repair_retries=1,
        )

        if output.turn_number != sim_input.turn_number:
            logger.debug(
                "Aligning simulator turn_number from %d to expected %d",
                output.turn_number,
                sim_input.turn_number,
            )
            output = output.model_copy(update={"turn_number": sim_input.turn_number})

        return output

    async def generate_turn_from_session(
        self,
        session: SessionModel,
        messages: List[MessageModel],
    ) -> SimulatorOutput:
        """Builds SimulatorInput from persisted Session and Message ORM objects and generates the next turn."""
        ordered_messages = sorted(messages, key=lambda m: (m.turn_number, m.id or 0))
        history = [
            ConversationTurn(
                sender=msg.sender,
                text=msg.text,
                turn_number=msg.turn_number,
            )
            for msg in ordered_messages
        ]
        last_customer_turn = max(
            (msg.turn_number for msg in ordered_messages if msg.sender == "customer"),
            default=0,
        )
        next_turn_number = last_customer_turn + 1

        sim_input = SimulatorInput(
            product_context=session.product_context,
            scenario=session.scenario,
            persona=session.persona or "impatient",
            emotional_progression=session.emotional_progression,
            conversation_history=history,
            turn_number=next_turn_number,
        )
        return await self.generate_turn(sim_input)
