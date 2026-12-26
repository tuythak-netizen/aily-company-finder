import json
import re
import sys
from pathlib import Path

BAD_NAME_PATTERNS = [
    r"\bwhat is\b",
    r"\bprocess,\s*benefits\b",
    r"\btop \d+\b",
    r"\bblog\b",
    r"\[[^\]]+\]",
]

def check_lead(lead: dict, seen_names: set) -> list[str]:
    issues = []
    name = str(lead.get("company") or lead.get("company_name") or lead.get("name") or "").strip()
    norm = re.sub(r"\s+", " ", name.lower())

    if not name or len(name) < 2:
        issues.append("missing_company_name")
    for pat in BAD_NAME_PATTERNS:
        if re.search(pat, name, re.IGNORECASE):
            issues.append(f"suspect_company_name:{pat}")

    if norm in seen_names:
        issues.append("duplicate_company")
    elif norm:
        seen_names.add(norm)

    phone = str(lead.get("contact_whatsapp") or lead.get("phone") or "").strip()
    if not phone or phone.lower() in {"na", "n/a", "none", "null", "-"}:
        issues.append("phone_not_verified")

    draft = json.dumps(lead, ensure_ascii=False)
    if re.search(r"\[[A-Za-z0-9_ /|-]+\]|to be confirmed", draft, re.IGNORECASE):
        issues.append("unreplaced_placeholder_or_internal_note")

    return issues

def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: python scripts/validate_leads.py <path-to-json>")
        return 2
    path = Path(sys.argv[1])
    if not path.exists():
        print(f"File not found: {path}")
        return 2

    data = json.loads(path.read_text(encoding="utf-8"))
    records = data if isinstance(data, list) else data.get("companies") or data.get("leads") or []
    seen = set()
    flagged = 0
    for idx, rec in enumerate(records):
        if not isinstance(rec, dict):
            continue
        issues = check_lead(rec, seen)
        if issues:
            flagged += 1
            print(f"[{idx}] {rec.get('company_name') or rec.get('name') or '<unnamed>'}: {', '.join(issues)}")

    print(f"Checked {len(records)} records | Flagged: {flagged}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())