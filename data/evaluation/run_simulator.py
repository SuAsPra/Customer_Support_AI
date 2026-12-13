"""Generate one simulator-only conversation from the Milestone 2 run matrix."""

import argparse
import asyncio
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from app.models.session import Message, Session as SupportSession
from app.services.agents.customer_simulator import CustomerSimulatorAgent


def load_plan() -> dict[str, Any]:
    path = PROJECT_ROOT / "data" / "evaluation" / "simulator_run_plan.json"
    return json.loads(path.read_text(encoding="utf-8"))


def build_runs(plan: dict[str, Any]) -> list[dict[str, Any]]:
    runs = []
    for scenario in plan["scenarios"]:
        for persona in scenario["personas"]:
            for condition in plan["conditions"]:
                runs.append(
                    {
                        "run_id": f"{scenario['id']}__{persona['id']}__{condition}",
                        "scenario": scenario,
                        "persona": persona,
                        "condition": condition,
                    }
                )
    return runs


async def run_conversation(run: dict[str, Any], max_turns: int) -> dict[str, Any]:
    scenario = run["scenario"]
    persona = run["persona"]
    condition = run["condition"]
    session = SupportSession(
        id="eval-" + run["run_id"],
        mode="simulator",
        product_context=load_plan()["product_context"],
        scenario=scenario["situation"],
        persona=persona["description"],
        emotional_progression=(
            "Begin with a plausible level of concern for this scenario and persona. "
            "React to each support reply: helpful, empathetic replies should usually "
            "reduce frustration; dismissive replies should usually increase it. "
            "Keep the customer's facts and goal consistent; do not force a resolution."
        ),
    )
    replies = scenario["reply_scripts"][condition]
    history: list[Message] = []
    transcript = []
    agent = CustomerSimulatorAgent()
    started_at = time.perf_counter()
    terminal_state = None

    for turn_number in range(1, max_turns + 1):
        output = await agent.generate_next_message(session, history, turn_number)
        customer_message = Message(
            session_id=session.id,
            sender="customer",
            text=output.customer_message,
            turn_number=turn_number,
            intended_emotion=output.current_emotion,
        )
        history.append(customer_message)
        transcript.append(
            {
                "turn": turn_number,
                "sender": "customer",
                "text": output.customer_message,
                "intended_emotion": output.current_emotion,
                "conversation_state": output.conversation_state,
            }
        )
        terminal_state = output.conversation_state
        if terminal_state != "continuing":
            break
        if turn_number < max_turns:
            agent_reply = replies[turn_number - 1]
            history.append(
                Message(
                    session_id=session.id,
                    sender="agent",
                    text=agent_reply,
                    turn_number=turn_number,
                )
            )
            transcript.append(
                {
                    "turn": turn_number,
                    "sender": "agent",
                    "text": agent_reply,
                }
            )

    return {
        "run_id": run["run_id"],
        "scenario_id": scenario["id"],
        "scenario_title": scenario["title"],
        "persona_id": persona["id"],
        "condition": condition,
        "max_turns": max_turns,
        "customer_turns": sum(item["sender"] == "customer" for item in transcript),
        "completed_minimum_8_turns": (
            max_turns >= 8
            and sum(item["sender"] == "customer" for item in transcript) >= 8
        ),
        "terminal_state": terminal_state,
        "duration_seconds": round(time.perf_counter() - started_at, 2),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "transcript": transcript,
    }


async def main_async(args: argparse.Namespace) -> None:
    runs = build_runs(load_plan())
    if args.list_runs:
        for run in runs:
            print(run["run_id"])
        return
    run = next((item for item in runs if item["run_id"] == args.run_id), None)
    if run is None:
        raise ValueError(
            f"Unknown --run-id {args.run_id!r}. Use --list-runs to see valid IDs."
        )
    result = await run_conversation(run, args.max_turns)
    output_dir = Path(args.output_dir) if args.output_dir else (
        PROJECT_ROOT / "data" / "evaluation" / "simulator_runs"
    )
    if not output_dir.is_absolute():
        output_dir = PROJECT_ROOT / output_dir
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"{run['run_id']}.json"
    output_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key != "transcript"}, indent=2))
    print(f"Transcript: {output_path}")
    if not result["completed_minimum_8_turns"]:
        print("INCOMPLETE: the simulator ended before 8 customer turns; do not score as a completed run.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id")
    parser.add_argument("--list-runs", action="store_true")
    parser.add_argument("--max-turns", type=int, default=8)
    parser.add_argument("--output-dir")
    args = parser.parse_args()
    if not args.list_runs and not args.run_id:
        parser.error("Provide --run-id or use --list-runs")
    if args.max_turns < 1:
        parser.error("--max-turns must be positive")
    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
