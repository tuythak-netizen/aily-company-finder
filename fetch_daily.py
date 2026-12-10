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

# Broader + targeted queries for Indian heavy fabrication, structural steel, skids, vessels & machining
BASE_QUERIES = [
    '"heavy fabrication" "machining" "Pvt Ltd" Ahmedabad OR Vadodara OR Pune',
    '"structural steel fabrication" "heavy engineering" "Pvt Ltd" India',
    '"welded" "machined" "heavy equipment" OR "earthmoving" India',
    '"ISO 3834" OR "EN 1090" steel fabrication India Pvt Ltd',
    '"skid" OR "base frame" OR "pressure vessel" fabrication India',
    '"heavy steel fabrication" "NDT" OR "inspection" India',
    '"material handling" OR "crane" OR "mining equipment" fabrication India',
    '"custom heavy fabrication" GIDC OR MIDC "machining" India',
    '"S355" OR "structural steel" welded assemblies India Pvt Ltd',
    '"power plant" OR "cement plant" heavy fabrication India',
    'heavy engineering fabrication machining company India Pvt Ltd',
    'industrial steel fabrication CNC machining manufacturer India',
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

DISQUALIFY_KEYWORDS = [
    "injection mould",
    "mould maker",
    "plastic mould",
    "die casting foundry",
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
  reachable = False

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
    nonlocal reachable
    try:
      r = session.get(target_url, timeout=7, allow_redirects=True)
      if r.status_code != 200 or "text/html" not in r.headers.get(
          "Content-Type", ""
      ):
        return
      reachable = True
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
        text_chunks.append(f"[{target_url}] {page_text[:800]}")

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
    if scanned_subpages >= 5:
      break

  emails_list = prioritize_emails(emails_found)
  email_source_type = "scraped"
  if not emails_list and reachable and base_domain:
    # Fallback to standard domain contact address if site is live but email is in image/form
    emails_list = [f"info@{base_domain}"]
    email_source_type = "domain_fallback"

  combined_summary = " | ".join(text_chunks)[:2600]
  return {
      "emails": emails_list,
      "email_source_type": email_source_type,
      "phones": sorted(list(phones_found))[:3],
      "pages_scanned": 1 + scanned_subpages,
      "evidence_urls": evidence_urls[:5] or [url],
      "site_summary": combined_summary,
  }


def collect_candidates(banned_set, learnings_data):
  candidates = []
  seen_domains = set()
  extra_queries = learnings_data.get("best_queries", [])[-4:]
  all_queries = extra_queries + BASE_QUERIES
  day_idx = datetime.now().timetuple().tm_yday % len(all_queries)
  ordered = all_queries[day_idx:] + all_queries[:day_idx]

  # Run up to 4 queries per run so we get enough fresh companies to reach 15
  for q in ordered[:4]:
    try:
      with DDGS(timeout=15) as ddgs:
        for r in ddgs.text(q, region="in-en", max_results=30):
          href = (r.get("href") or "").strip()
          title = (r.get("title") or "").strip()
          body = (r.get("body") or "").strip()
          if not is_valid_site(href):
            continue
          domain = urlparse(href).netloc.lower().replace("www.", "")
          if domain in seen_domains or domain in banned_set:
            continue
          seen_domains.add(domain)

          combined_lower = f"{title} {body}".lower()
          if any(bad in combined_lower for bad in DISQUALIFY_KEYWORDS):
            continue

          site_info = scrape_website_details(href)
          full_text_lower = f"{combined_lower} {site_info['site_summary']}".lower()
          if any(bad in full_text_lower for bad in DISQUALIFY_KEYWORDS):
            continue

          candidates.append({
              "title": title,
              "url": href,
              "domain": domain,
              "snippet": body,
              "query_used": q,
              "emails": site_info["emails"],
              "email_source_type": site_info["email_source_type"],
              "phones": site_info["phones"],
              "pages_scanned": site_info["pages_scanned"],
              "evidence_urls": site_info["evidence_urls"],
              "site_summary": site_info["site_summary"],
          })
          if len(candidates) >= 45:
            break
      if len(candidates) >= 45:
        break
    except Exception as exc:
      print(f"Search skipped for '{q}': {exc}")
      continue

  print(f"Collected {len(candidates)} fresh candidate companies.")
  return candidates[:45]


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
  contact_acc = 10 if c.get("email_source_type") == "scraped" else 6
  pain_ev = 4 if c.get("pages_scanned", 1) >= 2 else 3

  total = (
      job_size
      + weight_comp
      + quality_rigor
      + est_pressure
      + quote_vol
      + contact_acc
      + pain_ev
  )
  return min(max(total, 55), 95)


def candidate_to_company_obj(c, gmail_ok, ai_item=None):
  ai_item = ai_item or {}
  raw_title = c["title"].split("|")[0].split("-")[0].strip()
  default_name = raw_title if len(raw_title) >= 3 else c["domain"]
  name = (ai_item.get("company") or default_name).strip()
  text = (c.get("site_summary") or c.get("snippet") or "").lower()

  if ai_item.get("what_they_make"):
    make = ai_item["what_they_make"].strip()
  elif "pressure vessel" in text or "skid" in text:
    make = "heavy pressure vessels, process skids, and welded structures"
  elif "structural" in text or "steel" in text:
    make = "heavy welded and machined steel structures"
  else:
    make = "heavy fabricated and machined industrial assemblies"

  quality = ai_item.get("quality_systems") or (
      "ISO / NDT / Inspection noted on site"
      if any(
          k in text for k in ["iso", "ndt", "3834", "1090", "asme", "inspection"]
      )
      else "Industrial fabrication quality checks (verify customer QAP)"
  )
  score = int(ai_item.get("fit_score") or compute_master_score(c))
  ev_links = c.get("evidence_urls") or [c["url"]]
  has_export = "Yes (mentioned on website)" if "export" in text else "Unknown"
  has_cnc = (
      "Yes (CNC/VMC/HMC/machining noted)"
      if any(
          k in text
          for k in ["cnc", "vmc", "hmc", "machining", "boring", "milling"]
      )
      else "Unknown"
  )
  rfq_rating = (
      "High"
      if any(
          k in text
          for k in [
              "custom",
              "drawing",
              "heavy fabrication",
              "oem",
              "structural",
              "skid",
          ]
      )
      else "Medium"
  )
  contact_email = (ai_item.get("contact_email") or "").strip()
  if "@" not in contact_email and c.get("emails"):
    contact_email = c["emails"][0]

  fin_intel = ai_item.get("financial_intelligence") or {}
  mfg_cap = ai_item.get("manufacturing_capability") or {}
  rfq_opp = ai_item.get("rfq_opportunity") or {}
  res_qual = ai_item.get("research_quality") or {}

  return {
      "company": name,
      "city_state": ai_item.get("city_state") or "India",
      "what_they_make": make,
      "part_weight_profile": ai_item.get("part_weight_profile")
      or "ESTIMATE: Medium-to-heavy welded/machined parts (50 kg – 1,000+ kg)",
      "quality_systems": quality,
      "financial_intelligence": {
          "annual_turnover": fin_intel.get("annual_turnover", "Unknown"),
          "financial_year": fin_intel.get("financial_year", "Unknown"),
          "financial_status": fin_intel.get("financial_status", "Unknown"),
          "employee_count": fin_intel.get("employee_count", "Unknown"),
          "estimated_company_size": fin_intel.get(
              "estimated_company_size",
              "ESTIMATE: Mid-sized private manufacturer (20–150 employees)",
          ),
          "manufacturing_locations": fin_intel.get(
              "manufacturing_locations",
              ai_item.get("city_state") or "India (see website)",
          ),
          "export_presence": fin_intel.get("export_presence", has_export),
          "parent_company": fin_intel.get(
              "parent_company", "Independent / Unknown"
          ),
      },
      "manufacturing_capability": {
          "max_component_size": mfg_cap.get(
              "max_component_size", "Unknown (verify crane/bed capacity)"
          ),
          "heavy_fabrication_capability": mfg_cap.get(
              "heavy_fabrication_capability",
              "Yes — welded/fabricated structures",
          ),
          "large_part_machining_capability": mfg_cap.get(
              "large_part_machining_capability", has_cnc
          ),
          "cnc_machining_capability": mfg_cap.get(
              "cnc_machining_capability", has_cnc
          ),
          "materials_processed": mfg_cap.get(
              "materials_processed", "Structural / carbon / alloy steel"
          ),
          "industries_served": mfg_cap.get(
              "industries_served",
              "Heavy engineering, industrial equipment, infrastructure",
          ),
          "oem_export_customers": mfg_cap.get(
              "oem_export_customers", "Industrial / OEM supply chain"
          ),
          "capability_evidence_links": mfg_cap.get("capability_evidence_links")
          or ev_links[:3],
      },
      "rfq_opportunity": {
          "rating": rfq_opp.get("rating") or rfq_rating,
          "evidence": rfq_opp.get("evidence")
          or (
              "Drawing-based fabrication/machining requires weight, steel"
              " grade, and rate costing."
          ),
      },
      "research_quality": {
          "verified_manufacturer_status": res_qual.get(
              "verified_manufacturer_status", "Verified via live website"
          ),
          "official_website": res_qual.get("official_website") or c["url"],
          "manufacturing_evidence": res_qual.get("manufacturing_evidence")
          or ev_links[0],
          "contact_source": res_qual.get("contact_source")
          or (
              f"Scraped website ({contact_email})"
              if c.get("email_source_type") == "scraped"
              else f"Domain contact ({contact_email})"
          ),
          "financial_verification_status": res_qual.get(
              "financial_verification_status", "Unknown"
          ),
          "duplicate_check": (
              "Passed (checked seen log & Gmail)"
              if gmail_ok
              else "Partial (seen log checked)"
          ),
          "research_confidence": res_qual.get("research_confidence")
          or ("High" if c.get("email_source_type") == "scraped" else "Medium"),
      },
      "website_link": c["url"],
      "proof_link": ai_item.get("proof_link") or ev_links[0],
      "buying_trigger": f"RFQ Opportunity: {rfq_opp.get('rating') or rfq_rating} | {quality}",
      "trigger_link": ai_item.get("trigger_link") or ev_links[0],
      "website_gap": ai_item.get("website_gap")
      or (
          "Multi-part fabrication drawings require weight, grade & rate"
          " costing sheet"
      ),
      "fit_score": score,
      "fit_reason": ai_item.get("fit_reason")
      or f"New fresh prospect ({score}/100): Heavy fabrication / engineering fit",
      "history_check": "NEW" if gmail_ok else "PARTIAL CHECK",
      "contact_email": contact_email,
      "contact_whatsapp": (
          ai_item.get("contact_whatsapp")
          or (c["phones"][0] if c.get("phones") else "")
      ),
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

GOAL: Return up to {TARGET_COUNT} fresh, non-duplicate companies from the provided candidates (aim for {TARGET_COUNT} whenever enough valid candidates exist).
Do NOT reject a valid heavy fabrication / structural / engineering / machining manufacturer just because turnover or machine size is not on their website—mark unknown fields as "Unknown".

REFERENCE CUSTOMER BENCHMARK:
- Allmarc Industries Pvt Ltd (Ahmedabad, Gujarat): heavy welded & machined steel structures for heavy-equipment OEM supply chains.

DISQUALIFIERS (STRICTLY REJECT):
- Directories, job portals, social media, plastic mould makers, pure traders/resellers, or companies in: {banned_list[-120:]}.

STRICT EVIDENCE & NO-FABRICATION RULES:
- Use ONLY publicly available evidence from the candidate's scraped pages and snippet.
- NEVER invent turnover, employee numbers, or email addresses. If turnover is not in the scraped evidence, set `annual_turnover`: "Unknown", `financial_year`: "Unknown", `financial_status`: "Unknown".
- Provide real `capability_evidence_links` from the candidate's `evidence_urls`.
- Rate `rfq_opportunity.rating` as "High", "Medium", "Low", or "Unknown" with concrete evidence.
- Score 0–100 and include up to {TARGET_COUNT} best matches (rank highest first).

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
        "verified_manufacturer_status": "Verified via live website",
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
  return {
      "companies": [
          candidate_to_company_obj(c, gmail_ok) for c in candidates[:TARGET_COUNT]
      ],
      "top_3_summary": ", ".join(
          candidate_to_company_obj(c, gmail_ok)["company"]
          for c in candidates[:3]
      )
      or "None",
      "new_notes": ["Fallback BI qualification used to target 15 fresh prospects"],
      "suggested_query": "",
  }


def send_telegram_digest(companies, today_str):
  if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID or not companies:
    return
  lines = [f"🚀 *Orvexa Heavy-Fab BI Prospects ({today_str})*\n"]
  for idx, c in enumerate(companies[:15], start=1):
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
  used_domains = set()

  def add_company_entry(entry_obj, domain_key, cand_ref=None):
    if len(final_companies) >= TARGET_COUNT:
      return
    if not domain_key or domain_key in full_banned or domain_key in used_domains:
      return

    name = (entry_obj.get("company") or "").strip()
    if not name:
      return

    make = (
        entry_obj.get("what_they_make")
        or "heavy welded and machined steel structures"
    ).strip()
    email_addr = (entry_obj.get("contact_email") or "").strip()
    if "@" not in email_addr and cand_ref and cand_ref.get("emails"):
      email_addr = cand_ref["emails"][0]
    if "@" not in email_addr:
      email_addr = f"info@{domain_key}"

    wa_num = (entry_obj.get("contact_whatsapp") or "").strip()
    if not wa_num and cand_ref and cand_ref.get("phones"):
      wa_num = cand_ref["phones"][0]

    used_domains.add(domain_key)
    seen.add(domain_key)
    full_banned.add(domain_key)
    idx = len(final_companies) + 1

    msgs = build_outreach_messages(name, make)
    enriched = dict(entry_obj)
    enriched.update({
        "index": idx,
        "company": name,
        "what_they_make": make,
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
    })
    final_companies.append(enriched)
    pending_queue.append({
        "index": idx,
        "company": name,
        "contact_email": email_addr,
        "email_subject": msgs["email_subject"],
        "email_body": msgs["email_body"],
        "sent": False,
    })

  # 1) Add AI-qualified fresh companies first
  for c in raw_companies:
    site = (c.get("website_link") or "").strip()
    domain = (
        urlparse(site).netloc.lower().replace("www.", "")
        if site.startswith("http")
        else ""
    )
    if not domain:
      cname = (c.get("company") or "").strip().lower()
      for d, cand in candidate_by_domain.items():
        if cname and cname in cand.get("title", "").lower():
          domain = d
          break
    if not domain:
      domain = (c.get("company") or "").strip().lower().replace(" ", "")
    add_company_entry(c, domain, candidate_by_domain.get(domain))

  # 2) Top up from remaining fresh scraped candidates so we reach up to 15 new companies
  for cand in sorted(
      candidates, key=compute_master_score, reverse=True
  ):
    if len(final_companies) >= TARGET_COUNT:
      break
    d = cand["domain"]
    if d not in full_banned and d not in used_domains:
      built = candidate_to_company_obj(cand, gmail_ok)
      add_company_entry(built, d, cand)

  for note in result.get("new_notes", []):
    if note and note not in learnings["notes"]:
      learnings["notes"].append(note)
  sq = (result.get("suggested_query") or "").strip()
  if sq and sq not in learnings["best_queries"]:
    learnings["best_queries"].append(sq)
  learnings["notes"] = learnings["notes"][-40:]
  learnings["best_queries"] = learnings["best_queries"][-15:]

  top3_summary = result.get("top_3_summary") or (
      ", ".join(x["company"] for x in final_companies[:3]) or "None"
  )

  today_str = datetime.now().strftime("%Y-%m-%d %H:%M IST")
  save_json(SEEN_FILE, sorted(list(seen)))
  save_json(LEARNINGS_FILE, learnings)
  save_json(PENDING_FILE, pending_queue)
  save_json(
      OUT_FILE,
      {
          "updated_at": today_str,
          "top_3_summary": top3_summary,
          "source_check": result.get(
              "source_check",
              f"Checked: history log, {'Gmail (read-only)' if gmail_ok else 'Gmail unavailable'}; {len(final_companies)} fresh prospects",
          ),
          "companies": final_companies,
      },
  )

  send_telegram_digest(final_companies, today_str)
  print(
      f"Saved {len(final_companies)} fresh heavy-fab BI prospects at"
      f" {today_str}"
  )


if __name__ == "__main__":
  main()
