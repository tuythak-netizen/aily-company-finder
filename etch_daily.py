from datetime import datetime
import email
from email.header import decode_header
import imaplib
import json
import os
from duckduckgo_search import DDGS
import requests

EXPLABS_API_KEY = os.getenv("EXPLABS_API_KEY", "")
GMAIL_ADDRESS = os.getenv("GMAIL_ADDRESS", "")
GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD", "")

API_URL = "https://api.experientiallabs.ai/v1/chat/completions"
MODEL = os.getenv("EXPLABS_MODEL", "gpt-6-luna")

SEEN_FILE = "data/seen_companies.json"
OUT_FILE = "public/companies.json"
TARGET_COUNT = 15

QUERIES = [
    "custom CNC machining manufacturer India drawing tolerance",
    "precision sheet metal fabrication build to print India",
    "forging casting manufacturer India expansion plant",
    "fasteners springs precision engineering India export",
    "heavy fabrication job work India estimator hiring",
]


def load_json(path, default):
  if os.path.exists(path):
    with open(path, "r", encoding="utf-8") as f:
      return json.load(f)
  return default


def save_json(path, data):
  os.makedirs(os.path.dirname(path), exist_ok=True)
  with open(path, "w", encoding="utf-8") as f:
    json.dump(data, f, indent=2, ensure_ascii=False)


def decode_mime(val):
  if not val:
    return ""
  parts = decode_header(val)
  out = []
  for text, enc in parts:
    if isinstance(text, bytes):
      out.append(text.decode(enc or "utf-8", errors="ignore"))
    else:
      out.append(str(text))
  return " ".join(out)


def check_gmail_banned():
  banned = set()
  if not GMAIL_ADDRESS or not GMAIL_APP_PASSWORD:
    return banned, False

  try:
    mail = imaplib.IMAP4_SSL("imap.gmail.com", 993)
    mail.login(GMAIL_ADDRESS, GMAIL_APP_PASSWORD)
    for folder in ['"[Gmail]/Sent Mail"', "INBOX"]:
      status, _ = mail.select(folder, readonly=True)
      if status != "OK":
        continue
      _, data = mail.search(None, "ALL")
      ids = (data[0] or b"").split()[-150:]
      for msg_id in ids:
        _, msg_data = mail.fetch(msg_id, "(BODY.PEEK[HEADER.FIELDS (FROM TO SUBJECT)])")
        for item in msg_data:
          if isinstance(item, tuple):
            msg = email.message_from_bytes(item[1])
            combined = " ".join([
                decode_mime(msg.get("From", "")),
                decode_mime(msg.get("To", "")),
                decode_mime(msg.get("Subject", "")),
            ]).lower()
            for token in combined.replace(",", " ").replace(">", " ").replace("<", " ").split():
              if "@" in token:
                domain = token.split("@")[-1].strip()
                if domain and domain not in {"gmail.com", "yahoo.com", "outlook.com"}:
                  banned.add(domain)
              elif len(token) > 3:
                banned.add(token.strip())
    mail.logout()
    return banned, True
  except Exception as e:
    print(f"Gmail check skipped due to error: {e}")
    return banned, False


def collect_candidates(banned_set):
  candidates = []
  day_idx = datetime.now().timetuple().tm_yday % len(QUERIES)
  ordered = QUERIES[day_idx:] + QUERIES[:day_idx]

  blocked_domains = [
      "indiamart.com",
      "justdial.com",
      "tradeindia.com",
      "exportersindia.com",
      "linkedin.com",
      "facebook.com",
      "youtube.com",
      "wikipedia.org",
  ]

  with DDGS() as ddgs:
    for q in ordered:
      for r in ddgs.text(q, max_results=15):
        href = (r.get("href") or "").strip()
        title = (r.get("title") or "").strip()
        body = (r.get("body") or "").strip()
        low = href.lower()
        if not href or any(b in low for b in blocked_domains):
          continue
        if any(term in low or term in title.lower() for term in banned_set if len(term) > 4):
          continue
        candidates.append({"title": title, "url": href, "snippet": body, "query": q})
      if len(candidates) >= 40:
        break

  return candidates[:40]


def qualify_with_ai(candidates, banned_list, gmail_ok):
  prompt = f"""
You are a B2B prospect researcher for Orvexa Automation.
Orvexa sells RFQ-to-Quotation Automation: reads drawing-based RFQs, flags missing material/tolerance/finish/revision/quantity details, and prepares quotation drafts for human review. Orvexa does NOT sell PLC/HMI/panels/machinery.

Target: Independent Indian manufacturers (~15-150 employees): CNC machining, precision engineering, forging/casting, sheet metal/fabrication, fasteners, springs, build-to-print with custom/drawing-based work.
Reject marketplaces, traders, sourcing agents, non-Indian companies, large listed groups, and anything matching BANNED items: {banned_list[-120:]}.

From the candidates below, select up to {TARGET_COUNT} strong fits. Use only real URLs present in the candidates or "not available". Do not invent facts, emails, or phone numbers. Keep each text value concise (under 12 words).
Fit score (/100) = ICP fit 30 + workflow pain 25 + buying trigger 20 + website enquiry gap 15 + urgency 10.

Return ONLY valid JSON with this exact schema:
{{
  "companies": [
    {{
      "company": "",
      "city_state": "",
      "what_they_make": "",
      "website_link": "",
      "proof_link": "",
      "buying_trigger": "",
      "trigger_link": "",
      "fit_score": 0,
      "fit_reason": "",
      "history_check": "NEW"
    }}
  ],
  "top_3_summary": "Top 3 to contact first and why (concise)",
  "source_check": "Checked: history log, {'Gmail (read-only)' if gmail_ok else 'Gmail unavailable'}; Not checked: HubSpot"
}}

Candidates:
{json.dumps(candidates, ensure_ascii=False)}
"""

  headers = {
      "Authorization": f"Bearer {EXPLABS_API_KEY}",
      "Content-Type": "application/json",
  }
  payload = {
      "model": MODEL,
      "messages": [{"role": "user", "content": prompt}],
      "temperature": 0.2,
  }
  resp = requests.post(API_URL, headers=headers, json=payload, timeout=60)
  resp.raise_for_status()
  content = resp.json()["choices"][0]["message"]["content"].strip()
  if content.startswith("```"):
    parts = content.split("```")
    content = parts[1] if len(parts) > 1 else content
    if content.startswith("json"):
      content = content[4:]
  return json.loads(content.strip())


def main():
  seen = set(load_json(SEEN_FILE, []))
  gmail_banned, gmail_ok = check_gmail_banned()
  full_banned = seen | gmail_banned

  candidates = collect_candidates(full_banned)
  result = qualify_with_ai(candidates, sorted(list(full_banned)), gmail_ok)

  final_companies = []
  for item in result.get("companies", [])[:TARGET_COUNT]:
    comp_name = (item.get("company") or "").strip()
    site = (item.get("website_link") or "").strip()
    key = (site or comp_name).lower()
    if not key or key in full_banned:
      continue
    seen.add(key)
    full_banned.add(key)
    final_companies.append(item)

  today_str = datetime.now().strftime("%Y-%m-%d %H:%M IST")
  save_json(SEEN_FILE, sorted(list(seen)))
  save_json(
      OUT_FILE,
      {
          "updated_at": today_str,
          "top_3_summary": result.get("top_3_summary", ""),
          "source_check": result.get(
              "source_check",
              f"Checked: history log, {'Gmail (read-only)' if gmail_ok else 'Gmail unavailable'}; Not checked: HubSpot",
          ),
          "companies": final_companies,
      },
  )
  print(f"Updated {OUT_FILE} with {len(final_companies)} companies.")


if __name__ == "__main__":
  main()
