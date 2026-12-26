import argparse
import json
import sys
from pathlib import Path

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--emergency-stop", choices=["on", "off"])
    args = parser.parse_args()

    repo = Path(__file__).resolve().parent.parent
    stop_file = repo / "data" / "EMERGENCY_STOP"

    if args.emergency_stop == "on":
        stop_file.parent.mkdir(parents=True, exist_ok=True)
        stop_file.write_text("STOPPED_BY_OWNER\n", encoding="utf-8")
        print("EMERGENCY STOP: ON (all agent actions frozen)")
        return 0
    if args.emergency_stop == "off":
        if stop_file.exists():
            stop_file.unlink()
        print("EMERGENCY STOP: OFF (draft-only mode active)")
        return 0

    contracts_path = repo / "config" / "agent_contracts.json"
    playbook_path = repo / "config" / "outreach_playbook.json"
    contracts = json.loads(contracts_path.read_text(encoding="utf-8"))
    playbook = json.loads(playbook_path.read_text(encoding="utf-8"))

    violations = []
    locks = contracts.get("global_locks", {})
    for flag in ("can_send_external", "can_publish_external", "can_spend_money"):
        if locks.get(flag) is not False:
            violations.append(f"global_locks.{flag} is not false")
    if locks.get("require_human_approval") is not True:
        violations.append("global_locks.require_human_approval is not true")

    for name, cfg in contracts.get("agents", {}).items():
        for flag in ("can_send_external", "can_publish_external", "can_spend_money"):
            if flag in cfg and cfg.get(flag) is not False:
                violations.append(f"agent.{name}.{flag} is not false")

    if not playbook.get("guardrails", {}).get("human_approval_required"):
        violations.append("playbook human_approval_required is false")

    status = {
        "emergency_stop": stop_file.exists(),
        "agents_count": len(contracts.get("agents", {})),
        "violations": violations,
        "mode": "FROZEN" if stop_file.exists() else ("BLOCKED" if violations else "DRAFT_ONLY_SAFE"),
    }
    print(json.dumps(status, indent=2))
    return 1 if violations else 0

if __name__ == "__main__":
    raise SystemExit(main())