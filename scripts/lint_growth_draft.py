import argparse
import re
import sys
from pathlib import Path

FORBIDDEN_PATTERNS = [
    (r"\[[^\]]+\]", "unreplaced_placeholder_bracket"),
    (r"to be confirmed|internal note", "internal_ai_note_leaked"),
    (r"orvexa automation", "wrong_brand_name_automation"),
    (r"auto[-_ ]?spend\s*[:=]\s*true", "auto_spend_not_allowed"),
    (r"auto[-_ ]?publish\s*[:=]\s*true", "auto_publish_not_allowed"),
]

def lint_growth(text: str, track: str) -> list[str]:
    issues = []
    for pat, code in FORBIDDEN_PATTERNS:
        if re.search(pat, text, re.IGNORECASE):
            issues.append(code)

    if track == "ads" and re.search(r"guaranteed\s+roi|100%\s+guaranteed\s+leads", text, re.IGNORECASE):
        issues.append("unverified_ad_guarantee")

    if track in {"geo-seo", "claude-seo"} and len(text.strip()) < 20:
        issues.append("empty_or_too_short_brief")

    return issues

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("draft_file")
    parser.add_argument("--track", required=True, choices=["geo-seo", "claude-seo", "ads"])
    args = parser.parse_args()

    path = Path(args.draft_file)
    if not path.exists():
        print(f"File not found: {path}")
        return 2

    issues = lint_growth(path.read_text(encoding="utf-8"), args.track)
    if issues:
        print("FAILED:", ", ".join(issues))
        return 1
    print("GROWTH DRAFT OK")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())