import argparse
import re
import sys
from pathlib import Path

FORBIDDEN_COMMON = [
    (r"\[[^\]]+\]", "unreplaced_placeholder_bracket"),
    (r"to be confirmed|internal note", "internal_ai_note_leaked"),
    (r"orvexa automation", "wrong_brand_name_automation"),
]

WHATSAPP_FORBIDDEN = [
    (r"lalitautomations@gmail\.com", "whatsapp_must_not_contain_email_signature"),
    (r"\b8929941676\b", "whatsapp_must_not_contain_phone_signature"),
    (r"founder,\s*orvexa intelligence", "whatsapp_must_not_contain_brand_signature"),
]

def lint_text(text: str, channel: str) -> list[str]:
    issues = []
    stripped = text.strip()

    for pat, code in FORBIDDEN_COMMON:
        if re.search(pat, stripped, re.IGNORECASE):
            issues.append(code)

    if channel == "whatsapp":
        for pat, code in WHATSAPP_FORBIDDEN:
            if re.search(pat, stripped, re.IGNORECASE):
                issues.append(code)
    elif channel == "linkedin-connect":
        if len(stripped) >= 300:
            issues.append(f"linkedin_connect_too_long:{len(stripped)}")
        if re.search(r"₹|\b1,500\b|\b3,000\b|pricing|per drawing|refund", stripped, re.IGNORECASE):
            issues.append("linkedin_connect_must_not_pitch_pricing")
    elif channel == "linkedin-dm":
        if re.search(r"lalitautomations@gmail\.com", stripped, re.IGNORECASE):
            issues.append("linkedin_dm_must_not_contain_signature")

    return issues

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("draft_file")
    parser.add_argument("--channel", required=True, choices=["whatsapp", "linkedin-connect", "linkedin-dm"])
    args = parser.parse_args()

    path = Path(args.draft_file)
    if not path.exists():
        print(f"File not found: {path}")
        return 2

    issues = lint_text(path.read_text(encoding="utf-8"), args.channel)
    if issues:
        print("FAILED:", ", ".join(issues))
        return 1
    print("SOCIAL DRAFT OK")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())