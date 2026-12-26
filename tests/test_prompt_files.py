import hashlib
from pathlib import Path

from app.services.llm import prompt_manager
from app.services.llm.prompt_manager import PromptManager


PROMPT_HASHES = {
    "CUSTOMER_SIMULATOR_SYSTEM_PROMPT": "baa1376795d4dae1fad1bd2158761180e0995aa171d0cde1218d52daca307974",
    "CUSTOMER_SIMULATOR_USER_PROMPT": "d59cd18373e9f2a9b8fdd6b5e1686eecf7e34f1007d675c85a4b68a89d130e9f",
    "INTENT_CLASSIFICATION_SYSTEM_PROMPT": "6429b4e13ca38c7e13ab98a040ec54aa0ccd5fec46c6c3e76e877e1dafc66264",
    "INTENT_CLASSIFICATION_USER_PROMPT": "280a98e5682d99f7d6bd13b8baca1b42bb89268776d9d4f27925238af9a7c46d",
    "SENTIMENT_ANALYSIS_SYSTEM_PROMPT": "c36b65a39c57922e2b093c568e591382705fb0c0e17002a6ab4f72e723382cc4",
    "SENTIMENT_ANALYSIS_USER_PROMPT": "e62880c230c90000fc6d70dc7606b2ee4f599d3e952f71f90f7590f4da6789da",
    "COACHING_SUGGESTION_SYSTEM_PROMPT": "82cf3496cb12c8a03db5862624029f599d39e29ab7ee32fc2968c9340d9b0618",
    "COACHING_SUGGESTION_USER_PROMPT": "8e9fddf5a2ba3dca621c1a3e16c152fb4c898937e1a97f8c4f8ff453a7f3b149",
    "ESCALATION_RISK_SYSTEM_PROMPT": "b60847a0411a1ca26f968d7d43db05d9b6ea7fec0cd335a625a5ac58b147cd45",
    "ESCALATION_RISK_USER_PROMPT": "3498e16c9c072768a868244aeaaf2f12f4e12a3d4b5f99fee6987b7ceb24dfd1",
}


def test_external_prompt_files_preserve_original_template_contents():
    for constant_name, expected_hash in PROMPT_HASHES.items():
        prompt_text = getattr(prompt_manager, constant_name)
        assert hashlib.sha256(prompt_text.encode("utf-8")).hexdigest() == expected_hash


def test_prompt_manager_loads_all_system_and_user_files():
    prompt_dir = Path(prompt_manager.__file__).with_name("prompts")
    manager = PromptManager()
    expected = {
        "customer_simulator": ("customer_simulator.system.txt", "customer_simulator.user.txt"),
        "intent_classification": ("intent_classification.system.txt", "intent_classification.user.txt"),
        "sentiment_analysis": ("sentiment_analysis.system.txt", "sentiment_analysis.user.txt"),
        "coaching_suggestion": ("coaching_suggestion.system.txt", "coaching_suggestion.user.txt"),
        "escalation_risk": ("escalation_risk.system.txt", "escalation_risk.user.txt"),
    }
    assert len(list(prompt_dir.glob("*.txt"))) == 10
    for name, (system_file, user_file) in expected.items():
        template = manager.get_template(name)
        assert template.system_template == (prompt_dir / system_file).read_text(encoding="utf-8")
        assert template.user_template == (prompt_dir / user_file).read_text(encoding="utf-8")


def test_external_prompt_placeholders_render_with_original_context_behavior():
    messages = PromptManager().render(
        "customer_simulator",
        persona_guidance="Be brief and impatient.",
        turn_number=3,
        product_context="ShopNest",
        scenario="Delayed refund",
        persona="impatient",
        emotional_progression="frustrated to reassured",
        conversation_history="[Turn 2] Agent: I will check the status.",
    )
    assert len(messages) == 2
    assert "turn 3" in messages[0].content
    assert "ShopNest" in messages[1].content
    assert "[Turn 2] Agent: I will check the status." in messages[1].content
