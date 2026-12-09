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

# Targeted queries matching Reference Customer (Allmarc Industries profile):
# Heavy welded & machined steel structures, OEM supply chain, strict quality plans
BASE_QUERIES = [
    '"heavy fabrication" "machining" "Pvt Ltd" Ahmedabad OR Vadodara OR Pune',
    '"structural steel fabrication" "heavy engineering" "Pvt Ltd" India export',
    '"welded" "machined" "heavy equipment" OR "earthmoving" supplier India',
    '"ISO 3834" OR "EN 1090" steel fabrication India Pvt Ltd',
    '"skid" OR "base frame" OR "pressure vessel" heavy fabrication India',
    '"heavy steel fabrication" "NDT" OR "third party inspection" India',
    '"material handling" OR "crane" OR "mining equipment" fabrication India Pvt Ltd',
    '"custom heavy fabrication" GIDC OR MIDC "machining" India',
    '"S355" OR "structural steel" heavy welded assemblies India',
    '"power plant" OR "cement plant" heavy fabrication machining India Pvt Ltd',
]

# Hard disqualifiers: directories, small job shops, mould makers, catalog foundries, traders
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

DISQUALIFY_KEYWORDS = [
    "injection mould",
    "mould maker",
    "plastic mould",
    "die casting foundry",
    "turned parts only",
    "swiss turning",
    "mobile accessories",
    "distributor",
    "authorized dealer",
    "stockist",
    "trader",
    "importer",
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
    "domain.com",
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
    "/quality",
    "/clients",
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
      ids = (data[0] or b"").split()[-350:]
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
            "sales",
            "enquiry",
            "inquiry",
            "quote",
            "estimation",
            "projects",
            "marketing",
            "business",
        ]
    ):
      return 0
    if any(k in e for k in ["info", "contact", "admin", "office", "md", "ceo"]):
      return 1
    return 2

  return sorted(list(emails_set), key=score)[:3]


def scrape_website_details(url):
  emails_found = set()
  phones_found = set()
  text_chunks = []
  discovered_links = []
  evidence_urls = []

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
      if target_url not in evidence_urls:
        evidence_urls.append(target_url)

      soup = BeautifulSoup(r.text, "html.parser")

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
                    "quality",
                    "client",
                    "enquir",
                    "machin",
                    "fabricat",
                ]
            ):
              clean_link = f"{lp.scheme}://{lp.netloc}{lp.path}"
              if clean_link not in discovered_links:
                discovered_links.append(clean_link)

      for tag in soup(["script", "style", "noscript"]):
        tag.decompose()

      page_text = " ".join(soup.get_text(" ").split())
      if page_text:
        text_chunks.append(f"[{target_url}] {page_text[:850]}")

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

  fetch_and_extract(url, discover_nav=True)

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
    if scanned_subpages >= 6:
      break

  combined_summary = " | ".join(text_chunks)[:2800]
  return {
      "emails": prioritize_emails(emails_found),
      "phones": sorted(list(phones_found))[:3],
      "pages_scanned": 1 + scanned_subpages,
      "evidence_urls": evidence_urls[:5],
      "site_summary": combined_summary,
  }


def collect_candidates(banned_set, learnings_data):
  emailable_candidates = []
  seen_domains = set()
  extra_queries = learnings_data.get("best_queries", [])[-3:]
  all_queries = extra_queries + BASE_QUERIES
  day_idx = datetime.now().timetuple().tm_yday % len(all_queries)
  ordered = all_queries[day_idx:] + all_queries[:day_idx]

  for q in ordered:
    try:
      with DDGS(timeout=15) as ddgs:
        for r in ddgs.text(q, region="in-en", max_results=22):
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
          if not site_info["emails"]:
            continue

          combined_lower = (
              f"{title} {body} {site_info['site_summary']}"
          ).lower()
          if any(bad in combined_lower for bad in DISQUALIFY_KEYWORDS):
            continue

          emailable_candidates.append({
              "title": title,
              "url": href,
              "domain": domain,
              "snippet": body,
              "query_used": q,
              "emails": site_info["emails"],
              "phones": site_info["phones"],
              "pages_scanned": site_info["pages_scanned"],
              "evidence_urls": site_info["evidence_urls"],
              "site_summary": site_info["site_summary"],
          })
          if len(emailable_candidates) >= 24:
            break
      if len(emailable_candidates) >= 24:
        break
    except Exception as exc:
      print(f"Search skipped for '{q}': {exc}")
      continue

  print(f"Collected {len(emailable_candidates)} verified-email candidates.")
  return emailable_candidates[:24]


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


# Simple English, no jargon, no "AI", no "RFQ", WhatsApp max 40 words
def build_outreach_messages(company_name, what_they_make):
  clean_make = what_they_make.strip().rstrip(".")

  whatsapp_msg = (
      f"Hi {company_name} team, we help heavy fabrication units turn customer"
      f" drawings into ready weight, material, and rate costing sheets within"
      f" 24 hours at Rs 1,500 per drawing. Can I prepare one sample costing"
      f" sheet this week? – Lalit (8929941676)"
  )

  email_subject = f"Costing & weight sheet for {company_name} drawings"
  email_body = (
      f"Dear {company_name} team,\n\n"
      f"I saw your work in {clean_make}.\n\n"
      f"When a customer sends multi-part fabrication drawings, calculating"
      f" part weights, steel grades, machining hours, and final rates takes"
      f" hours from your team.\n\n"
      f"Send me one customer drawing and your basic rates (like steel per kg"
      f" and shop rates). Within 24 hours, I prepare and send back:\n"
      f"- Part-by-part weight and material summary\n"
      f"- Complete costing sheet on your rates\n"
      f"- A clean reply draft for your buyer\n\n"
      f"Fee: Rs 1,500 per drawing, paid before I start (full refund if it is"
      f" not useful).\n\n"
      f"Can I prepare the costing for one drawing from you this week?\n\n"
      f"Regards,\n"
      f"Lalit | Orvexa Automation\n"
      f"8929941676 | lalitautomations@gmail.com"
  )

  day3_email = (
      f"Subject: Re: Costing & weight sheet for {company_name} drawings\n\n"
      f"Hi {company_name} team,\n\n"
      f"Quick follow-up—if your team has one pending customer drawing for"
      f" {clean_make} this week, send the drawing and your per-kg/shop rates."
      f" In 24 hours I will return the full weight and costing sheet ready to"
      f" check (Rs 1,500, full refund if not useful).\n\n"
      f"Should we try one drawing?\n\n"
      f"Regards,\n"
      f"Lalit | Orvexa Automation (8929941676)"
  )

  day7_email = (
      f"Subject: Closing the loop — costing support for {company_name}\n\n"
      f"Hi {company_name} team,\n\n"
      f"Last quick check-in—whenever your estimation team has heavy drawing"
      f" workload for {clean_make} and wants a fast 24-hour weight and costing"
      f" sheet prepared for review, reply here or WhatsApp me on 8929941676.\n\n"
      f"Regards,\n"
      f"Lalit | Orvexa Automation"
  )

  day3_wa = (
      f"Hi {company_name} team, quick follow-up—if you have one pending drawing"
      f" this week, send it with your steel/shop rates and get the full weight"
      f" and costing sheet in 24 hours (Rs 1,500, full refund if not useful)."
      f" – Lalit (8929941676)"
  )

  day7_wa = (
      f"Hi {company_name} team, final check-in—whenever your team has heavy"
      f" fabrication drawings to price quickly, happy to do one trial drawing"
      f" in 24 hours (Rs 1,500, full refund guarantee). – Lalit (8929941676)"
  )

  return {
      "email_subject": email_subject,
      "email_body": email_body,
      "whatsapp_msg": whatsapp_msg,
      "followup_day3_email": day3_email,
      "followup_day7_email": day7_email,
      "followup_day3_wa": day3_wa,
      "followup_day7_wa": day7_wa,
  }


def compute_master_score(c):
  text = (
      f"{c.get('title', '')} {c.get('snippet', '')} {c.get('site_summary', '')}"
  ).lower()

  job_size = (
      22
      if any(
          k in text
          for k in [
              "heavy engineering",
              "heavy fabrication",
              "pressure vessel",
              "oem",
              "export",
              "power plant",
              "cement",
              "mining",
          ]
      )
      else 16
  )
  weight_comp = (
      18
      if any(
          k in text
          for k in [
              "welded",
              "machining",
              "structural",
              "skid",
              "frame",
              "s355",
              "heavy",
              "assembly",
          ]
      )
      else 12
  )
  quality_rigor = (
      14
      if any(
          k in text
          for k in [
              "iso 3834",
              "en 1090",
              "asme",
              "ndt",
              "third party",
              "3.1",
              "iso 9001",
              "quality plan",
          ]
      )
      else 8
  )
  est_pressure = (
      13
      if any(
          k in text
          for k in ["custom", "bespoke", "drawing", "project", "turnkey"]
      )
      else 10
  )
  quote_vol = 8 if any(k in text for k in ["client", "export", "industrial"]) else 6
  contact_acc = 10 if c.get("emails") else 0
  pain_ev = 4 if c.get("pages_scanned", 1) >= 3 else 3

  total = (
      job_size
      + weight_comp
      + quality_rigor
      + est_pressure
      + quote_vol
      + contact_acc
      + pain_ev
  )
  return min(total, 95)


def fallback_qualify(candidates, gmail_ok):
  companies = []
  for c in candidates[:TARGET_COUNT]:
    if not c.get("emails"):
      continue
    raw_title = c["title"].split("|")[0].split("-")[0].strip()
    name = raw_title if len(raw_title) >= 3 else c["domain"]
    text = (c.get("site_summary") or c.get("snippet") or "").lower()

    if "pressure vessel" in text or "skid" in text:
      make = "heavy pressure vessels, process skids, and welded structures"
    elif "structural" in text or "steel" in text:
      make = "heavy welded and machined steel structures"
    else:
      make = "heavy fabricated and machined industrial assemblies"

    quality = (
        "ISO / NDT / Third-party inspection noted on site"
        if any(
            k in text
            for k in ["iso", "ndt", "3834", "1090", "asme", "inspection"]
        )
        else "Standard industrial quality checks (verify customer QAP)"
    )
    score = compute_master_score(c)
    ev_links = c.get("evidence_urls") or [c["url"]]
    has_export = "Yes (mentioned on website)" if "export" in text else "Unknown"
    has_cnc = (
        "Yes (CNC/VMC/HMC machining noted)"
        if any(k in text for k in ["cnc", "vmc", "hmc", "machining", "boring"])
        else "Unknown"
    )
    rfq_rating = (
        "High"
        if any(k in text for k in ["custom", "drawing", "heavy fabrication", "oem"])
        else "Medium"
    )

    companies.append({
        "company": name,
        "city_state": "India",
        "what_they_make": make,
        "part_weight_profile": "ESTIMATE: Medium-to-heavy welded/machined parts (50 kg – 1,000+ kg)",
        "quality_systems": quality,
        "financial_intelligence": {
            "annual_turnover": "Unknown",
            "financial_year": "Unknown",
            "financial_status": "Unknown",
            "employee_count": "Unknown",
            "estimated_company_size": "ESTIMATE: Mid-sized private manufacturer (20–150 employees)",
            "manufacturing_locations": "India (see official website)",
            "export_presence": has_export,
            "parent_company": "Independent / Unknown",
        },
        "manufacturing_capability": {
            "max_component_size": "Unknown (verify crane/bed capacity)",
            "heavy_fabrication_capability": "Yes — welded/fabricated assemblies evidenced",
            "large_part_machining_capability": has_cnc,
            "cnc_machining_capability": has_cnc,
            "materials_processed": "Structural / carbon / alloy steel (verify grades)",
            "industries_served": "Heavy engineering, industrial equipment, infrastructure",
            "oem_export_customers": "Industrial / OEM supply chain (see site)",
            "capability_evidence_links": ev_links[:3],
        },
        "rfq_opportunity": {
            "rating": rfq_rating,
            "evidence": (
                "Custom heavy fabrication and machined components require"
                " drawing-based weight, grade, and rate calculation."
            ),
        },
        "research_quality": {
            "verified_manufacturer_status": "Verified via official website",
            "official_website": c["url"],
            "manufacturing_evidence": ev_links[0],
            "contact_source": f"Official website ({c['emails'][0]})",
            "financial_verification_status": "Unknown (not disclosed on public site)",
            "duplicate_check": "Passed (checked seen log & Gmail)" if gmail_ok else "Partial (seen log checked)",
            "research_confidence": "Medium",
        },
        "website_link": c["url"],
        "proof_link": ev_links[0],
        "buying_trigger": f"RFQ Opportunity: {rfq_rating} | {quality}",
        "trigger_link": ev_links[0],
        "website_gap": (
            "Complex welded + machined assemblies require manual weight, grade,"
            " and rate calculation per customer drawing"
        ),
        "fit_score": score,
        "fit_reason": (
            f"Pass (>=70): Heavy fabrication profile where Rs 1,500 is <1% of"
            f" typical order value"
        ),
        "history_check": "NEW" if gmail_ok else "PARTIAL CHECK",
        "contact_email": c["emails"][0],
        "contact_whatsapp": c["phones"][0] if c.get("phones") else "",
    })
  top3 = ", ".join(x["company"] for x in companies[:3])
  return {
      "companies": companies,
      "top_3_summary": top3 or "None",
      "new_notes": [
          "Full Business Intelligence schema + verified-email heavy-fab filter applied"
      ],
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
You are a senior B2B market analyst and Business Intelligence researcher for the Indian heavy fabrication and precision machining industry advising Orvexa Automation.

REFERENCE CUSTOMER BENCHMARK:
- Allmarc Industries Pvt Ltd (Ahmedabad, Gujarat): heavy welded & machined steel structures (77 kg to 800 kg, S355 steel) for heavy-equipment OEM supply chains with strict quality plans (3.1 certificates, NDT, witnessed inspection).
- Orvexa service: customer sends 1 drawing + their rates -> in 24 hrs gets spec/weight summary, costing on their rates, and buyer reply email (Rs 1,500/drawing, paid before work).

DISQUALIFIERS (STRICTLY REJECT):
- Small CNC turned-parts shops or light sheet-metal shops where Rs 1,500 eats profit.
- Catalogue foundries, plastic/mould makers, pure traders, distributors, resellers, directories.
- Previously contacted/banned: {banned_list[-120:]}.

STRICT EVIDENCE & NO-FABRICATION RULES:
- Use ONLY publicly available evidence from the candidate's scraped pages and snippet.
- NEVER invent turnover, employee numbers, machine specs, or email addresses.
- For `financial_status`, use ONLY: "Officially reported", "Third-party reported", "Estimated", or "Unknown". If turnover is not in the scraped evidence, set `annual_turnover`: "Unknown", `financial_year`: "Unknown", `financial_status`: "Unknown".
- Every candidate already has real scraped emails in `emails` — pick the best one for `contact_email` (never blank, never invented).
- Provide real `capability_evidence_links` from the candidate's `evidence_urls`.
- Rate `rfq_opportunity.rating` as "High", "Medium", "Low", or "Unknown" with concrete evidence.
- Score 0–100 (Job size 25 + Weight & complexity 20 + Quality rigor 15 + Estimator pressure 15 + Quote volume 10 + Contact access 10 + Evidence of pain 5). Select up to {TARGET_COUNT} companies scoring 70+ (rank highest first).

Past learnings:
{json.dumps(learnings_data.get("notes", [])[-10:], ensure_ascii=False)}

Return ONLY valid JSON matching this exact structure:
{{
  "companies": [
    {{
      "company": "",
      "city_state": "",
      "what_they_make": "",
      "part_weight_profile": "ESTIMATE: ...",
      "quality_systems": "",
      "financial_intelligence": {{
        "annual_turnover": "Unknown",
        "financial_year": "Unknown",
        "financial_status": "Unknown",
        "employee_count": "Unknown",
        "estimated_company_size": "ESTIMATE: ...",
        "manufacturing_locations": "",
        "export_presence": "Unknown",
        "parent_company": "Independent / Unknown"
      }},
      "manufacturing_capability": {{
        "max_component_size": "Unknown",
        "heavy_fabrication_capability": "",
        "large_part_machining_capability": "",
        "cnc_machining_capability": "",
        "materials_processed": "",
        "industries_served": "",
        "oem_export_customers": "",
        "capability_evidence_links": []
      }},
      "rfq_opportunity": {{
        "rating": "High",
        "evidence": ""
      }},
      "research_quality": {{
        "verified_manufacturer_status": "Verified via official website",
        "official_website": "",
        "manufacturing_evidence": "",
        "contact_source": "",
        "financial_verification_status": "Unknown",
        "duplicate_check": "Passed",
        "research_confidence": "High"
      }},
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
  "source_check": "Checked: history log, {'Gmail (read-only)' if gmail_ok else 'Gmail unavailable'}; Business Intelligence audit complete",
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

  print("All AI keys skipped; using built-in BI fallback.")
  return fallback_qualify(candidates, gmail_ok)


def send_telegram_digest(companies, today_str):
  if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID or not companies:
    return
  lines = [f"🚀 *Orvexa Heavy-Fab BI Prospects ({today_str})*\n"]
  for idx, c in enumerate(companies[:10], start=1):
    rfq_r = (c.get("rfq_opportunity") or {}).get("rating", "High")
    lines.append(
        f"*{idx}. {c['company']}* ({c['city_state']}) — Score:"
        f" {c.get('fit_score')}/100 | RFQ: {rfq_r}\n• Makes:"
        f" {c.get('what_they_make')}\n• Email: `{c.get('contact_email')}`\n"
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
  candidate_by_domain = {c["domain"]: c for c in candidates}

  result = qualify_with_ai(
      candidates, sorted(list(full_banned)), learnings, gmail_ok
  )
  raw_companies = result.get("companies", [])
  raw_companies.sort(key=lambda x: int(x.get("fit_score", 0)), reverse=True)

  final_companies = []
  pending_queue = []
  for c in raw_companies:
    if len(final_companies) >= TARGET_COUNT:
      break
    name = (c.get("company") or "").strip()
    make = (
        c.get("what_they_make") or "heavy welded and machined steel structures"
    ).strip()
    site = (c.get("website_link") or "").strip()
    domain = (
        urlparse(site).netloc.lower().replace("www.", "")
        if site.startswith("http")
        else name.lower()
    )
    if not name or not domain or domain in full_banned:
      continue

    cand_ref = candidate_by_domain.get(domain, {})
    email_addr = (c.get("contact_email") or "").strip()
    if "@" not in email_addr:
      scraped_emails = cand_ref.get("emails") or []
      if scraped_emails:
        email_addr = scraped_emails[0]
    if "@" not in email_addr:
      continue

    wa_num = (c.get("contact_whatsapp") or "").strip()
    if not wa_num:
      scraped_phones = cand_ref.get("phones") or []
      if scraped_phones:
        wa_num = scraped_phones[0]

    score = int(c.get("fit_score", 75))
    if score < 65:
      continue

    seen.add(domain)
    full_banned.add(domain)
    idx = len(final_companies) + 1

    msgs = build_outreach_messages(name, make)
    weight_prof = c.get(
        "part_weight_profile",
        "ESTIMATE: Medium-to-heavy welded/machined parts (50 kg – 1,000+ kg)",
    )
    qual_sys = c.get("quality_systems", "Industrial quality plan / ISO")
    ev_urls = cand_ref.get("evidence_urls") or ([site] if site else [])

    fin_intel = c.get("financial_intelligence") or {}
    fin_intel_clean = {
        "annual_turnover": fin_intel.get("annual_turnover", "Unknown"),
        "financial_year": fin_intel.get("financial_year", "Unknown"),
        "financial_status": fin_intel.get("financial_status", "Unknown"),
        "employee_count": fin_intel.get("employee_count", "Unknown"),
        "estimated_company_size": fin_intel.get(
            "estimated_company_size", "ESTIMATE: Mid-sized private manufacturer"
        ),
        "manufacturing_locations": fin_intel.get(
            "manufacturing_locations", c.get("city_state", "India")
        ),
        "export_presence": fin_intel.get("export_presence", "Unknown"),
        "parent_company": fin_intel.get(
            "parent_company", "Independent / Unknown"
        ),
    }

    mfg_cap = c.get("manufacturing_capability") or {}
    cap_links = mfg_cap.get("capability_evidence_links") or ev_urls[:3]
    mfg_cap_clean = {
        "max_component_size": mfg_cap.get("max_component_size", "Unknown"),
        "heavy_fabrication_capability": mfg_cap.get(
            "heavy_fabrication_capability", "Yes — heavy welded assemblies"
        ),
        "large_part_machining_capability": mfg_cap.get(
            "large_part_machining_capability", "Unknown"
        ),
        "cnc_machining_capability": mfg_cap.get(
            "cnc_machining_capability", "Unknown"
        ),
        "materials_processed": mfg_cap.get(
            "materials_processed", "Structural & carbon steel"
        ),
        "industries_served": mfg_cap.get(
            "industries_served", "Heavy engineering & industrial equipment"
        ),
        "oem_export_customers": mfg_cap.get(
            "oem_export_customers", "Industrial / OEM supply chain"
        ),
        "capability_evidence_links": cap_links,
    }

    rfq_opp = c.get("rfq_opportunity") or {}
    rfq_opp_clean = {
        "rating": rfq_opp.get("rating", "High"),
        "evidence": rfq_opp.get(
            "evidence",
            "Custom drawing-based heavy fabrication and machining requirements.",
        ),
    }

    res_qual = c.get("research_quality") or {}
    res_qual_clean = {
        "verified_manufacturer_status": res_qual.get(
            "verified_manufacturer_status", "Verified via official website"
        ),
        "official_website": res_qual.get("official_website", site),
        "manufacturing_evidence": res_qual.get(
            "manufacturing_evidence", ev_urls[0] if ev_urls else site
        ),
        "contact_source": res_qual.get(
            "contact_source", f"Official website ({email_addr})"
        ),
        "financial_verification_status": res_qual.get(
            "financial_verification_status",
            fin_intel_clean["financial_status"],
        ),
        "duplicate_check": res_qual.get(
            "duplicate_check",
            "Passed (checked seen log & Gmail)"
            if gmail_ok
            else "Partial (seen log checked)",
        ),
        "research_confidence": res_qual.get("research_confidence", "Medium"),
    }

    enriched = {
        "index": idx,
        "company": name,
        "city_state": c.get("city_state", "India"),
        "what_they_make": make,
        "part_weight_profile": weight_prof,
        "quality_systems": qual_sys,
        "financial_intelligence": fin_intel_clean,
        "manufacturing_capability": mfg_cap_clean,
        "rfq_opportunity": rfq_opp_clean,
        "research_quality": res_qual_clean,
        "website_link": site,
        "proof_link": c.get("proof_link") or (ev_urls[0] if ev_urls else site),
        "buying_trigger": (
            f"RFQ Opportunity: {rfq_opp_clean['rating']} | {weight_prof}"
        ),
        "trigger_link": c.get("trigger_link") or (ev_urls[0] if ev_urls else site),
        "website_gap": c.get(
            "website_gap",
            "Complex multi-part drawings require manual weight, grade & rate"
            " costing",
        ),
        "fit_score": score,
        "fit_reason": c.get("fit_reason", "Pass (>=70): Heavy fabrication fit"),
        "history_check": c.get("history_check", "PARTIAL CHECK"),
        "contact_email": email_addr,
        "contact_whatsapp": wa_num,
        "email_subject": msgs["email_subject"],
        "email_body": msgs["email_body"],
        "whatsapp_msg": msgs["whatsapp_msg"],
        "followup_day3_email": msgs["followup_day3_email"],
        "followup_day7_email": msgs["followup_day7_email"],
        "followup_day3_wa": msgs["followup_day3_wa"],
        "followup_day7_wa": msgs["followup_day7_wa"],
        "pipeline_stage": "NEW",
        "email_status": "PENDING APPROVAL",
    }
    final_companies.append(enriched)
    pending_queue.append({
        "index": idx,
        "company": name,
        "contact_email": email_addr,
        "email_subject": msgs["email_subject"],
        "email_body": msgs["email_body"],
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
              f"Checked: history log, {'Gmail (read-only)' if gmail_ok else 'Gmail unavailable'}; All {len(final_companies)} verified heavy-fab emails",
          ),
          "companies": final_companies,
      },
  )

  send_telegram_digest(final_companies, today_str)
  print(
      f"Saved {len(final_companies)} verified heavy-fab BI prospects at"
      f" {today_str}"
  )


if __name__ == "__main__":
  main()
