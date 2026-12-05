from datetime import datetime
import email
from email.header import decode_header
from email.message import EmailMessage
import imaplib
import json
import os
import re
import smtplib
from urllib.parse import urljoin, urlparse
from bs4 import BeautifulSoup
from ddgs import DDGS
import requests

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GROQ_API_KEY_1 = os.getenv("GROQ_API_KEY_1", "").strip()
GROQ_API_KEY_2 = os.getenv("GROQ_API_KEY_2", "").strip()

GMAIL_ADDRESS = os.getenv("GMAIL_ADDRESS", "").strip()
GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD", "").strip()
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()

RUN_MODE = os.getenv("RUN_MODE", "discover").strip().lower()
APPROVED_NUMBERS = os.getenv("APPROVED_NUMBERS", "").strip()

SEEN_FILE = "data/seen_companies.json"
LEARNINGS_FILE = "data/learnings.json"
PENDING_FILE = "data/pending_outreach.json"
OUT_FILE = "public/companies.json"
TARGET_COUNT = 15

BASE_QUERIES = [
    '"Pvt Ltd" "CNC machining" India custom components',
    '"precision engineering" "Pune" OR "Ahmedabad" OR "Rajkot" manufacturing',
    '"sheet metal fabrication" "laser cutting" India custom',
    '"forging" OR "casting" manufacturer India export expansion',
    '"fasteners" OR "springs" manufacturer India industrial',
    '"build to print" OR "custom fabrication" manufacturer India',
    '"precision turned components" manufacturer India ISO',
    '"heavy fabrication" GIDC OR MIDC manufacturer India',
    '"VMC machining" OR "CNC turning" manufacturer India',
    '"investment casting" OR "die casting" manufacturer India',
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
    "alibaba",
    "globalsources",
    "europages",
    "kompass",
    "thomasnet",
    "dnb.com",
    "zoominfo",
    "crunchbase",
    "tracxn",
    "pitchbook",
    "fundoodata",
    "companycheck",
    "allindiafacts",
    "quickcompany",
    "falconebiz",
    "cleartax",
    "vakilsearch",
]

JUNK_EMAIL_TOKENS = [
    "example.com",
    "sentry.io",
    "wixpress",
    "wordpress",
    "schema.org",
    "cloudflare",
    "yourdomain",
    "email.com",
    ".png",
    ".jpg",
    ".jpeg",
    ".svg",
    ".webp",
    ".gif",
    ".css",
    ".js",
]

DEEP_PATHS = [
    "/contact",
    "/contact-us",
    "/about",
    "/about-us",
    "/products",
    "/capabilities",
    "/infrastructure",
    "/facilities",
    "/rfq",
    "/enquiry",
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
      ids = (data[0] or b"").split()[-300:]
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
                d = token.split("@")[-1].strip()
                if d and d not in {
                    "gmail.com",
                    "yahoo.com",
                    "outlook.com",
                    "hotmail.com",
                }:
                  banned.add(d)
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
  parsed = urlparse(url)
  domain = parsed.netloc.lower()
  if not domain or "." not in domain:
    return False
  if any(bad in domain for bad in BLOCKED_DOMAINS):
    return False
  path_lower = parsed.path.lower()
  if any(
      ext in path_lower
      for ext in [".pdf", ".doc", ".docx", ".xls", ".xlsx", ".zip"]
  ):
    return False
  return True


def clean_email(raw_email):
  e = raw_email.strip().strip(".,;:()[]<>\"'").lower()
  if "@" not in e or len(e) > 80:
    return ""
  if any(j in e for j in JUNK_EMAIL_TOKENS):
    return ""
  local, _, dom = e.partition("@")
  if not local or "." not in dom or len(dom.split(".")[-1]) < 2:
    return ""
  return e


def prioritize_emails(emails_set):
  def score(e):
    if any(
        k in e
        for k in [
            "rfq",
            "sales",
            "enquiry",
            "inquiry",
            "quote",
            "marketing",
            "purchase",
        ]
    ):
      return 0
    if any(k in e for k in ["info", "contact", "admin", "office"]):
      return 1
    return 2

  return sorted(list(emails_set), key=score)[:3]


def scrape_website_details(url):
  emails_found = set()
  phones_found = set()
  text_chunks = []
  discovered_links = []

  parsed = urlparse(url)
  base = f"{parsed.scheme}://{parsed.netloc}"
  base_domain = parsed.netloc.lower().replace("www.", "")

  session = requests.Session()
  session.headers.update({
      "User-Agent": (
          "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
          " Chrome/124.0 Safari/537.36"
      )
  })

  def fetch_and_extract(target_url, discover_nav=False):
    try:
      r = session.get(target_url, timeout=8, allow_redirects=True)
      if r.status_code != 200 or "text/html" not in r.headers.get(
          "Content-Type", ""
      ):
        return
      soup = BeautifulSoup(r.text, "html.parser")

      # Extract mailto, tel, wa.me and internal relevant links
      for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        href_low = href.lower()
        if href_low.startswith("mailto:"):
          ce = clean_email(href[7:].split("?")[0])
          if ce:
            emails_found.add(ce)
        elif href_low.startswith("tel:") or "wa.me/" in href_low:
          digits = re.sub(r"\D", "", href)[-10:]
          if len(digits) == 10 and digits[0] in "6789":
            phones_found.add("+91" + digits)
        elif discover_nav:
          full_link = urljoin(base, href)
          lp = urlparse(full_link)
          if lp.netloc.lower().replace("www.", "") == base_domain:
            if any(
                kw in lp.path.lower()
                for kw in [
                    "contact",
                    "about",
                    "product",
                    "capabilit",
                    "infra",
                    "facilit",
                    "rfq",
                    "enquir",
                    "machin",
                ]
            ):
              clean_link = f"{lp.scheme}://{lp.netloc}{lp.path}"
              if clean_link not in discovered_links:
                discovered_links.append(clean_link)

      for tag in soup(["script", "style", "noscript"]):
        tag.decompose()

      page_text = " ".join(soup.get_text(" ").split())
      if page_text:
        text_chunks.append(page_text[:850])

      for m in re.findall(
          r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", r.text
      ):
        ce = clean_email(m)
        if ce:
          emails_found.add(ce)

      for p in re.findall(r"(?:\+91[\s-]?)?[6-9]\d{9}", page_text):
        digits = re.sub(r"\D", "", p)[-10:]
        if len(digits) == 10:
          phones_found.add("+91" + digits)
    except Exception:
      return

  # 1. Scan homepage first and discover real internal links
  fetch_and_extract(url, discover_nav=True)

  # 2. Merge discovered internal links + fallback standard paths (cap at 5 subpages)
  candidate_pages = list(discovered_links)
  for p in DEEP_PATHS:
    full_p = urljoin(base, p)
    if full_p not in candidate_pages:
      candidate_pages.append(full_p)

  visited = {url.rstrip("/")}
  scanned_subpages = 0
  for target in candidate_pages:
    norm = target.rstrip("/")
    if norm in visited:
      continue
    visited.add(norm)
    fetch_and_extract(target, discover_nav=False)
    scanned_subpages += 1
    if scanned_subpages >= 5:
      break

  combined_summary = " | ".join(text_chunks)[:2200]
  return {
      "emails": prioritize_emails(emails_found),
      "phones": sorted(list(phones_found))[:3],
      "pages_scanned": 1 + scanned_subpages,
      "site_summary": combined_summary,
  }


def collect_candidates(banned_set, learnings_data):
  candidates = []
  seen_domains = set()
  extra_queries = learnings_data.get("best_queries", [])[-3:]
  all_queries = extra_queries + BASE_QUERIES
  day_idx = datetime.now().timetuple().tm_yday % len(all_queries)
  ordered = all_queries[day_idx:] + all_queries[:day_idx]

  for q in ordered:
    try:
      with DDGS(timeout=15) as ddgs:
        for r in ddgs.text(q, region="in-en", max_results=16):
          href = (r.get("href") or "").strip()
          title = (r.get("title") or "").strip()
          body = (r.get("body") or "").strip()
          if not is_valid_site(href):
            continue
          domain = urlparse(href).netloc.lower().replace("www.", "")
          if domain in seen_domains or domain in banned_set:
            continue
          seen_domains.add(domain)
          site_info = scrape_website_details(href)
          if not site_info["site_summary"] and not body:
            continue
          candidates.append({
              "title": title,
              "url": href,
              "domain": domain,
              "snippet": body,
              "query_used": q,
              "emails": site_info["emails"],
              "phones": site_info["phones"],
              "pages_scanned": site_info["pages_scanned"],
              "site_summary": site_info["site_summary"],
          })
      if len(candidates) >= 24:
        break
    except Exception as exc:
      print(f"Search skipped for '{q}': {exc}")
      continue
  return candidates[:24]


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


def build_exact_email(company_name, what_they_make):
  clean_make = what_they_make.strip().rstrip(".")
  subject = f"1 drawing RFQ for {company_name}"
  body = (
      f"Dear {company_name} team,\n\n"
      f"I saw that {company_name} makes {clean_make}. "
      f"I help fabricators and manufacturers price RFQs faster.\n\n"
      f"Send me one drawing and your rates. In 24 hours you get:\n\n"
      f"• A spec sheet (material, tolerance, finish)\n"
      f"• The costing on your rates\n"
      f"• A reply email for your buyer\n\n"
      f"₹1,500 per drawing, paid before I start. Full refund if it's not useful.\n\n"
      f"Can I take one drawing from you this week?\n\n"
      f"Regards,\n"
      f"Lalit | Founder, Orvexa Automation\n"
      f"8929941676 | lalitautomations@gmail.com"
  )
  return subject, body


def build_exact_whatsapp(company_name, what_they_make):
  clean_make = what_they_make.strip().rstrip(".")
  return (
      f"Hi {company_name} team, saw that {company_name} makes {clean_make}. "
      f"I help fabricators and manufacturers price RFQs faster. "
      f"Send me one drawing and your rates—in 24 hours you get a spec sheet"
      f" (material, tolerance, finish), the costing on your rates, and a reply"
      f" email for your buyer. ₹1,500 per drawing, paid before I start (full"
      f" refund if it's not useful). Can I take one drawing from you this week?"
      f" – Lalit, Orvexa Automation (8929941676)"
  )


def build_followups(company_name, what_they_make):
  clean_make = what_they_make.strip().rstrip(".")
  day3_email_subj = f"Re: 1 drawing RFQ for {company_name}"
  day3_email_body = (
      f"Hi {company_name} team,\n\n"
      f"Following up briefly on my note regarding RFQ costing for"
      f" {clean_make}.\n\n"
      f"If your estimation team has even 1 pending drawing RFQ this week, send"
      f" the PDF/STEP + your rate card. Within 24 hours I'll send back the"
      f" extracted spec sheet, costing sheet on your rates, and buyer reply"
      f" email (₹1,500, full refund if not useful).\n\n"
      f"Worth trying on 1 drawing?\n\n"
      f"Regards,\n"
      f"Lalit | Orvexa Automation\n"
      f"8929941676"
  )

  day7_email_subj = f"Closing the loop — RFQ support for {company_name}"
  day7_email_body = (
      f"Hi {company_name} team,\n\n"
      f"Last quick check-in before I close this thread—if you ever get a"
      f" backlog of customer drawings for {clean_make} and want a fast 24-hour"
      f" spec + costing sheet ready for review, feel free to reply here or"
      f" WhatsApp me on 8929941676.\n\n"
      f"Wishing you a strong quarter ahead.\n\n"
      f"Regards,\n"
      f"Lalit | Orvexa Automation"
  )

  day3_wa = (
      f"Hi {company_name} team, quick follow-up—if you have 1 pending customer"
      f" drawing for {clean_make} this week, send it over with your rates. I'll"
      f" deliver the full spec sheet + costing + buyer reply email in 24 hrs"
      f" (₹1,500, full refund if not useful). Should we test 1 drawing? – Lalit"
      f" (8929941676)"
  )

  day7_wa = (
      f"Hi {company_name} team, final check-in—whenever your team has heavy"
      f" drawing RFQ load for {clean_make}, happy to handle 1 trial RFQ in 24"
      f" hrs (₹1,500, full refund guarantee). Keep my number handy anytime! –"
      f" Lalit, Orvexa Automation"
  )

  return {
      "followup_day3_email": (
          f"Subject: {day3_email_subj}\n\n{day3_email_body}"
      ),
      "followup_day7_email": (
          f"Subject: {day7_email_subj}\n\n{day7_email_body}"
      ),
      "followup_day3_wa": day3_wa,
      "followup_day7_wa": day7_wa,
  }


def compute_smart_fit_score(c):
  text = (
      f"{c.get('title', '')} {c.get('snippet', '')} {c.get('site_summary', '')}"
  ).lower()
  score = 68
  if any(
      k in text
      for k in [
          "cnc",
          "vmc",
          "machining",
          "sheet metal",
          "laser cutting",
          "forging",
          "casting",
          "fastener",
          "fabrication",
      ]
  ):
    score += 10
  if any(
      k in text for k in ["iso 9001", "iatf", "export", "oem", "custom", "drawing"]
  ):
    score += 6
  if c.get("emails"):
    score += 6
  if c.get("phones"):
    score += 4
  if c.get("pages_scanned", 1) >= 3:
    score += 3
  return min(score, 97)


def fallback_qualify(candidates, gmail_ok):
  companies = []
  for c in candidates[:TARGET_COUNT]:
    raw_title = c["title"].split("|")[0].split("-")[0].strip()
    name = raw_title if len(raw_title) >= 3 else c["domain"]
    text = (c.get("site_summary") or c.get("snippet") or "").lower()
    if "cnc" in text or "vmc" in text:
      make = "CNC machined and precision turned components"
    elif "sheet metal" in text or "laser" in text:
      make = "custom sheet metal and laser-cut fabricated components"
    elif "forging" in text or "casting" in text:
      make = "precision forgings, castings, and machined parts"
    elif "fastener" in text or "spring" in text:
      make = "industrial fasteners and precision springs"
    else:
      make = "custom machined and fabricated engineering components"

    gap = (
        "No upfront drawing tolerance/finish checklist on enquiry page"
        if "rfq" not in text
        else "Manual email/form RFQ intake without structured spec breakdown"
    )
    companies.append({
        "company": name,
        "city_state": "India",
        "what_they_make": make,
        "website_link": c["url"],
        "proof_link": c["url"],
        "buying_trigger": (
            f"Active B2B custom manufacturing ({c.get('pages_scanned', 1)}"
            " pages scanned)"
        ),
        "trigger_link": c["url"],
        "website_gap": gap,
        "fit_score": compute_smart_fit_score(c),
        "fit_reason": "Custom drawing-based Indian manufacturer",
        "history_check": "NEW" if gmail_ok else "PARTIAL CHECK",
        "contact_email": c["emails"][0] if c.get("emails") else "",
        "contact_whatsapp": c["phones"][0] if c.get("phones") else "",
    })
  top3 = ", ".join(x["company"] for x in companies[:3])
  return {
      "companies": companies,
      "top_3_summary": top3 or "None",
      "new_notes": ["Deep multi-page scraper audit completed successfully"],
      "suggested_query": "",
  }


def call_gemini(prompt):
  if not GEMINI_API_KEY:
    return None
  for model_id in ["gemini-2.5-flash", "gemini-2.0-flash"]:
    try:
      url = f"[https://generativelanguage.googleapis.com/v1beta/models/](https://generativelanguage.googleapis.com/v1beta/models/){model_id}:generateContent?key={GEMINI_API_KEY}"
      payload = {
          "contents": [{"parts": [{"text": prompt}]}],
          "generationConfig": {"temperature": 0.15},
      }
      resp = requests.post(url, json=payload, timeout=90)
      resp.raise_for_status()
      raw = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
      parsed = extract_json_object(raw)
      if parsed.get("companies"):
        print(f"Success using Gemini ({model_id})")
        return parsed
    except Exception as e:
      print(f"Gemini ({model_id}) skipped: {e}")
  return None


def call_groq(prompt, api_key, label):
  if not api_key:
    return None
  for model_id in ["openai/gpt-oss-120b", "openai/gpt-oss-20b"]:
    try:
      url = "[https://api.groq.com/openai/v1/chat/completions](https://api.groq.com/openai/v1/chat/completions)"
      headers = {
          "Authorization": f"Bearer {api_key}",
          "Content-Type": "application/json",
      }
      payload = {
          "model": model_id,
          "messages": [{"role": "user", "content": prompt}],
          "temperature": 0.15,
      }
      resp = requests.post(url, headers=headers, json=payload, timeout=90)
      resp.raise_for_status()
      raw = resp.json()["choices"][0]["message"]["content"]
      parsed = extract_json_object(raw)
      if parsed.get("companies"):
        print(f"Success using {label} ({model_id})")
        return parsed
    except Exception as e:
      print(f"{label} ({model_id}) skipped: {e}")
  return None


def qualify_with_ai(candidates, banned_list, learnings_data, gmail_ok):
  if not candidates:
    return {}

  prompt = f"""
You are a B2B prospect researcher for Orvexa Automation.
Orvexa helps Indian custom/drawing-based manufacturers (CNC machining, precision engineering, sheet metal/fabrication, forging/casting, fasteners/springs) price drawing RFQs faster in 24 hours.

Past self-learning notes:
{json.dumps(learnings_data.get("notes", [])[-10:], ensure_ascii=False)}

Rules:
- Select up to {TARGET_COUNT} genuine independent Indian manufacturers (~15-150 employees) from the candidates, prioritizing those with verified contact emails/phones and clear custom manufacturing capabilities.
- Reject directories, marketplaces, traders, non-Indian companies, huge listed groups, and banned items: {banned_list[-120:]}.
- Analyze each company's multi-page website text/snippet to identify 1 concrete website or quoting/RFQ gap.
- "what_they_make" MUST be a clean lowercase noun phrase that fits naturally after "I saw that [Company] makes ..." (e.g., "precision alloy castings and machined components").
- Only use emails/phones actually found in the candidate's emails/phones list (or "" if none). Never invent contacts.
- Also provide 1-2 short "new_notes" and 1 "suggested_query" for future self-learning.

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
      "website_gap": "",
      "fit_score": 82,
      "fit_reason": "",
      "history_check": "{'NEW' if gmail_ok else 'PARTIAL CHECK'}",
      "contact_email": "",
      "contact_whatsapp": ""
    }}
  ],
  "top_3_summary": "",
  "source_check": "Checked: history log, {'Gmail (read-only)' if gmail_ok else 'Gmail unavailable'}; Not checked: HubSpot",
  "new_notes": [],
  "suggested_query": ""
}}

Candidates:
{json.dumps(candidates, ensure_ascii=False)}
"""

  res = call_gemini(prompt)
  if res:
    return res

  res = call_groq(prompt, GROQ_API_KEY_1, "Groq Key 1")
  if res:
    return res

  res = call_groq(prompt, GROQ_API_KEY_2, "Groq Key 2")
  if res:
    return res

  print("All AI keys skipped; using built-in smart fallback.")
  return fallback_qualify(candidates, gmail_ok)


def send_telegram_digest(companies, today_str):
  if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID or not companies:
    return
  lines = [f"🚀 *Orvexa Daily Prospects ({today_str})*\n"]
  for idx, c in enumerate(companies[:10], start=1):
    lines.append(
        f"*{idx}. {c['company']}* ({c['city_state']})\n"
        f"• Gap: {c.get('website_gap', 'Custom RFQ quoting')}\n"
        f"• Email: `{c.get('contact_email') or 'not on site'}` | WA:"
        f" `{c.get('contact_whatsapp') or 'not on site'}`\n"
        f"• WA Msg:\n_{c.get('whatsapp_msg', '')}_\n"
    )
  text = "\n".join(lines)[:4000]
  try:
    requests.post(
        f"[https://api.telegram.org/bot](https://api.telegram.org/bot){TELEGRAM_BOT_TOKEN}/sendMessage",
        json={
            "chat_id": TELEGRAM_CHAT_ID,
            "text": text,
            "parse_mode": "Markdown",
        },
        timeout=15,
    )
  except Exception as e:
    print(f"Telegram notification skipped: {e}")


def run_send_approved():
  pending = load_json(PENDING_FILE, [])
  if not pending:
    print("No pending drafts in queue.")
    return
  if not GMAIL_ADDRESS or not GMAIL_APP_PASSWORD:
    print("Missing Gmail secrets; cannot send.")
    return

  raw = APPROVED_NUMBERS.upper()
  if not raw:
    print("APPROVED_NUMBERS is empty. No emails sent.")
    return

  send_all = raw == "ALL"
  selected_indices = set()
  if not send_all:
    for part in raw.split(","):
      part = part.strip()
      if part.isdigit():
        selected_indices.add(int(part))

  sent_count = 0
  with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
    smtp.login(GMAIL_ADDRESS, GMAIL_APP_PASSWORD)
    for item in pending:
      idx = item.get("index")
      to_addr = (item.get("contact_email") or "").strip()
      if item.get("sent"):
        continue
      if (send_all or idx in selected_indices) and "@" in to_addr:
        msg = EmailMessage()
        msg["From"] = GMAIL_ADDRESS
        msg["To"] = to_addr
        msg["Subject"] = item["email_subject"]
        msg.set_content(item["email_body"])
        smtp.send_message(msg)
        item["sent"] = True
        item["sent_at"] = datetime.now().strftime("%Y-%m-%d %H:%M IST")
        sent_count += 1
        print(f"Sent approved email #{idx} to {item['company']} ({to_addr})")

  save_json(PENDING_FILE, pending)
  latest = load_json(OUT_FILE, {})
  if "companies" in latest:
    sent_map = {p["index"]: p.get("sent", False) for p in pending}
    for c in latest["companies"]:
      if sent_map.get(c.get("index")):
        c["email_status"] = "SENT"
    save_json(OUT_FILE, latest)
  print(f"Total approved emails sent: {sent_count}")


def main():
  if RUN_MODE == "send_approved":
    run_send_approved()
    return

  seen = set(load_json(SEEN_FILE, []))
  learnings = load_json(LEARNINGS_FILE, {"notes": [], "best_queries": []})
  gmail_banned, gmail_ok = check_gmail_banned()
  full_banned = seen | gmail_banned

  candidates = collect_candidates(full_banned, learnings)
  result = qualify_with_ai(
      candidates, sorted(list(full_banned)), learnings, gmail_ok
  )
  raw_companies = result.get("companies", [])[:TARGET_COUNT]

  final_companies = []
  pending_queue = []
  for idx, c in enumerate(raw_companies, start=1):
    name = (c.get("company") or "").strip()
    make = (
        c.get("what_they_make") or "custom machined and fabricated components"
    ).strip()
    site = (c.get("website_link") or "").strip()
    domain = (
        urlparse(site).netloc.lower().replace("www.", "")
        if site.startswith("http")
        else name.lower()
    )
    if not name or not domain or domain in full_banned:
      continue
    seen.add(domain)
    full_banned.add(domain)

    subj, body = build_exact_email(name, make)
    wa_msg = build_exact_whatsapp(name, make)
    followups = build_followups(name, make)

    enriched = {
        "index": idx,
        "company": name,
        "city_state": c.get("city_state", "India"),
        "what_they_make": make,
        "website_link": site,
        "proof_link": c.get("proof_link") or site,
        "buying_trigger": c.get("buying_trigger", "Active custom manufacturing"),
        "trigger_link": c.get("trigger_link", "not available"),
        "website_gap": c.get(
            "website_gap", "No upfront RFQ drawing/tolerance checklist"
        ),
        "fit_score": c.get("fit_score", 80),
        "fit_reason": c.get("fit_reason", ""),
        "history_check": c.get("history_check", "PARTIAL CHECK"),
        "contact_email": (c.get("contact_email") or "").strip(),
        "contact_whatsapp": (c.get("contact_whatsapp") or "").strip(),
        "email_subject": subj,
        "email_body": body,
        "whatsapp_msg": wa_msg,
        "followup_day3_email": followups["followup_day3_email"],
        "followup_day7_email": followups["followup_day7_email"],
        "followup_day3_wa": followups["followup_day3_wa"],
        "followup_day7_wa": followups["followup_day7_wa"],
        "pipeline_stage": "NEW",
        "email_status": "PENDING APPROVAL",
    }
    final_companies.append(enriched)
    pending_queue.append({
        "index": idx,
        "company": name,
        "contact_email": enriched["contact_email"],
        "email_subject": subj,
        "email_body": body,
        "sent": False,
    })

  for note in result.get("new_notes", []):
    if note and note not in learnings["notes"]:
      learnings["notes"].append(note)
  sq = (result.get("suggested_query") or "").strip()
  if sq and sq not in learnings["best_queries"]:
    learnings["best_queries"].append(sq)
  learnings["notes"] = learnings["notes"][-40:]
  learnings["best_queries"] = learnings["best_queries"][-15:]

  today_str = datetime.now().strftime("%Y-%m-%d %H:%M IST")
  save_json(SEEN_FILE, sorted(list(seen)))
  save_json(LEARNINGS_FILE, learnings)
  save_json(PENDING_FILE, pending_queue)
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

  send_telegram_digest(final_companies, today_str)
  print(
      f"Saved {len(final_companies)} prospects with exact ₹1,500 drafts at"
      f" {today_str}"
  )


if __name__ == "__main__":
  main()
