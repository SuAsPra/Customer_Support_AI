from dataclasses import dataclass
from typing import Any, Dict, List, Optional
from pathlib import Path
from app.services.llm.provider import LLMMessage


@dataclass(frozen=True)
class PromptTemplate:
    """Reusable structured prompt template with system and user instructions."""

    name: str
    description: str
    system_template: str
    user_template: str


PROMPTS_DIR = Path(__file__).with_name("prompts")


def _load_prompt_file(filename: str) -> str:
    """Loads a version-controlled prompt template without changing its contents."""
    prompt_path = PROMPTS_DIR / filename
    try:
        return prompt_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise RuntimeError(f"Could not load prompt template file '{prompt_path}'.") from exc


CUSTOMER_SIMULATOR_SYSTEM_PROMPT = _load_prompt_file("customer_simulator.system.txt")
CUSTOMER_SIMULATOR_USER_PROMPT = _load_prompt_file("customer_simulator.user.txt")
INTENT_CLASSIFICATION_SYSTEM_PROMPT = _load_prompt_file("intent_classification.system.txt")
INTENT_CLASSIFICATION_USER_PROMPT = _load_prompt_file("intent_classification.user.txt")
SENTIMENT_ANALYSIS_SYSTEM_PROMPT = _load_prompt_file("sentiment_analysis.system.txt")
SENTIMENT_ANALYSIS_USER_PROMPT = _load_prompt_file("sentiment_analysis.user.txt")
COACHING_SUGGESTION_SYSTEM_PROMPT = _load_prompt_file("coaching_suggestion.system.txt")
COACHING_SUGGESTION_USER_PROMPT = _load_prompt_file("coaching_suggestion.user.txt")
ESCALATION_RISK_SYSTEM_PROMPT = _load_prompt_file("escalation_risk.system.txt")
ESCALATION_RISK_USER_PROMPT = _load_prompt_file("escalation_risk.user.txt")

class PromptManager:
    """Registry and renderer for reusable agent prompt templates."""

    def __init__(self):
        self._templates: Dict[str, PromptTemplate] = {}
        self._register_defaults()

    def _register_defaults(self) -> None:
        self.register_template(
            PromptTemplate(
                name="customer_simulator",
                description="Generates realistic turn-by-turn customer messages for simulator mode.",
                system_template=CUSTOMER_SIMULATOR_SYSTEM_PROMPT,
                user_template=CUSTOMER_SIMULATOR_USER_PROMPT,
            )
        )
        self.register_template(
            PromptTemplate(
                name="intent_classification",
                description="Classifies customer message intent into canonical support categories.",
                system_template=INTENT_CLASSIFICATION_SYSTEM_PROMPT,
                user_template=INTENT_CLASSIFICATION_USER_PROMPT,
            )
        )
        self.register_template(
            PromptTemplate(
                name="sentiment_analysis",
                description="Analyzes sentiment, emotional state, frustration level, and satisfaction trend.",
                system_template=SENTIMENT_ANALYSIS_SYSTEM_PROMPT,
                user_template=SENTIMENT_ANALYSIS_USER_PROMPT,
            )
        )
        self.register_template(
            PromptTemplate(
                name="coaching_suggestion",
                description="Generates grounded response suggestions, rubric scores, and coaching tips.",
                system_template=COACHING_SUGGESTION_SYSTEM_PROMPT,
                user_template=COACHING_SUGGESTION_USER_PROMPT,
            )
        )
        self.register_template(
            PromptTemplate(
                name="escalation_risk",
                description="Evaluates customer escalation risk score, signals, reasoning, and actions.",
                system_template=ESCALATION_RISK_SYSTEM_PROMPT,
                user_template=ESCALATION_RISK_USER_PROMPT,
            )
        )

    def register_template(self, template: PromptTemplate) -> None:
        """Registers or replaces a named prompt template."""
        self._templates[template.name] = template

    def get_template(self, name: str) -> PromptTemplate:
        """Retrieves a prompt template by name."""
        if name not in self._templates:
            raise KeyError(f"Prompt template '{name}' is not registered.")
        return self._templates[name]

    def render(self, name: str, **context: Any) -> List[LLMMessage]:
        """Formats a prompt template into system and user LLMMessages."""
        template = self.get_template(name)
        try:
            system_content = template.system_template.format(**context)
            user_content = template.user_template.format(**context)
        except KeyError as exc:
            raise ValueError(f"Missing prompt context variable {exc} for template '{name}'.") from exc

        return [
            LLMMessage(role="system", content=system_content),
            LLMMessage(role="user", content=user_content),
        ]


_prompt_manager_instance: Optional[PromptManager] = None


def get_prompt_manager() -> PromptManager:
    """Returns singleton PromptManager instance."""
    global _prompt_manager_instance
    if _prompt_manager_instance is None:
        _prompt_manager_instance = PromptManager()
    return _prompt_manager_instance
