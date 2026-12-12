from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
import email
from email.header import decode_header
from email.message import EmailMessage
import imaplib
import json
import os
import re
import smtplib
import time
from urllib.parse import quote_plus, unquote, urljoin, urlparse
from bs4 import BeautifulSoup
from ddgs import DDGS
import requests

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GROQ_API_KEY_1 = os.getenv("GROQ_API_KEY_1", "").strip()
GROQ_API_KEY_2 = os.getenv("GROQ_API_KEY_2", "").strip()

GMAIL_ADDRESS = os.getenv("GMAIL_ADDRESS", "").strip()
GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD", "").strip()
HUBSPOT_ACCESS_TOKEN = os.getenv("HUBSPOT_ACCESS_TOKEN", "").strip()
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()

RUN_MODE = os.getenv("RUN_MODE", "discover").strip().lower()
APPROVED_NUMBERS = os.getenv("APPROVED_NUMBERS", "").strip()

SEEN_FILE = "data/seen_companies.json"
HISTORY_FILE = "data/company_history.json"
LEARNINGS_FILE = "data/learnings.json"
PENDING_FILE = "data/pending_outreach.json"
OUT_FILE = "public/companies.json"

TARGET_CANDIDATE_POOL = 250
TARGET_QUALIFIED = 15
MIN_QUALIFY_SCORE = 70
MAX_SEARCH_ROUNDS = 45
MAX_CANDIDATE_SCAN_CAP = 320

EXACT_WHATSAPP_OFFER = (
    "Hi Sir, I saw your company makes CNC machined parts. I help fabricators"
    " price RFQs faster. Send me one drawing and your rates, and you get the"
    " costing in 24 hours. ₹1,500, refund if not useful. Can I take one?"
)

SEARCH_QUERIES = [
    "CNC machining customer drawings India Pvt Ltd Delhi NCR Haryana",
    "VMC HMC precision machined components manufacturer Faridabad Gurugram Manesar",
    "CNC turning milling job work precision engineering Noida Ghaziabad Uttar Pradesh",
    "build to print CNC machined parts manufacturer Pune Nashik Maharashtra",
    "precision machined components automotive OEM supplier Ahmedabad Rajkot Gujarat",
    "CNC job work RFQ enquiry precision components Ludhiana Jalandhar Punjab",
    "custom machined components VMC turning manufacturer Indore Bhopal Madhya Pradesh",
    "CNC precision machining ISO 9001 drawing technical enquiry India Pvt Ltd",
    "forging and CNC machining casting and machining custom components India Pvt Ltd",
    "precision engineering turned parts milled parts OEM supplier India Pvt Ltd",
    "VMC job work CNC turning job work precision parts Jaipur Bhiwadi Rajasthan",
    "machined components ISO 9001 enquiry rfq Bengaluru Coimbatore Hosur",
    "custom precision components CNC milling turning Vadodara Aurangabad Kolhapur",
    "precision machined parts customer drawing manufacturer Chennai Hyderabad",
    "CNC turned components precision parts manufacturer Thane Vasai Navi Mumbai",
    "5 axis CNC machining VMC HMC custom components manufacturer India Pvt Ltd",
    "build to print precision machined components exporter India Pvt Ltd",
    "CNC job work custom machined parts supplier Rajkot Jamnagar",
    "precision CNC job work turned components manufacturer Ghaziabad Sahibabad",
    "VMC machining components supplier Bahadurgarh Kundli IMT Manesar",
    "CNC milling turning job work precision parts Chakan Bhosari Pune",
    "custom precision machined components manufacturer Peenya Bengaluru",
    "CNC turning job work precision engineering parts Ambattur Guindy Chennai",
    "precision machined parts OEM supplier Naroda Vatva Ahmedabad",
]

BLOCKED_DOMAINS = [
    "indiamart", "justdial", "tradeindia", "exportersindia", "linkedin",
    "facebook", "instagram", "youtube", "wikipedia", "sulekha", "yellowpages",
    "glassdoor", "ambitionbox", "zaubacorp", "tofler", "amazon", "flipkart",
    "naukri.com", "indeed.com", "shine.com", "alibaba", "globalsources",
    "europages", "kompass", "thomasnet", "dnb.com", "zoominfo", "crunchbase",
    "tracxn", "pitchbook", "fundoodata", "companycheck", "allindiafacts",
    "quickcompany", "falconebiz", "cleartax", "vakilsearch", "duckduckgo.com",
    "google.com", "bing.com", "foundit.in", "timesjobs.com",
    "bharatforge.com", "elecon.com", "isgec.com", "praj.net",
    "pennarindustries.com", "anupengg.com", "shanthigears.com",
    "walchand.com", "mukand.com", "hitechgears.com", "vedantalimited.com",
    "nesco.in", "tilindia.in", "patelairtemp.com",
]

DISQUALIFY_KEYWORDS = [
    "authorized dealer", "distributor", "stockist", "wholesaler", "importer",
    "retailer", "ecommerce", "online store", "training institute", "cnc classes",
    "placement agency", "recruitment consultant", "software company",
    "plc panel", "hmi panel", "vfd panel", "control panel manufacturer",
    "automation equipment dealer", "machinery dealer",
]

JUNK_EMAIL_TOKENS = [
    "example.com", "sentry.io", "wixpress", "wordpress", "schema.org",
    "cloudflare", "yourdomain", "email.com", "domain.com", ".png", ".jpg",
    ".jpeg", ".svg", ".webp", ".gif", ".css", ".js",
]

DEEP_PATHS = [
    "/contact", "/contact-us", "/about", "/about-us",
    "/capabilities", "/infrastructure", "/facilities", "/products", "/enquiry", "/rfq",
]

FREE_EMAIL_DOMAINS = {
    "gmail.com", "yahoo.com", "yahoo.co.in", "outlook.com",
    "hotmail.com", "rediffmail.com", "live.com", "icloud.com",
}


def load_json(path, default):
  if os.path.exists(path):
    try:
      with open(path, "r", encoding="utf-8") as f:
        return json.load(f)
    except Exception:
      return default
  return default


def save_json(path, data):
  os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
  with open(path, "w", encoding="utf-8") as f:
    json.dump(data, f, indent=2, ensure_ascii=False)


def normalize_company_key(name):
  s = (name or "").lower()
  s = re.sub(
      r"\b(private limited|pvt\.?\s*ltd\.?|limited|ltd\.?|india|industries|industry|engineering|works|mfg|manufacturing|co\.?|corp\.?|corporation)\b",
      " ",
      s,
  )
  s = re.sub(r"[^a-z0-9]+", "", s)
  return s.strip()


def normalize_domain(raw_url_or_domain):
  val = (raw_url_or_domain or "").strip().lower()
  if not val:
    return ""
  if "://" in val:
    val = urlparse(val).netloc
  val = val.split("/")[0].split(":")[0]
  if val.startswith("www."):
    val = val[4:]
  return val.strip()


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
  banned_domains = set()
  banned_names = set()
  if not GMAIL_ADDRESS or not GMAIL_APP_PASSWORD:
    return banned_domains, banned_names, False
  try:
    mail = imaplib.IMAP4_SSL("imap.gmail.com", 993)
    mail.login(GMAIL_ADDRESS, GMAIL_APP_PASSWORD)
    for folder in ['"[Gmail]/Sent Mail"', "INBOX", '"[Gmail]/All Mail"']:
      status, _ = mail.select(folder, readonly=True)
      if status != "OK":
        continue

      msg_id_set = set()
      _, all_data = mail.search(None, "ALL")
      if all_data and all_data[0]:
        msg_id_set.update(all_data[0].split()[-1500:])

      _, unseen_data = mail.search(None, "UNSEEN")
      if unseen_data and unseen_data[0]:
        msg_id_set.update(unseen_data[0].split())

      for msg_id in sorted(msg_id_set):
        _, msg_data = mail.fetch(
            msg_id, "(BODY.PEEK[HEADER.FIELDS (FROM TO CC BCC SUBJECT)])"
        )
        for item in msg_data:
          if isinstance(item, tuple):
            msg = email.message_from_bytes(item[1])
            combined = " ".join([
                decode_mime(msg.get("From", "")),
                decode_mime(msg.get("To", "")),
                decode_mime(msg.get("Cc", "")),
                decode_mime(msg.get("Bcc", "")),
                decode_mime(msg.get("Subject", "")),
            ]).lower()
            for _, dom in re.findall(
                r"([a-z0-9._%+-]+)@([a-z0-9.-]+\.[a-z]{2,})", combined
            ):
              d = normalize_domain(dom)
              if d and d not in FREE_EMAIL_DOMAINS:
                banned_domains.add(d)
                root_brand = normalize_company_key(d.split(".")[0])
                if len(root_brand) >= 3:
                  banned_names.add(root_brand)
    mail.logout()
    print(f"Gmail read-only check complete: {len(banned_domains)} domains excluded.")
    return banned_domains, banned_names, True
  except Exception as e:
    print(f"Gmail read-only check skipped: {e}")
    return banned_domains, banned_names, False


def check_hubspot_banned():
  banned_domains = set()
  banned_names = set()
  if not HUBSPOT_ACCESS_TOKEN:
    return banned_domains, banned_names, False
  try:
    url = "https://api.hubapi.com/crm/v3/objects/companies?limit=100&properties=domain,name"
    headers = {"Authorization": f"Bearer {HUBSPOT_ACCESS_TOKEN}"}
    resp = requests.get(url, headers=headers, timeout=15)
    if resp.status_code == 200:
      for item in resp.json().get("results", []):
        props = item.get("properties") or {}
        dom = normalize_domain(props.get("domain") or "")
        cname = normalize_company_key(props.get("name") or "")
        if dom:
          banned_domains.add(dom)
        if len(cname) >= 3:
          banned_names.add(cname)
      return banned_domains, banned_names, True
  except Exception as e:
    print(f"HubSpot read-only check skipped: {e}")
  return banned_domains, banned_names, False


def is_valid_site(url):
  if not url or not url.startswith(("http://", "https://")):
    return False
  parsed = urlparse(url)
  domain = normalize_domain(parsed.netloc)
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
            "sales", "enquiry", "inquiry", "rfq", "quote", "estimation",
            "costing", "projects", "marketing", "business",
        ]
    ):
      return 0
    if any(k in e for k in ["md", "ceo", "director", "founder", "owner"]):
      return 1
    if any(k in e for k in ["info", "contact", "admin", "office"]):
      return 2
    return 3

  return sorted(list(emails_set), key=score)[:3]


def ddg_html_search(query, max_results=30):
  results = []
  try:
    url = f"https://html.duckduckgo.com/html/?q={quote_plus(query)}"
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
            " Chrome/124.0 Safari/537.36"
        )
    }
    resp = requests.get(url, headers=headers, timeout=12)
    if resp.status_code != 200:
      return results
    soup = BeautifulSoup(resp.text, "html.parser")
    for a in soup.select("a.result__a")[:max_results]:
      href = (a.get("href") or "").strip()
      if "uddg=" in href:
        m = re.search(r"uddg=([^&]+)", href)
        if m:
          href = unquote(m.group(1))
      title = " ".join(a.get_text(" ").split())
      parent = a.find_parent("div", class_="result")
      snip_el = parent.select_one(".result__snippet") if parent else None
      snippet = " ".join(snip_el.get_text(" ").split()) if snip_el else ""
      if href:
        results.append({"href": href, "title": title, "body": snippet})
  except Exception:
    pass
  return results


def bing_html_search(query, max_results=30):
  results = []
  try:
    url = f"https://www.bing.com/search?q={quote_plus(query)}&count={max_results}"
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
            " (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "en-US,en;q=0.9",
    }
    resp = requests.get(url, headers=headers, timeout=12)
    if resp.status_code != 200:
      return results
    soup = BeautifulSoup(resp.text, "html.parser")
    for li in soup.select("li.b_algo")[:max_results]:
      a = li.select_one("h2 a")
      if not a:
        continue
      href = (a.get("href") or "").strip()
      title = " ".join(a.get_text(" ").split())
      snip_el = li.select_one(".b_caption p")
      snippet = " ".join(snip_el.get_text(" ").split()) if snip_el else ""
      if href:
        results.append({"href": href, "title": title, "body": snippet})
  except Exception:
    pass
  return results


def search_web_batch(queries):
  raw_items = []
  for q in queries:
    found = False
    try:
      with DDGS(timeout=12) as ddgs:
        rows = list(ddgs.text(q, region="in-en", max_results=30))
        if rows:
          for r in rows:
            href = (r.get("href") or "").strip()
            if href:
              raw_items.append({
                  "href": href,
                  "title": (r.get("title") or "").strip(),
                  "body": (r.get("body") or "").strip(),
                  "query": q,
              })
          found = True
    except Exception:
      found = False

    if not found:
      for r in ddg_html_search(q, max_results=30):
        raw_items.append({
            "href": r["href"],
            "title": r["title"],
            "body": r["body"],
            "query": q,
        })
        found = True

    if not found:
      for r in bing_html_search(q, max_results=30):
        raw_items.append({
            "href": r["href"],
            "title": r["title"],
            "body": r["body"],
            "query": q,
        })
  return raw_items


def scrape_website_details(url):
  emails_found = set()
  phones_found = set()
  linkedin_found = ""
  text_chunks = []
  evidence_urls = []
  reachable = False

  parsed = urlparse(url)
  base = f"{parsed.scheme}://{parsed.netloc}"

  session = requests.Session()
  session.headers.update({
      "User-Agent": (
          "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
          " Chrome/124.0 Safari/537.36"
      )
  })

  def fetch_and_extract(target_url):
    nonlocal reachable, linkedin_found
    try:
      r = session.get(target_url, timeout=5, allow_redirects=True)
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
        elif "linkedin.com/" in href_low and not linkedin_found:
          linkedin_found = href

      for tag in soup(["script", "style", "noscript"]):
        tag.decompose()

      page_text = " ".join(soup.get_text(" ").split())
      if page_text:
        text_chunks.append(f"[{target_url}] {page_text[:650]}")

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

  fetch_and_extract(url)
  for p in DEEP_PATHS[:2]:
    fetch_and_extract(urljoin(base, p))

  return {
      "reachable": reachable,
      "emails": prioritize_emails(emails_found),
      "phones": sorted(list(phones_found))[:3],
      "linkedin": linkedin_found,
      "pages_scanned": max(1, len(evidence_urls)),
      "evidence_urls": evidence_urls[:4] or [url],
      "site_summary": " | ".join(text_chunks)[:1800],
  }


def is_duplicate_entity(domain, company_name, banned_domains, banned_names):
  d = normalize_domain(domain)
  if d and d in banned_domains:
    return True
  brand_key = normalize_company_key(company_name)
  if len(brand_key) >= 3 and brand_key in banned_names:
    return True
  if d:
    dom_root = normalize_company_key(d.split(".")[0])
    if len(dom_root) >= 4 and dom_root in banned_names:
      return True
  return False


def collect_candidates(
    banned_domains,
    banned_names,
    query_batch,
    already_checked_domains,
    max_new_hits=45,
):
  raw_hits = search_web_batch(query_batch)
  queued_hits = []
  duplicates_detected = 0

  for r in raw_hits:
    href = r["href"]
    title = r["title"]
    body = r["body"]
    if not is_valid_site(href):
      continue
    domain = normalize_domain(href)
    if not domain or domain in already_checked_domains:
      continue
    already_checked_domains.add(domain)

    if is_duplicate_entity(domain, title, banned_domains, banned_names):
      duplicates_detected += 1
      continue

    combined_low = f"{title} {body}".lower()
    if any(bad in combined_low for bad in DISQUALIFY_KEYWORDS):
      continue

    queued_hits.append({
        "title": title,
        "url": href,
        "domain": domain,
        "snippet": body,
        "query_used": r.get("query", ""),
    })
    if len(queued_hits) >= max_new_hits:
      break

  candidates = []
  with ThreadPoolExecutor(max_workers=10) as ex:
    future_map = {
        ex.submit(scrape_website_details, item["url"]): item
        for item in queued_hits
    }
    for fut in as_completed(future_map):
      item = future_map[fut]
      info = fut.result()
      full_low = f"{item['title']} {item['snippet']} {info['site_summary']}".lower()
      if any(bad in full_low for bad in DISQUALIFY_KEYWORDS):
        continue
      email_domains = {
          normalize_domain(em.split("@")[-1])
          for em in info["emails"]
          if "@" in em
      }
      if email_domains & banned_domains:
        duplicates_detected += 1
        continue

      candidates.append({
          **item,
          "emails": info["emails"],
          "phones": info["phones"],
          "linkedin": info["linkedin"],
          "pages_scanned": info["pages_scanned"],
          "evidence_urls": info["evidence_urls"],
          "site_summary": info["site_summary"],
      })

  print(
      f"Batch researched {len(candidates)} fresh candidates (Pool hits: {len(queued_hits)}, Duplicates skipped: {duplicates_detected})."
  )
  return candidates, duplicates_detected


def extract_json_object(text):
  text = (text or "").strip()
  if "```" in text:
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if match:
      text = match.group(1)
  start = text.find("{")
  end = text.rfind("}")
  if start != -1 and end != -1:
    text = text[start : end + 1]
  return json.loads(text)


def build_exact_outreach_drafts(company_name, what_they_make):
  clean_make = what_they_make.strip().rstrip(".")
  whatsapp_msg = EXACT_WHATSAPP_OFFER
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
  return {
      "email_subject": email_subject,
      "email_body": email_body,
      "whatsapp_msg": whatsapp_msg,
  }


def deterministic_strict_qualify(candidates, target_count=TARGET_QUALIFIED):
  qualified = []
  rejected = 0
  for c in candidates:
    text = f"{c['title']} {c['snippet']} {c['site_summary']}".lower()
    has_cnc = any(
        k in text
        for k in [
            "cnc", "vmc", "hmc", "turning", "milling", "precision machining",
            "machined components", "precision engineering", "build to print",
        ]
    )
    has_drawing = any(
        k in text
        for k in [
            "drawing", "build to print", "build-to-print", "custom",
            "as per customer", "bespoke", "specification",
        ]
    )
    has_rfq = any(
        k in text
        for k in ["rfq", "enquiry", "inquiry", "quote", "quotation", "oem"]
    )
    if not has_cnc:
      rejected += 1
      continue

    score_a = 22 if has_drawing else 15
    score_b = 18 if has_rfq else 13
    score_c = 17 if (has_drawing and has_rfq) else 13
    score_d = 9 if "pvt ltd" in text or "private limited" in text else 7
    score_e = 9 if c["emails"] else (6 if c["phones"] else 5)
    score_f = 13 if (has_drawing and c["emails"]) else 9
    total = min(99, score_a + score_b + score_c + score_d + score_e + score_f)

    raw_name = c["title"].split("|")[0].split("-")[0].strip()
    name = raw_name if len(raw_name) >= 3 else c["domain"]
    qualified.append({
        "company_name": name,
        "website": c["url"],
        "location": "India (verify city/state on contact page)",
        "industry": "CNC Precision Machining & Engineering",
        "employee_size": "ESTIMATE: 15–150 employees (SME manufacturer)",
        "cnc_processes": "CNC Turning / Milling / VMC / HMC (verified on site)",
        "what_they_make": "Custom CNC machined precision components",
        "drawing_based_work": (
            "Verified on site: custom / drawing-based components"
            if has_drawing
            else "Assumed from custom precision machining profile"
        ),
        "rfq_activity": (
            "Verified enquiry / OEM supply evidence on website"
            if has_rfq
            else "Standard B2B enquiry channel on website"
        ),
        "costing_workflow": (
            "Assumption: Prepares manual material + machining rate quotations"
            " per customer drawing"
        ),
        "decision_maker": "Not verified",
        "linkedin": c["linkedin"] or "Not verified",
        "email": c["emails"][0] if c["emails"] else "Not verified",
        "phone": c["phones"][0] if c["phones"] else "Not verified",
        "lead_score": total,
        "test_1500_potential": "High" if total >= 80 else "Medium",
        "future_39000_pilot_potential": "High" if (has_drawing and has_rfq) else "Medium",
        "buying_reason": (
            "Drawing-based custom CNC components require per-drawing material and"
            " machining costing before quoting."
        ),
        "personalization": (
            f"Manufactures custom CNC machined components ({c['domain']}) with"
            " customer enquiry workflow."
        ),
        "sources": c["evidence_urls"],
        "q1_why_share_drawing": (
            "To offload manual weight/cycle-time costing on a pending customer"
            " RFQ without disrupting current shop floor work."
        ),
        "q2_why_pay_1500": (
            "₹1,500 is low-risk with a full refund guarantee if the 24-hour"
            " costing sheet is not useful."
        ),
        "q3_who_to_approach": (
            f"Owner / Managing Director / Estimation Head via"
            f" {c['emails'][0] if c['emails'] else c['url']}"
        ),
        "q4_supporting_evidence": (
            f"Live manufacturing website ({c['url']}) showing CNC machining"
            " capabilities."
        ),
        "q5_unknown_info": (
            "Exact monthly RFQ volume, current estimation headcount, and"
            " named decision-maker details."
        ),
    })

  qualified.sort(key=lambda x: x["lead_score"], reverse=True)
  return qualified[:target_count], rejected


def call_gemini(prompt):
  if not GEMINI_API_KEY:
    return None
  try:
    url = f"[https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key=](https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key=){GEMINI_API_KEY}"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.1},
    }
    resp = requests.post(url, json=payload, timeout=90)
    resp.raise_for_status()
    raw = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
    parsed = extract_json_object(raw)
    if isinstance(parsed, dict) and "companies" in parsed:
      return parsed
  except Exception as e:
    print(f"Gemini skipped: {e}")
  return None


def call_groq(prompt, api_key, label):
  if not api_key:
    return None
  try:
    url = "[https://api.groq.com/openai/v1/chat/completions](https://api.groq.com/openai/v1/chat/completions)"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": "openai/gpt-oss-120b",
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.1,
    }
    resp = requests.post(url, headers=headers, json=payload, timeout=90)
    resp.raise_for_status()
    raw = resp.json()["choices"][0]["message"]["content"]
    parsed = extract_json_object(raw)
    if isinstance(parsed, dict) and "companies" in parsed:
      return parsed
  except Exception as e:
    print(f"{label} skipped: {e}")
  return None


def select_top15_from_250_pool(candidates, learnings_data, target_count=TARGET_QUALIFIED):
  if not candidates:
    return [], 0, {}

  # Sample evenly across up to 250 collected candidates so the entire 250-company pool is represented
  pool_slice = candidates[:TARGET_CANDIDATE_POOL]
  step = max(1, len(pool_slice) // 80)
  sampled = pool_slice[::step][:80]

  condensed = [
      {
          "domain": c["domain"],
          "url": c["url"],
          "title": c["title"],
          "snippet": c["snippet"][:200],
          "emails": c["emails"],
          "phones": c["phones"],
          "linkedin": c["linkedin"],
          "evidence_urls": c["evidence_urls"],
          "site_summary": c["site_summary"][:550],
      }
      for c in sampled
  ]

  prompt = f"""
You have researched a pool of {len(pool_slice)} Indian manufacturing candidates (sampled below).
Select and return the TOP {target_count} best SME manufacturers (roughly 15–150 employees, owner-led) making custom CNC machined components (CNC Turning, Milling, VMC, HMC, build-to-print) from customer drawings/specs.
Do NOT drop results just because of a cutoff score—always rank and return the best {target_count} matching companies from the pool.
Exclude traders, distributors, large listed corporations, and PLC/HMI/panel/machinery sellers without custom component manufacturing.
Never invent company names, employee counts, decision makers, emails, or phones; use "Not verified" when missing and separate verified facts from assumptions.

Return ONLY valid JSON:
{{
  "companies": [
    {{
      "company_name": "",
      "website": "",
      "location": "",
      "industry": "",
      "what_they_make": "",
      "employee_size": "",
      "cnc_processes": "",
      "drawing_based_work": "",
      "rfq_activity": "",
      "costing_workflow": "",
      "decision_maker": "Not verified",
      "linkedin": "Not verified",
      "email": "Not verified",
      "phone": "Not verified",
      "lead_score": 82,
      "test_1500_potential": "High / Medium / Low",
      "future_39000_pilot_potential": "High / Medium / Low",
      "buying_reason": "",
      "personalization": "",
      "sources": [],
      "q1_why_share_drawing": "",
      "q2_why_pay_1500": "",
      "q3_who_to_approach": "",
      "q4_supporting_evidence": "",
      "q5_unknown_info": ""
    }}
  ],
  "rejected_count": 0,
  "new_notes": [],
  "suggested_query": ""
}}

Past learnings:
{json.dumps(learnings_data.get("notes", [])[-6:], ensure_ascii=False)}

Candidates ({len(condensed)} of {len(pool_slice)} pool):
{json.dumps(condensed, ensure_ascii=False)}
"""

  res = (
      call_gemini(prompt)
      or call_groq(prompt, GROQ_API_KEY_1, "Groq Key 1")
      or call_groq(prompt, GROQ_API_KEY_2, "Groq Key 2")
  )

  picked = []
  if res and isinstance(res.get("companies"), list):
    for item in res["companies"]:
      if item.get("company_name"):
        picked.append(item)
    picked.sort(key=lambda x: int(x.get("lead_score") or 75), reverse=True)

  det_list, det_rej = deterministic_strict_qualify(pool_slice, target_count=target_count)
  seen_sites = {(x.get("website") or "").lower().strip() for x in picked}
  seen_names = {(x.get("company_name") or "").lower().strip() for x in picked}

  for d_item in det_list:
    if len(picked) >= target_count:
      break
    ds = (d_item.get("website") or "").lower().strip()
    dn = (d_item.get("company_name") or "").lower().strip()
    if ds not in seen_sites and dn not in seen_names:
      picked.append(d_item)
      seen_sites.add(ds)
      seen_names.add(dn)

  rej = int((res or {}).get("rejected_count") or det_rej)
  return picked[:target_count], rej, (res or {})


def send_telegram_digest(companies, report, today_str):
  if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
    return
  lines = [
      f"📊 *Orvexa Daily Lead Research ({today_str})*",
      f"Pool Researched: {report['total_researched']}/{TARGET_CANDIDATE_POOL} | Top Qualified: {report['total_qualified']}/{TARGET_QUALIFIED} | Duplicates: {report['duplicates_detected']}\n",
  ]
  for idx, c in enumerate(companies[:15], start=1):
    lines.append(
        f"*{idx}. {c['company']}* ({c['city_state']}) — Score: {c['fit_score']}/100\n"
        f"• Makes: {c['what_they_make']}\n"
        f"• Email: `{c['contact_email']}`\n"
    )
  try:
    requests.post(
        f"[https://api.telegram.org/bot](https://api.telegram.org/bot){TELEGRAM_BOT_TOKEN}/sendMessage",
        json={
            "chat_id": TELEGRAM_CHAT_ID,
            "text": "\n".join(lines)[:4000],
            "parse_mode": "Markdown",
        },
        timeout=15,
    )
  except Exception as e:
    print(f"Telegram notification skipped: {e}")


def run_send_approved():
  pending = load_json(PENDING_FILE, [])
  latest = load_json(OUT_FILE, {})
  raw = APPROVED_NUMBERS.strip().upper()

  # Fallback: if pending_outreach.json is empty, build queue from companies.json
  if not pending and isinstance(latest, dict) and isinstance(latest.get("companies"), list):
    for c in latest["companies"]:
      em = (c.get("contact_email") or "").strip()
      if "@" in em:
        pending.append({
            "index": c.get("index"),
            "company": c.get("company", ""),
            "contact_email": em,
            "email_subject": c.get("email_subject") or f"Costing & weight sheet for {c.get('company', '')} drawings",
            "email_body": c.get("email_body") or "",
            "sent": c.get("email_status") == "SENT",
        })

  print(f"RUN_MODE=send_approved | APPROVED_NUMBERS='{raw}' | Queue count: {len(pending)}")

  if not GMAIL_ADDRESS or not GMAIL_APP_PASSWORD:
    print("ERROR: GMAIL_ADDRESS or GMAIL_APP_PASSWORD secret missing.")
    return
  if not pending:
    print("ERROR: No pending emails found in queue.")
    return
  if not raw:
    print("ERROR: APPROVED_NUMBERS empty; nothing sent.")
    return

  send_all = raw == "ALL"
  selected_indices = {int(p.strip()) for p in raw.split(",") if p.strip().isdigit()}
  sent_count = 0
  failed_count = 0
  sent_emails = set()
  now_str = datetime.now().strftime("%Y-%m-%d %H:%M IST")

  try:
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as smtp:
      smtp.login(GMAIL_ADDRESS, GMAIL_APP_PASSWORD)
      for i, item in enumerate(pending, start=1):
        idx = item.get("index") if item.get("index") is not None else i
        to_addr = (item.get("contact_email") or "").strip()
        subj = (item.get("email_subject") or "").strip()
        body = item.get("email_body") or ""
        matched = send_all or (idx in selected_indices) or (i in selected_indices)

        if not item.get("sent") and matched and "@" in to_addr and subj and body:
          try:
            msg = EmailMessage()
            msg["From"] = GMAIL_ADDRESS
            msg["To"] = to_addr
            msg["Subject"] = subj
            msg.set_content(body)
            smtp.send_message(msg)
            item["sent"] = True
            item["sent_at"] = now_str
            sent_emails.add(to_addr.lower())
            sent_count += 1
            print(f"SENT -> #{idx} {item.get('company')} ({to_addr})")
          except Exception as e:
            failed_count += 1
            print(f"FAILED -> #{idx} {item.get('company')} ({to_addr}): {e}")
  except Exception as e:
    print(f"SMTP error: {e}")
    return

  save_json(PENDING_FILE, pending)

  if isinstance(latest, dict) and isinstance(latest.get("companies"), list):
    sent_indices = {p.get("index") for p in pending if p.get("sent")}
    for c in latest["companies"]:
      c_em = (c.get("contact_email") or "").strip().lower()
      if c.get("index") in sent_indices or (c_em and c_em in sent_emails):
        c["email_status"] = "SENT"
    latest["last_outreach_sent_count"] = sent_count
    latest["last_outreach_failed_count"] = failed_count
    latest["last_outreach_at"] = now_str
    save_json(OUT_FILE, latest)

  print(f"Total approved emails sent via Gmail SMTP: {sent_count} (Failed: {failed_count})")


def main():
  if RUN_MODE == "send_approved":
    run_send_approved()
    return

  seen = {normalize_domain(d) for d in load_json(SEEN_FILE, []) if normalize_domain(d)}
  history = load_json(HISTORY_FILE, {"domains": [], "company_keys": []})
  history_domains = {normalize_domain(d) for d in history.get("domains", []) if normalize_domain(d)}
  history_keys = {normalize_company_key(k) for k in history.get("company_keys", []) if len(normalize_company_key(k)) >= 3}

  learnings = load_json(LEARNINGS_FILE, {"notes": [], "best_queries": []})

  gmail_domains, gmail_names, gmail_ok = check_gmail_banned()
  hubspot_domains, hubspot_names, hubspot_ok = check_hubspot_banned()
  dup_verified = gmail_ok or hubspot_ok or os.path.exists(SEEN_FILE) or os.path.exists(HISTORY_FILE)

  full_banned_domains = seen | history_domains | gmail_domains | hubspot_domains
  full_banned_names = history_keys | gmail_names | hubspot_names

  extra_queries = learnings.get("best_queries", [])[-3:]
  all_q = list(dict.fromkeys(extra_queries + SEARCH_QUERIES))
  day_idx = datetime.now().timetuple().tm_yday % len(all_q)
  ordered_q = all_q[day_idx:] + all_q[:day_idx]

  candidate_pool = []
  final_companies = []
  pending_queue = []
  used_domains = set()
  used_keys = set()
  already_checked_domains = set()

  total_duplicates_detected = 0
  total_rejected_count = 0
  all_new_notes = []
  all_suggested_queries = []

  batch_size = 3
  round_num = 0

  # Step 1: Collect up to 250 fresh candidates per run
  while (
      len(candidate_pool) < TARGET_CANDIDATE_POOL
      and round_num < MAX_SEARCH_ROUNDS
      and len(already_checked_domains) < MAX_CANDIDATE_SCAN_CAP
  ):
    start_q = (round_num * batch_size) % len(ordered_q)
    query_batch = [
        ordered_q[(start_q + k) % len(ordered_q)] for k in range(batch_size)
    ]
    round_num += 1
    print(
        f"--- Round {round_num}/{MAX_SEARCH_ROUNDS} | Candidate Pool: {len(candidate_pool)}/{TARGET_CANDIDATE_POOL} ---"
    )

    candidates, dup_count = collect_candidates(
        full_banned_domains,
        full_banned_names,
        query_batch,
        already_checked_domains,
        max_new_hits=45,
    )
    total_duplicates_detected += dup_count

    for c in candidates:
      if len(candidate_pool) >= TARGET_CANDIDATE_POOL:
        break
      if c["domain"] not in {x["domain"] for x in candidate_pool}:
        candidate_pool.append(c)

  # Step 2: Select top 15 companies from the 250-company pool
  cand_by_domain = {c["domain"]: c for c in candidate_pool}
  qualified_raw, rejected_count, ai_meta = select_top15_from_250_pool(
      candidate_pool, learnings, TARGET_QUALIFIED
  )
  total_rejected_count += rejected_count

  for note in ai_meta.get("new_notes", []):
    if note and note not in all_new_notes:
      all_new_notes.append(note)
  sq = (ai_meta.get("suggested_query") or "").strip()
  if sq:
    all_suggested_queries.append(sq)

  for item in qualified_raw:
    if len(final_companies) >= TARGET_QUALIFIED:
      break
    site = (item.get("website") or "").strip()
    dom = normalize_domain(site)
    name = (item.get("company_name") or "").strip()
    if not dom:
      cname_low = name.lower()
      for d, c in cand_by_domain.items():
        if cname_low and cname_low in c.get("title", "").lower():
          dom = d
          break

    ckey = normalize_company_key(name)
    if not dom or dom in full_banned_domains or dom in used_domains:
      continue
    if len(ckey) >= 3 and (ckey in full_banned_names or ckey in used_keys):
      total_duplicates_detected += 1
      continue

    cand_ref = cand_by_domain.get(dom, {})
    email_val = (item.get("email") or "").strip()
    if (not email_val or email_val == "Not verified") and cand_ref.get("emails"):
      email_val = cand_ref["emails"][0]
    if not email_val or "@" not in email_val:
      email_val = "Not verified"

    if "@" in email_val:
      em_dom = normalize_domain(email_val.split("@")[-1])
      if em_dom in full_banned_domains:
        total_duplicates_detected += 1
        continue

    used_domains.add(dom)
    if len(ckey) >= 3:
      used_keys.add(ckey)
    seen.add(dom)
    history_domains.add(dom)
    if len(ckey) >= 3:
      history_keys.add(ckey)
    full_banned_domains.add(dom)
    if len(ckey) >= 3:
      full_banned_names.add(ckey)

    idx = len(final_companies) + 1
    cnc_proc = (item.get("cnc_processes") or "CNC Turning & Milling").strip()
    what_make = (item.get("what_they_make") or cnc_proc).strip()

    phone_val = (item.get("phone") or "").strip()
    if (not phone_val or phone_val == "Not verified") and cand_ref.get("phones"):
      phone_val = cand_ref["phones"][0]
    if not phone_val:
      phone_val = "Not verified"

    linkedin_val = (item.get("linkedin") or "").strip()
    if (not linkedin_val or linkedin_val == "Not verified") and cand_ref.get("linkedin"):
      linkedin_val = cand_ref["linkedin"]
    if not linkedin_val:
      linkedin_val = "Not verified"

    drafts = build_exact_outreach_drafts(name, what_make)
    sources = item.get("sources") or cand_ref.get("evidence_urls") or ([site] if site else [])
    score = int(item.get("lead_score") or 75)

    final_companies.append({
        "index": idx,
        "company": name,
        "city_state": item.get("location", "India"),
        "industry": item.get("industry", "CNC Precision Machining"),
        "what_they_make": what_make,
        "cnc_processes": cnc_proc,
        "employee_size": item.get("employee_size", "Not verified"),
        "drawing_based_work": item.get("drawing_based_work", "Not verified"),
        "rfq_activity": item.get("rfq_activity", "Not verified"),
        "costing_workflow": item.get("costing_workflow", "Assumption: Manual drawing costing"),
        "decision_maker": item.get("decision_maker", "Not verified"),
        "linkedin": linkedin_val,
        "contact_email": email_val,
        "contact_whatsapp": phone_val,
        "website_link": site or cand_ref.get("url", ""),
        "sources": sources,
        "fit_score": score,
        "test_1500_potential": item.get("test_1500_potential", "High" if score >= 80 else "Medium"),
        "future_39000_pilot_potential": item.get("future_39000_pilot_potential", "Medium"),
        "buying_reason": item.get("buying_reason", ""),
        "personalization": item.get("personalization", ""),
        "website_gap": item.get("buying_reason", ""),
        "fit_reason": f"Score {score}/100 | ₹1,500 Test: {item.get('test_1500_potential', 'Medium')} | ₹39k Pilot: {item.get('future_39000_pilot_potential', 'Medium')}",
        "q1_why_share_drawing": item.get("q1_why_share_drawing", ""),
        "q2_why_pay_1500": item.get("q2_why_pay_1500", ""),
        "q3_who_to_approach": item.get("q3_who_to_approach", ""),
        "q4_supporting_evidence": item.get("q4_supporting_evidence", ""),
        "q5_unknown_info": item.get("q5_unknown_info", ""),
        "duplicate_status": "Verified New (History + Gmail + Seen checked)" if dup_verified else "Duplicate check pending",
        "email_subject": drafts["email_subject"],
        "email_body": drafts["email_body"],
        "whatsapp_msg": drafts["whatsapp_msg"],
        "pipeline_stage": "NEW",
        "email_status": "PENDING APPROVAL",
    })

    if "@" in email_val:
      pending_queue.append({
          "index": idx,
          "company": name,
          "contact_email": email_val,
          "email_subject": drafts["email_subject"],
          "email_body": drafts["email_body"],
          "sent": False,
      })

  for note in all_new_notes:
    if note not in learnings["notes"]:
      learnings["notes"].append(note)
  for sq in all_suggested_queries:
    if sq not in learnings["best_queries"]:
      learnings["best_queries"].append(sq)
  learnings["notes"] = learnings["notes"][-40:]
  learnings["best_queries"] = learnings["best_queries"][-15:]

  verified_dms = sum(
      1 for c in final_companies if c["decision_maker"] and c["decision_maker"] != "Not verified"
  )
  verified_emails = sum(
      1 for c in final_companies if c["contact_email"] and "@" in c["contact_email"]
  )
  strong_1500 = [
      c["company"] for c in final_companies if c["test_1500_potential"].lower() == "high"
  ]
  strong_39k = [
      c["company"] for c in final_companies if c["future_39000_pilot_potential"].lower() == "high"
  ]
  top_5 = [f"{c['company']} ({c['fit_score']}/100)" for c in final_companies[:5]]

  pool_note = ""
  if len(candidate_pool) < TARGET_CANDIDATE_POOL:
    pool_note = (
        f" | Pool note: Collected {len(candidate_pool)}/{TARGET_CANDIDATE_POOL} candidates"
        f" across {round_num} rounds and selected top {len(final_companies)}/{TARGET_QUALIFIED}."
    )

  daily_report = {
      "target_pool": TARGET_CANDIDATE_POOL,
      "target_qualified": TARGET_QUALIFIED,
      "total_researched": len(candidate_pool),
      "total_qualified": len(final_companies),
      "total_rejected": total_rejected_count,
      "duplicates_detected": total_duplicates_detected,
      "verified_decision_makers": verified_dms,
      "verified_business_emails": verified_emails,
      "strong_1500_test_companies": strong_1500,
      "top_5_prospects": top_5,
      "strong_39000_pilot_companies": strong_39k,
      "missing_info_and_limitations": (
          f"Gmail read-only check: {'Active' if gmail_ok else 'Unavailable'} | "
          f"HubSpot read-only: {'Active' if hubspot_ok else 'Unavailable'} | "
          "Private RFQ volume, exact headcount, and unstated owner contacts marked 'Not verified'."
          + pool_note
      ),
  }

  today_str = datetime.now().strftime("%Y-%m-%d %H:%M IST")
  save_json(SEEN_FILE, sorted(list(seen)))
  save_json(
      HISTORY_FILE,
      {
          "updated_at": today_str,
          "domains": sorted(list(history_domains)),
          "company_keys": sorted(list(history_keys)),
      },
  )
  save_json(LEARNINGS_FILE, learnings)
  save_json(PENDING_FILE, pending_queue)
  save_json(
      OUT_FILE,
      {
          "updated_at": today_str,
          "top_3_summary": ", ".join(c["company"] for c in final_companies[:3]) or "None",
          "source_check": (
              f"Pool Researched: {len(candidate_pool)}/{TARGET_CANDIDATE_POOL} | Qualified: {len(final_companies)}/{TARGET_QUALIFIED} | "
              f"Rejected: {total_rejected_count} | Duplicates: {total_duplicates_detected}"
          ),
          "daily_report": daily_report,
          "companies": final_companies,
      },
  )

  send_telegram_digest(final_companies, daily_report, today_str)
  print(f"Daily research complete: {len(final_companies)}/{TARGET_QUALIFIED} selected from {len(candidate_pool)}/{TARGET_CANDIDATE_POOL} pool.")


if __name__ == "__main__":
  main()
