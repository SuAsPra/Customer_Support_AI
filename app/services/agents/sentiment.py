from typing import List, Optional

from app.schemas.agents import TurnAnalysisOutput
from app.services.agents.llm import LLMClient, load_prompt


class IntentSentimentAgent:
    def __init__(self, llm_client: Optional[LLMClient] = None):
        self.llm_client = llm_client or LLMClient()

    async def analyze(
        self,
        *,
        current_message: str,
        history: List[dict],
        previous_frustration_levels: List[int],
        product_context: str,
    ) -> TurnAnalysisOutput:
        return await self.llm_client.complete_json(
            agent_name="intent_sentiment",
            system_prompt=load_prompt("intent_sentiment.md"),
            user_payload={
                "product_context": product_context,
                "current_customer_message": current_message,
                "recent_history": history[-5:],
                "previous_frustration_levels": previous_frustration_levels[-5:],
            },
            response_model=TurnAnalysisOutput,
            temperature=0.1,
        )
