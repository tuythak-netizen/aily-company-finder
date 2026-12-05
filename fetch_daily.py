from datetime import datetime
import email
from email.header import decode_header
import imaplib
import json
import os
from urllib.parse import urlparse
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
    "precision turned components manufacturer Pune Ahmedabad",
    "custom sheet metal laser cutting fabrication Chennai Bengaluru",
    "industrial fasteners springs manufacturer Rajkot Ludhiana",
]

BLOCKED_DOMAINS = [
    "indiamart",
    "justdial",
    "tradeindia",
    "exportersindia",
    "linkedin",
    "facebook",
    "instagram",
    "youtube",
    "wikipedia",
    "sulekha",
    "yellowpages",
    "glassdoor",
    "ambitionbox",
    "zaubacorp",
    "tofler",
    "amazon",
    "flipkart",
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
  out = []
  for text, enc in decode_header(val):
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
        _, msg_data = mail.fetch(
            msg_id, "(BODY.PEEK[HEADER.FIELDS (FROM TO SUBJECT)])"
        )
        for item in msg_data:
          if isinstance(item, tuple):
            msg = email.message_from_bytes(item[1])
            combined = " ".join([
                decode_mime(msg.get("From", "")),
                decode_mime(msg.get("To", "")),
                decode_mime(msg.get("Subject", "")),
            ]).lower()
            for token in (
                combined.replace(",", " ")
                .replace(">", " ")
                .replace("<", " ")
                .split()
            ):
              if "@" in token:
                domain = token.split("@")[-1].strip()
                if domain and domain not in {
                    "gmail.com",
                    "yahoo.com",
                    "outlook.com",
                }:
                  banned.add(domain)
              elif len(token) > 4:
                banned.add(token.strip())
    mail.logout()
    return banned, True
  except Exception as e:
    print(f"Gmail check skipped: {e}")
    return banned, False


def is_valid_site(url):
  if not url or not url.startswith(("http://", "https://")):
    return False
  domain = urlparse(url).netloc.lower()
  if not domain or "." not in domain:
    return False
  return not any(bad in domain for bad in BLOCKED_DOMAINS)


def collect_candidates(banned_set):
  candidates = []
  seen_domains = set()
  day_idx = datetime.now().timetuple().tm_yday % len(QUERIES)
  ordered = QUERIES[day_idx:] + QUERIES[:day_idx]

  for q in ordered:
    try:
      with DDGS(timeout=15) as ddgs:
        for r in ddgs.text(q, max_results=20):
          href = (r.get("href") or "").strip()
          title = (r.get("title") or "").strip()
          body = (r.get("body") or "").strip()
          if not is_valid_site(href):
            continue
          domain = urlparse(href).netloc.lower().replace("www.", "")
          if (
              domain in seen_domains
              or domain in banned_set
              or any(
                  t in domain or t in title.lower()
                  for t in banned_set
                  if len(t) > 4
              )
          ):
            continue
          seen_domains.add(domain)
          candidates.append({
              "title": title,
              "url": href,
              "domain": domain,
              "snippet": body,
              "query": q,
          })
      if len(candidates) >= 40:
        break
    except Exception as exc:
      print(f"Search skipped for '{q}': {exc}")
      continue

  return candidates[:40]


def qualify_with_ai(candidates, banned_list, gmail_ok):
  if not EXPLABS_API_KEY or not candidates:
    return {}

  prompt = f"""
You are a B2B prospect researcher for Orvexa Automation.
Orvexa sells RFQ-to-Quotation Automation: it reads drawing-based RFQs, flags missing material/tolerance/finish/revision/quantity details, and prepares quotation drafts for human review. Orvexa does NOT sell PLC/HMI/panels/machinery.

TARGET:
Independent Indian manufacturers (~15-150 employees): CNC machining, precision engineering, forging/casting, sheet metal/fabrication, fasteners, springs, build-to-print with custom/drawing-based work.
Reject marketplaces, traders, sourcing agents, non-Indian companies, large listed conglomerates, and anything matching BANNED items: {banned_list[-120:]}.

RULES:
- Select up to {TARGET_COUNT} strong fits from the candidates below.
- Use ONLY real URLs present in the candidates or "not available". Never invent URLs, emails, or phone numbers.
- Keep each text cell concise (under 12 words).
- Fit score (/100) = ICP fit 30 + workflow pain 25 + buying trigger 20 + website enquiry gap 15 + urgency 10.

Return ONLY valid JSON with this exact structure:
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
  "top_3_summary": "Top 3 companies to contact first and why (1-2 lines)",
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
  try:
    resp = requests.post(API_URL, headers=headers, json=payload, timeout=60)
    resp.raise_for_status()
    content = resp.json()["choices"][0]["message"]["content"].strip()
    if content.startswith("```"):
      parts = content.split("```")
      content = parts[1] if len(parts) > 1 else content
      if content.startswith("json"):
        content = content[4:]
    return json.loads(content.strip())
  except Exception as exc:
    print(f"AI qualification error: {exc}")
    return {}


def main():
  seen = set(load_json(SEEN_FILE, []))
  gmail_banned, gmail_ok = check_gmail_banned()
  full_banned = seen | gmail_banned

  candidates = collect_candidates(full_banned)
  print(f"Collected {len(candidates)} raw candidates.")

  result = qualify_with_ai(candidates, sorted(list(full_banned)), gmail_ok)
  ai_companies = result.get("companies", [])

  final_companies = []
  for item in ai_companies:
    if len(final_companies) >= TARGET_COUNT:
      break
    site = (item.get("website_link") or "").strip()
    name = (item.get("company") or "").strip()
    domain = (
        urlparse(site).netloc.lower().replace("www.", "")
        if site.startswith("http")
        else name.lower()
    )
    if not domain or domain in full_banned:
      continue
    seen.add(domain)
    full_banned.add(domain)
    final_companies.append(item)

  if len(final_companies) < TARGET_COUNT:
    for c in candidates:
      if len(final_companies) >= TARGET_COUNT:
        break
      domain = c["domain"]
      if domain in full_banned:
        continue
      seen.add(domain)
      full_banned.add(domain)
      final_companies.append({
          "company": c["title"].split("|")[0].split("-")[0].strip()[:60] or domain,
          "city_state": "India (verify)",
          "what_they_make": c["snippet"][:75] or "Custom CNC / Precision Manufacturing",
          "website_link": c["url"],
          "proof_link": c["url"],
          "buying_trigger": "Active custom manufacturing capability",
          "trigger_link": "not available",
          "fit_score": 72,
          "fit_reason": "Custom drawing-based manufacturing workflow fit",
          "history_check": "PARTIAL CHECK",
      })

  today_str = datetime.now().strftime("%Y-%m-%d %H:%M IST")
  source_line = result.get(
      "source_check",
      f"Checked: history log, {'Gmail (read-only)' if gmail_ok else 'Gmail unavailable'}; Not checked: HubSpot",
  )
  top_3 = result.get("top_3_summary") or (
      ", ".join([x["company"] for x in final_companies[:3]])
      if final_companies
      else "None"
  )

  save_json(SEEN_FILE, sorted(list(seen)))
  save_json(
      OUT_FILE,
      {
          "updated_at": today_str,
          "top_3_summary": top_3,
          "source_check": source_line,
          "companies": final_companies,
      },
  )
  print(f"Saved {len(final_companies)} companies to {OUT_FILE} at {today_str}")


if __name__ == "__main__":
  main()
