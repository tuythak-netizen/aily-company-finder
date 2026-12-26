import re
import sys
from pathlib import Path

REQUIRED_SIGNATURE = [
    "Orvexa Intelligence",
    "8929941676",
    "lalitautomations@gmail.com",
]

def lint_email(subject: str, body: str, is_followup: bool = False) -> list[str]:
    issues = []

    if is_followup and not subject.strip().lower().startswith("re:"):
        issues.append("followup_must_be_same_thread_re_subject")

    if re.search(r"\[[^\]]+\]", subject + "\n" + body):
        issues.append("unreplaced_placeholder_bracket")

    if re.search(r"to be confirmed|internal note", body, re.IGNORECASE):
        issues.append("internal_ai_note_leaked")

    if re.search(r"orvexa automation", body, re.IGNORECASE):
        issues.append("wrong_brand_name_automation")

    if "orvexa intelligence" in body.lower() and "Orvexa Intelligence" not in body:
        issues.append("wrong_brand_capitalization")

    if re.search(r"\bwhat is\b.*\bteam\b", body, re.IGNORECASE):
        issues.append("broken_scraped_company_name_in_greeting")

    for token in REQUIRED_SIGNATURE:
        if token not in body:
            issues.append(f"missing_signature_token:{token}")

    return issues

def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: python scripts/lint_email_draft.py <draft.txt> [--followup]")
        return 2
    path = Path(sys.argv[1])
    if not path.exists():
        print(f"File not found: {path}")
        return 2
    is_followup = "--followup" in sys.argv[2:]
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    subject = lines[0].replace("Subject:", "", 1).strip() if lines and lines[0].lower().startswith("subject:") else ""
    body = "\n".join(lines[1:]) if subject else text

    issues = lint_email(subject, body, is_followup=is_followup)
    if issues:
        print("FAILED:", ", ".join(issues))
        return 1
    print("EMAIL DRAFT OK")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())