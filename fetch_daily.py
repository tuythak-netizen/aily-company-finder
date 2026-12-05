from datetime import datetime
import email
from email.header import decode_header
import imaplib
import json
import os
import re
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
    '"Pvt Ltd" "CNC machining" India custom components',
    '"precision engineering" "Pune" OR "Ahmedabad" OR "Rajkot" manufacturing',
    '"sheet metal fabrication" "laser cutting" India custom',
    '"forging" OR "casting" manufacturer India export expansion',
    '"fasteners" OR "springs" manufacturer India industrial',
    '"build to print" OR "custom fabrication" manufacturer India',
    '"precision turned components" manufacturer India ISO',
    '"heavy fabrication" GIDC OR MIDC manufacturer India',
    '"CNC turning" "VMC" job work manufacturer India',
    '"industrial valves" OR "precision parts" manufacturer India plant',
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
    "heavy.com",
    "hevyapp.com",
    "naukri.com",
    "indeed.com",
    "shine.com",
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
      ids = (data[0] or b"").split()[-200:]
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
        for r in ddgs.text(q, region="in-en", max_results=20):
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
          })
      if len(candidates) >= 55:
        break
    except Exception as exc:
      print(f"Search skipped for '{q}': {exc}")
      continue

  return candidates[:55]


def extract_json_object(text):
  text = text.strip()
  if "```" in text:
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if match:
      text = match.group(1)
  start = text.find("{")
  end = text.rfind("}")
  if start != -1 and end != -1:
    text = text[start : end + 1]
  return json.loads(text)


def qualify_with_ai(candidates, banned_list, gmail_ok):
  if not EXPLABS_API_KEY:
    print("ERROR: EXPLABS_API_KEY is missing!")
    return {}
  if not candidates:
    print("ERROR: No candidates collected from search.")
    return {}

  prompt = f"""
You are a B2B prospect researcher for Orvexa Automation.
Orvexa sells RFQ-to-Quotation Automation: it reads drawing-based RFQs, flags missing material/tolerance/finish/revision/quantity details, and prepares quotation drafts for human review. Orvexa does NOT sell PLC/HMI/panels/machinery.

TARGET:
Independent Indian manufacturers (~15-150 employees): CNC machining, precision engineering, forging/casting, sheet metal/fabrication, fasteners, springs, build-to-print with custom/drawing-based work.

STRICT REJECTIONS (DO NOT INCLUDE):
- Non-Indian companies, US/European local businesses, hospitals, gyms, news sites, software apps, marketplaces, directories, traders, or huge listed conglomerates.
- Any company matching BANNED items: {banned_list[-120:]}.

RULES:
- Select ONLY genuine independent Indian manufacturers from the candidates below (up to {TARGET_COUNT} companies).
- Extract the real company name (clean name, NOT page titles like "Home" or "Contact Us") and real City, State in India.
- Use ONLY real URLs from the candidates or "not available". Never invent URLs, emails, or phone numbers.
- Keep each text cell concise (under 12 words).
- Calculate real Fit score (/100) = ICP fit 30 + workflow pain 25 + buying trigger 20 + website enquiry gap 15 + urgency 10.

Return ONLY valid JSON:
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
      "fit_score": 82,
      "fit_reason": "",
      "history_check": "{'NEW' if gmail_ok else 'PARTIAL CHECK'}"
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
      "temperature": 0.1,
  }
  try:
    resp = requests.post(API_URL, headers=headers, json=payload, timeout=90)
    print(f"AI API Status: {resp.status_code}")
    if resp.status_code != 200:
      print(f"AI API Response: {resp.text[:400]}")
      return {}
    content = resp.json()["choices"][0]["message"]["content"]
    return extract_json_object(content)
  except Exception as exc:
    print(f"AI qualification error: {exc}")
    return {}


def main():
  seen = set(load_json(SEEN_FILE, []))
  gmail_banned, gmail_ok = check_gmail_banned()
  full_banned = seen | gmail_banned

  candidates = collect_candidates(full_banned)
  print(f"Collected {len(candidates)} India-region candidates.")

  result = qualify_with_ai(candidates, sorted(list(full_banned)), gmail_ok)
  ai_companies = result.get("companies", [])
  print(f"AI returned {len(ai_companies)} qualified companies.")

  final_companies = []
  for item in ai_companies:
    if len(final_companies) >= TARGET_COUNT:
      break
    site = (item.get("website_link") or "").strip()
    name = (item.get("company") or "").strip()
    if not name or name.lower() in {"home", "about", "contact", "index"}:
      continue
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

  today_str = datetime.now().strftime("%Y-%m-%d %H:%M IST")
  source_line = result.get(
      "source_check",
      f"Checked: history log, {'Gmail (read-only)' if gmail_ok else 'Gmail unavailable'}; Not checked: HubSpot",
  )
  top_3 = result.get("top_3_summary") or (
      ", ".join([x["company"] for x in final_companies[:3]])
      if final_companies
      else "Run check needed — inspect Actions log"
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
  print(f"Saved {len(final_companies)} qualified companies to {OUT_FILE}")


if __name__ == "__main__":
  main()
