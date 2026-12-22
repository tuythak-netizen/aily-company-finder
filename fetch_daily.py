from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
import email
from email.header import decode_header
from email.message import EmailMessage
from email.utils import getaddresses
import imaplib
import ipaddress
import json
import os
import re
import smtplib
import socket
import time
from urllib.parse import quote_plus, unquote, urljoin, urlparse
from functools import lru_cache
from bs4 import BeautifulSoup
try:
    from ddgs import DDGS
except ImportError:  # Lets local unit tests run without the optional search package installed.
    class DDGS:
        def __init__(self, *args, **kwargs):
            raise RuntimeError("Install the 'ddgs' package to enable web discovery")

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

# Research stops as soon as a complete shortlist can be assembled; it does not
# need to scrape 200 websites before selecting 15 qualified new companies.
TARGET_CANDIDATE_POOL = int(os.getenv("TARGET_CANDIDATE_POOL", "80"))
TARGET_QUALIFIED = int(os.getenv("TARGET_QUALIFIED", "15"))
MAX_OUTREACH_EMAILS_PER_RUN = int(os.getenv("MAX_OUTREACH_EMAILS_PER_RUN", "15"))
MIN_QUALIFY_SCORE = int(os.getenv("MIN_QUALIFY_SCORE", "70"))
QUALIFICATION_STOP_BUFFER = int(os.getenv("QUALIFICATION_STOP_BUFFER", "0"))
MAX_SEARCH_ROUNDS = int(os.getenv("MAX_SEARCH_ROUNDS", "60"))
MAX_CANDIDATE_SCAN_CAP = int(os.getenv("MAX_CANDIDATE_SCAN_CAP", "1200"))
SEARCH_BATCH_SIZE = int(os.getenv("SEARCH_BATCH_SIZE", "3"))
DDGS_SEARCH_TIMEOUT_SECONDS = max(8, int(os.getenv("DDGS_SEARCH_TIMEOUT_SECONDS", "12")))
DDGS_SEARCH_BACKENDS = os.getenv("DDGS_SEARCH_BACKENDS", "auto").strip() or "auto"
HTML_SEARCH_TIMEOUT_SECONDS = max(4, int(os.getenv("HTML_SEARCH_TIMEOUT_SECONDS", "7")))
SEARCH_PROVIDER_ZERO_STOP_ROUNDS = max(2, int(os.getenv("SEARCH_PROVIDER_ZERO_STOP_ROUNDS", "3")))
MAX_SCRAPE_WORKERS = int(os.getenv("MAX_SCRAPE_WORKERS", "14"))
GMAIL_SENT_SCAN_LIMIT = int(os.getenv("GMAIL_SENT_SCAN_LIMIT", "5000"))
GMAIL_FETCH_BATCH_SIZE = 500
MAX_NEW_HITS_PER_BATCH = int(os.getenv("MAX_NEW_HITS_PER_BATCH", "24"))
RUN_BUDGET_SECONDS = int(os.getenv("RUN_BUDGET_SECONDS", "600"))
SEARCH_STOP_RESERVE_SECONDS = int(os.getenv("SEARCH_STOP_RESERVE_SECONDS", "90"))
SCRAPE_STOP_RESERVE_SECONDS = int(os.getenv("SCRAPE_STOP_RESERVE_SECONDS", "45"))
AI_REQUEST_TIMEOUT_SECONDS = int(os.getenv("AI_REQUEST_TIMEOUT_SECONDS", "8"))
AI_BATCH_SIZE = 15
RUN_DEADLINE = None
GMAIL_SENT_EMAILS = set()
GMAIL_SENT_DOMAINS = set()
GMAIL_SENT_COMPANY_NAMES = set()
GMAIL_CACHE_STATE = {}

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
    "CNC precision machining custom components manufacturer India contact",
    "precision turned components manufacturer CNC job work India enquiry",
    "CNC machining drawing based components supplier India RFQ",
    "VMC HMC machining components manufacturer India contact us",
    "CNC milling turning job work industrial components manufacturer India",
    "precision component manufacturing customer drawing India OEM supplier",
    "CNC machining job work Gurgaon Faridabad Ballabhgarh manufacturer",
    "precision machining manufacturer IMT Manesar Dharuhera Bawal",
    "CNC turned parts manufacturer Rohtak Sonipat Panipat Haryana",
    "precision CNC components manufacturer Delhi NCR Ghaziabad Noida",
    "CNC machining manufacturer Ludhiana Jalandhar Mohali Punjab",
    "precision engineering CNC components manufacturer Jaipur Bhiwadi Neemrana",
    "CNC machined parts manufacturer Rajkot Morbi Jamnagar Gujarat",
    "precision turned parts manufacturer Ahmedabad Vadodara Anand Gujarat",
    "CNC machining company Surat Bharuch Vapi Gujarat custom components",
    "CNC job work Pune Chakan Talegaon Ranjangaon precision components",
    "precision machining manufacturer Nashik Aurangabad Jalgaon Maharashtra",
    "CNC turning milling manufacturer Kolhapur Sangli Satara Maharashtra",
    "VMC machining job work Bhosari Pimpri Chinchwad manufacturer",
    "precision machined components manufacturer Thane Mumbai Navi Mumbai",
    "CNC machining company Bengaluru Peenya Bommasandra Jigani",
    "precision components manufacturer Hosur Coimbatore Tiruppur CNC",
    "CNC turning manufacturer Chennai Ambattur Sriperumbudur Oragadam",
    "precision machining manufacturer Hyderabad Medchal Jeedimetla Patancheru",
    "CNC machined components manufacturer Hubballi Belgaum Mysuru",
    "CNC job work manufacturer Kochi Thrissur Coimbatore precision engineering",
    "CNC machining manufacturer Indore Pithampur Dewas custom components",
    "precision engineering components manufacturer Bhopal Gwalior Jabalpur CNC",
    "CNC machined components manufacturer Kanpur Lucknow Agra Uttar Pradesh",
    "precision machining VMC manufacturer Rudrapur Pantnagar Haridwar",
    "CNC manufacturing company Bhubaneswar Cuttack Odisha precision parts",
    "precision CNC machining manufacturer Ranchi Jamshedpur Dhanbad Jharkhand",
    "CNC turning components supplier Visakhapatnam Vijayawada Andhra Pradesh",
    "custom machined components manufacturer Rajahmundry Tirupati Andhra Pradesh",
    "CNC machine shop manufacturer India ISO 9001 build to print components",
    "small batch CNC machining manufacturer India prototype production components",
    "CNC machining supplier automotive components India vendor enquiry",
    "industrial equipment OEM precision CNC machined parts manufacturer India",
    "hydraulic pneumatic components CNC machining manufacturer India",
    "agricultural machinery precision machined parts CNC manufacturer India",
    "pump valve components CNC turning milling manufacturer India",
    "aerospace precision CNC machined components manufacturer India SME",
    "medical equipment precision machining CNC components India manufacturer",
    "custom fixtures jigs CNC machining manufacturer India precision engineering",
    "CNC gear machining shaft components manufacturer India custom drawing",
    "CNC turning shafts sleeves bushings manufacturer India precision components",
    "stainless steel CNC machined parts manufacturer India customer drawings",
    "aluminium CNC machining components manufacturer India build to print",
    "brass bronze precision turned components CNC manufacturer India",
    "CNC milling job work manufacturer India contact email precision",
]

BLOCKED_DOMAINS = [
    "indiamart", "justdial", "tradeindia", "exportersindia", "linkedin",
    "facebook", "instagram", "youtube", "wikipedia", "sulekha", "yellowpages",
    "glassdoor", "ambitionbox", "zaubacorp", "tofler", "amazon", "flipkart",
    "naukri.com", "indeed.com", "shine.com", "rediffmail", "alibaba", "globalsources",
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
    "/capabilities", "/about", "/contact", "/contact-us",
    "/products", "/facilities", "/enquiry", "/rfq",
]
MAX_DEEP_PAGES = int(os.getenv("MAX_DEEP_PAGES", "3"))
MAX_PAGE_BYTES = 1_000_000

FREE_EMAIL_DOMAINS = {
    "gmail.com", "yahoo.com", "yahoo.co.in", "outlook.com",
    "hotmail.com", "rediffmail.com", "live.com", "icloud.com",
}


def time_remaining_seconds():
    """Seconds remaining in the current agent run; large value before main() starts."""
    if RUN_DEADLINE is None:
        return 10**9
    return max(0.0, RUN_DEADLINE - time.monotonic())


def run_budget_nearly_exhausted(reserve_seconds=0):
    return time_remaining_seconds() <= max(0, reserve_seconds)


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


def _imap_numeric_response(mail, key):
    """Read a numeric IMAP response such as UIDVALIDITY safely."""
    try:
        _, values = mail.response(key)
    except Exception:
        return ""

    for value in values or []:
        raw = value.decode("ascii", errors="ignore") if isinstance(value, bytes) else str(value)
        match = re.search(r"\d+", raw)
        if match:
            return match.group(0)
    return ""


def _uid_values(search_data):
    if not search_data or not search_data[0]:
        return []
    raw = search_data[0]
    if isinstance(raw, bytes):
        values = raw.split()
    else:
        values = str(raw).encode("ascii", errors="ignore").split()
    return [value for value in values if value.isdigit()]


def check_gmail_banned():
    """Incrementally read Gmail Sent using IMAP UIDs and a cache in data/learnings.json.

    First run bootstraps the latest configured number of Sent messages. Later runs
    fetch only UIDs greater than the last successfully scanned UID. Recipient,
    company-domain and subject-derived company-name history is retained between runs.
    The Sent folder is opened read-only; Inbox and All Mail are never scanned.
    """
    global GMAIL_SENT_EMAILS, GMAIL_SENT_DOMAINS
    global GMAIL_SENT_COMPANY_NAMES, GMAIL_CACHE_STATE

    GMAIL_SENT_EMAILS = set()
    GMAIL_SENT_DOMAINS = set()
    GMAIL_SENT_COMPANY_NAMES = set()
    GMAIL_CACHE_STATE = {}
    banned_domains = set()
    banned_names = set()

    if not GMAIL_ADDRESS or not GMAIL_APP_PASSWORD:
        print("Gmail duplicate check failed closed: credentials are missing.")
        return banned_domains, banned_names, False

    learnings = load_json(LEARNINGS_FILE, {})
    if not isinstance(learnings, dict):
        learnings = {}
    previous_cache = learnings.get("gmail_sent_cache", {})
    if not isinstance(previous_cache, dict):
        previous_cache = {}

    cached_emails = {
        str(value).strip().lower()
        for value in previous_cache.get("recipients", [])
        if "@" in str(value)
    }
    cached_domains = {
        normalize_domain(value)
        for value in previous_cache.get("domains", [])
        if normalize_domain(value)
    }
    cached_names = {
        normalize_company_key(value)
        for value in previous_cache.get("company_names", [])
        if len(normalize_company_key(value)) >= 3
    }

    mail = None
    selected_folder = None
    new_cache = None

    try:
        mail = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=12)
        mail.login(GMAIL_ADDRESS, GMAIL_APP_PASSWORD)

        # Only Sent folders are valid here. Keep the folder read-only.
        for folder in ('"[Gmail]/Sent Mail"', '"Sent"', '"Sent Items"'):
            status, _ = mail.select(folder, readonly=True)
            if status == "OK":
                selected_folder = folder
                break

        if not selected_folder:
            print("Gmail duplicate check failed: Sent folder could not be opened.")
            return banned_domains, banned_names, False

        uidvalidity = _imap_numeric_response(mail, "UIDVALIDITY")
        old_uidvalidity = str(previous_cache.get("uidvalidity") or "")
        try:
            last_uid = int(previous_cache.get("last_uid") or 0)
        except (TypeError, ValueError):
            last_uid = 0

        same_mailbox = bool(uidvalidity and old_uidvalidity and uidvalidity == old_uidvalidity and last_uid > 0)

        if same_mailbox:
            search_status, search_data = mail.uid(
                "search", None, f"UID {last_uid + 1}:*"
            )
            if search_status != "OK":
                raise RuntimeError("Could not search for new Gmail Sent UIDs")
            ids = [uid for uid in _uid_values(search_data) if int(uid) > last_uid]
            scan_mode = "incremental"
        else:
            search_status, search_data = mail.uid("search", None, "ALL")
            if search_status != "OK":
                raise RuntimeError("Could not bootstrap Gmail Sent UID history")
            all_ids = _uid_values(search_data)
            ids = all_ids[-max(1, min(GMAIL_SENT_SCAN_LIMIT, 5000)):]
            scan_mode = "initial bootstrap" if not previous_cache else "UIDVALIDITY reset/rebuild"

        # Start with the retained cache so old recipients remain excluded even when
        # an incremental run finds no new messages.
        GMAIL_SENT_EMAILS = set(cached_emails)
        GMAIL_SENT_DOMAINS = set(cached_domains)
        GMAIL_SENT_COMPANY_NAMES = set(cached_names)
        banned_domains.update(cached_domains)
        banned_names.update(cached_names)

        scanned_count = 0
        max_scanned_uid = last_uid if same_mailbox else 0
        batch_size = min(max(50, GMAIL_FETCH_BATCH_SIZE), 250)

        for offset in range(0, len(ids), batch_size):
            if time_remaining_seconds() < 20:
                raise TimeoutError("Time budget too low to complete the Gmail Sent scan safely")

            batch = ids[offset:offset + batch_size]
            sequence = b",".join(batch).decode("ascii")
            status, msg_data = mail.uid(
                "fetch",
                sequence,
                "(UID BODY.PEEK[HEADER.FIELDS (TO CC BCC SUBJECT)])",
            )
            if status != "OK":
                raise RuntimeError("Gmail Sent UID fetch failed; cache was not advanced")

            for part in msg_data or []:
                if not isinstance(part, tuple) or not part[1]:
                    continue

                metadata = part[0] if isinstance(part[0], bytes) else b""
                uid_match = re.search(rb"\bUID\s+(\d+)\b", metadata)
                if uid_match:
                    max_scanned_uid = max(max_scanned_uid, int(uid_match.group(1)))

                msg = email.message_from_bytes(part[1])
                recipient_headers = [
                    decode_mime(msg.get("To", "")),
                    decode_mime(msg.get("Cc", "")),
                    decode_mime(msg.get("Bcc", "")),
                ]
                subject = decode_mime(msg.get("Subject", ""))

                # Catch Orvexa's company-specific subject text even when the
                # recipient used a public mailbox such as Gmail or Outlook.
                subject_match = re.search(
                    r"costing\s*&\s*weight\s*sheet\s+for\s+(.+?)\s+drawings?\b",
                    subject,
                    flags=re.I,
                )
                if subject_match:
                    subject_company = normalize_company_key(subject_match.group(1))
                    if len(subject_company) >= 3:
                        GMAIL_SENT_COMPANY_NAMES.add(subject_company)
                        banned_names.add(subject_company)

                for display_name, address in getaddresses(
                    [value for value in recipient_headers if value.strip()]
                ):
                    address = (address or "").strip().lower()
                    if "@" not in address:
                        continue

                    GMAIL_SENT_EMAILS.add(address)
                    domain = normalize_domain(address.rsplit("@", 1)[-1])
                    if domain and domain not in FREE_EMAIL_DOMAINS:
                        GMAIL_SENT_DOMAINS.add(domain)
                        banned_domains.add(domain)

                    display_key = normalize_company_key(display_name)
                    display_low = (display_name or "").lower()
                    business_terms = (
                        "pvt", "private", "limited", "ltd", "industries",
                        "engineering", "works", "manufacturing", "components",
                        "precision", "technologies", "automation",
                    )
                    if len(display_key) >= 4 and any(term in display_low for term in business_terms):
                        GMAIL_SENT_COMPANY_NAMES.add(display_key)
                        banned_names.add(display_key)

                scanned_count += 1

        # Advance the high-water UID only after every requested batch succeeded.
        if same_mailbox:
            final_last_uid = max(last_uid, max_scanned_uid, max((int(x) for x in ids), default=0))
        else:
            final_last_uid = max((int(x) for x in ids), default=0)

        new_cache = {
            "uidvalidity": uidvalidity or old_uidvalidity,
            "last_uid": final_last_uid,
            "recipients": sorted(GMAIL_SENT_EMAILS),
            "domains": sorted(GMAIL_SENT_DOMAINS),
            "company_names": sorted(GMAIL_SENT_COMPANY_NAMES),
            "last_checked_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S IST"),
            "last_scan_mode": scan_mode,
            "last_scan_count": scanned_count,
        }
        GMAIL_CACHE_STATE = new_cache
        print(
            f"Gmail Sent incremental check complete: mode={scan_mode}; "
            f"new messages scanned={scanned_count}; "
            f"cached recipients={len(GMAIL_SENT_EMAILS)}; "
            f"excluded business domains={len(GMAIL_SENT_DOMAINS)}."
        )
        return banned_domains, banned_names, True

    except Exception as exc:
        print(f"Gmail Sent duplicate check failed: {type(exc).__name__}: {exc}")
        # A failed scan must not advance the cache high-water UID.
        return banned_domains, banned_names, False

    finally:
        if mail is not None:
            try:
                mail.logout()
            except Exception:
                pass


def persist_gmail_cache(learnings=None):
    """Persist the incremental Gmail cache in the already-committed learnings file."""
    if not GMAIL_CACHE_STATE:
        return learnings if isinstance(learnings, dict) else {}
    if not isinstance(learnings, dict):
        learnings = load_json(LEARNINGS_FILE, {})
    if not isinstance(learnings, dict):
        learnings = {}
    learnings["gmail_sent_cache"] = GMAIL_CACHE_STATE
    save_json(LEARNINGS_FILE, learnings)
    return learnings



def merge_prospect_batches(buffered_companies, new_companies, target_count=TARGET_QUALIFIED):
    """Merge saved partial leads with fresh leads, excluding duplicates and sent contacts."""
    merged = []
    seen_domains = set()
    seen_names = set()
    seen_emails = set()

    for source_list in (buffered_companies or [], new_companies or []):
        for company in source_list:
            if len(merged) >= target_count:
                break
            if not isinstance(company, dict):
                continue

            domain = normalize_domain(company.get("website_link", ""))
            key = normalize_company_key(company.get("company", ""))
            address = str(company.get("contact_email", "")).strip().lower()
            email_domain = normalize_domain(address.rsplit("@", 1)[-1]) if "@" in address else ""

            if not domain or not key:
                continue
            if domain in seen_domains or key in seen_names:
                continue
            if domain in GMAIL_SENT_DOMAINS or key in GMAIL_SENT_COMPANY_NAMES:
                continue
            if address and address != "Not verified":
                if address in GMAIL_SENT_EMAILS or address in seen_emails:
                    continue
                if email_domain in GMAIL_SENT_DOMAINS:
                    continue

            record = dict(company)
            record["index"] = len(merged) + 1
            merged.append(record)
            seen_domains.add(domain)
            seen_names.add(key)
            if address and address != "Not verified":
                seen_emails.add(address)

        if len(merged) >= target_count:
            break

    return merged


def check_hubspot_banned():
    """Read all HubSpot company pages (not only the first 100); no writes are made."""
    banned_domains = set()
    banned_names = set()

    if not HUBSPOT_ACCESS_TOKEN:
        return banned_domains, banned_names, False

    url = "https://api.hubapi.com/crm/v3/objects/companies"
    headers = {"Authorization": f"Bearer {HUBSPOT_ACCESS_TOKEN}"}
    params = {"limit": 100, "properties": "domain,name"}

    try:
        pages = 0

        while pages < 3 and time_remaining_seconds() > 30:
            response = requests.get(url, headers=headers, params=params, timeout=6)
            response.raise_for_status()
            payload = response.json()

            for item in payload.get("results", []):
                props = item.get("properties") or {}
                domain = normalize_domain(props.get("domain") or "")
                name = normalize_company_key(props.get("name") or "")

                if domain:
                    banned_domains.add(domain)
                if len(name) >= 3:
                    banned_names.add(name)

            pages += 1
            paging = payload.get("paging") or {}
            next_page = paging.get("next") or {}
            after = next_page.get("after")

            if not after:
                print(
                    f"HubSpot read-only check complete: {len(banned_domains)} domains "
                    f"across {pages} pages."
                )
                return banned_domains, banned_names, True

            params["after"] = after

        raise RuntimeError("HubSpot pagination stopped at its 3-page/time safety limit")

    except Exception as exc:
        print(f"HubSpot read-only check incomplete: {type(exc).__name__}: {exc}")
        return banned_domains, banned_names, False


def is_valid_site(url):
    """Accept only plausible public HTTP(S) company-site URLs, not directories/assets."""
    if not isinstance(url, str) or len(url) > 2048:
        return False

    try:
        parsed = urlparse(url.strip())

        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return False
        if parsed.username or parsed.password:
            return False
        if parsed.port and parsed.port not in (80, 443):
            return False

        host = parsed.hostname.lower().rstrip(".")
        if host in {"localhost", "localhost.localdomain"} or "." not in host:
            return False

        try:
            ip = ipaddress.ip_address(host)
            if not ip.is_global:
                return False
        except ValueError:
            pass

        domain = normalize_domain(host)
        if any(bad in domain for bad in BLOCKED_DOMAINS):
            return False

        path_lower = parsed.path.lower()
        if any(path_lower.endswith(ext) for ext in (
            ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".zip", ".png",
            ".jpg", ".jpeg", ".svg", ".webp", ".gif", ".css", ".js",
        )):
            return False

        return True

    except Exception:
        return False


@lru_cache(maxsize=2048)
def _host_resolves_publicly(host):
    """Reject loopback/private/link-local/reserved destinations before fetching."""
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
        addresses = {item[4][0].split("%")[0] for item in infos}

        return bool(addresses) and all(
            ipaddress.ip_address(address).is_global for address in addresses
        )

    except Exception:
        return False


def is_public_http_url(url):
    if not is_valid_site(url):
        return False

    try:
        return _host_resolves_publicly(
            urlparse(url).hostname.lower().rstrip(".")
        )
    except Exception:
        return False


def safe_get(session, url, timeout=7, max_redirects=3, allowed_domain=None):
    """Fetch a public URL with bounded, same-domain redirects and response size."""
    current = url

    for _ in range(max_redirects + 1):
        if allowed_domain and normalize_domain(current) != allowed_domain:
            raise ValueError("Cross-domain redirect blocked")

        if not is_public_http_url(current):
            raise ValueError("Blocked non-public or invalid destination")

        response = session.get(
            current,
            timeout=timeout,
            allow_redirects=False,
            stream=True,
        )

        if response.is_redirect or response.is_permanent_redirect:
            location = response.headers.get("Location")
            response.close()

            if not location:
                raise ValueError("Redirect without Location")

            current = urljoin(current, location)
            continue

        chunks = []
        total = 0

        for chunk in response.iter_content(chunk_size=65536):
            if not chunk:
                continue

            total += len(chunk)
            if total > MAX_PAGE_BYTES:
                response.close()
                raise ValueError("Page exceeded download size limit")

            chunks.append(chunk)

        response._content = b"".join(chunks)
        response._content_consumed = True
        return response

    raise ValueError("Too many redirects")


def clean_email(raw_email):
    e = raw_email.strip().strip(".,;:()[]<>\"'").lower()

    if "@" not in e or len(e) > 80:
        return ""
    if any(junk in e for junk in JUNK_EMAIL_TOKENS):
        return ""

    local, _, domain = e.partition("@")

    if not local or "." not in domain or len(domain.split(".")[-1]) < 2:
        return ""

    return e


def prioritize_emails(emails_set):
    def score(email_address):
        if any(
            keyword in email_address
            for keyword in [
                "sales", "enquiry", "inquiry", "rfq", "quote", "estimation",
                "costing", "projects", "marketing", "business",
            ]
        ):
            return 0

        if any(
            keyword in email_address
            for keyword in ["md", "ceo", "director", "founder", "owner"]
        ):
            return 1

        if any(
            keyword in email_address
            for keyword in ["info", "contact", "admin", "office"]
        ):
            return 2

        return 3

    return sorted(list(emails_set), key=score)[:3]


def ddg_html_search(query, max_results=30, timeout=HTML_SEARCH_TIMEOUT_SECONDS):
    results = []

    try:
        url = f"https://html.duckduckgo.com/html/?q={quote_plus(query)}"
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "Chrome/124.0 Safari/537.36"
            ),
            "Accept-Language": "en-IN,en;q=0.9",
        }
        response = requests.get(url, headers=headers, timeout=timeout)

        if response.status_code != 200:
            print(f"DuckDuckGo HTML fallback returned HTTP {response.status_code}.")
            return results

        soup = BeautifulSoup(response.text, "html.parser")
        anchors = soup.select("a.result__a, a[data-testid='result-title-a']")
        for anchor in anchors[:max_results]:
            href = (anchor.get("href") or "").strip()

            if "uddg=" in href:
                match = re.search(r"uddg=([^&]+)", href)
                if match:
                    href = unquote(match.group(1))

            title = " ".join(anchor.get_text(" ").split())
            parent = anchor.find_parent("div", class_="result") or anchor.parent
            snippet_element = (
                parent.select_one(".result__snippet, [data-result='snippet']")
                if parent else None
            )
            snippet = (
                " ".join(snippet_element.get_text(" ").split())
                if snippet_element else ""
            )

            if href.startswith("//"):
                href = "https:" + href
            if href.startswith(("http://", "https://")):
                results.append({"href": href, "title": title, "body": snippet})

    except Exception as exc:
        print(f"DuckDuckGo HTML fallback failed: {type(exc).__name__}: {exc}")

    return results


def bing_html_search(query, max_results=30, timeout=HTML_SEARCH_TIMEOUT_SECONDS):
    results = []

    try:
        url = f"https://www.bing.com/search?q={quote_plus(query)}&count={max_results}"
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "en-IN,en;q=0.9",
        }
        response = requests.get(url, headers=headers, timeout=timeout)

        if response.status_code != 200:
            print(f"Bing HTML fallback returned HTTP {response.status_code}.")
            return results

        soup = BeautifulSoup(response.text, "html.parser")
        items = soup.select("li.b_algo")
        for item in items[:max_results]:
            anchor = item.select_one("h2 a")
            if not anchor:
                continue

            href = (anchor.get("href") or "").strip()
            title = " ".join(anchor.get_text(" ").split())
            snippet_element = item.select_one(".b_caption p, .b_algoSlug")
            snippet = (
                " ".join(snippet_element.get_text(" ").split())
                if snippet_element else ""
            )

            if href.startswith("//"):
                href = "https:" + href
            if href.startswith(("http://", "https://")):
                results.append({"href": href, "title": title, "body": snippet})

    except Exception as exc:
        print(f"Bing HTML fallback failed: {type(exc).__name__}: {exc}")

    return results


def bing_rss_search(query, max_results=30, timeout=HTML_SEARCH_TIMEOUT_SECONDS):
    """Bing's RSS endpoint is a parser-independent fallback for the HTML result page."""
    results = []
    try:
        url = f"https://www.bing.com/search?format=rss&q={quote_plus(query)}"
        headers = {
            "User-Agent": "Mozilla/5.0 (compatible; OrvexaProspectResearch/2.0)",
            "Accept": "application/rss+xml, application/xml, text/xml, */*",
        }
        response = requests.get(url, headers=headers, timeout=timeout)
        if response.status_code != 200:
            print(f"Bing RSS fallback returned HTTP {response.status_code}.")
            return results

        soup = BeautifulSoup(response.text, "xml")
        for item in soup.find_all("item")[:max_results]:
            link = item.find("link")
            title = item.find("title")
            description = item.find("description")
            href = (link.get_text(" ").strip() if link else "")
            if href.startswith(("http://", "https://")):
                results.append({
                    "href": href,
                    "title": title.get_text(" ").strip() if title else "",
                    "body": description.get_text(" ").strip() if description else "",
                })
    except Exception as exc:
        print(f"Bing RSS fallback failed: {type(exc).__name__}: {exc}")
    return results


def _normalize_search_row(item, query):
    if not isinstance(item, dict):
        return None

    href = (
        item.get("href")
        or item.get("url")
        or item.get("link")
        or item.get("website")
        or ""
    )
    href = str(href).strip()
    if href.startswith("//"):
        href = "https:" + href
    if not href.startswith(("http://", "https://")):
        return None

    return {
        "href": href,
        "title": str(item.get("title") or item.get("name") or "").strip(),
        "body": str(item.get("body") or item.get("snippet") or "").strip(),
        "query": query,
    }


def _search_one_query(query):
    """Try DDGS' configured metasearch backends, then independent HTML/RSS fallbacks."""
    results = []
    ddgs_error = ""

    try:
        with DDGS(timeout=DDGS_SEARCH_TIMEOUT_SECONDS) as ddgs:
            rows = list(ddgs.text(
                query,
                backend=DDGS_SEARCH_BACKENDS,
                region="in-en",
                safesearch="moderate",
                max_results=22,
            ))

        for item in rows:
            normalized = _normalize_search_row(item, query)
            if normalized:
                results.append(normalized)

        if results:
            print(
                f"DDGS search returned {len(results)} usable URLs "
                f"for query: {query[:90]}"
            )
            return results
        ddgs_error = "DDGS returned no usable result URLs"

    except Exception as exc:
        ddgs_error = f"{type(exc).__name__}: {exc}"

    print(f"DDGS search failed for query {query[:90]}: {ddgs_error}")

    # HTML/RSS fallback providers are only called when DDGS does not return URLs.
    fallback = ddg_html_search(query, max_results=14)
    if not fallback:
        fallback = bing_rss_search(query, max_results=14)
    if not fallback:
        fallback = bing_html_search(query, max_results=14)

    for item in fallback:
        normalized = _normalize_search_row(item, query)
        if normalized:
            results.append(normalized)

    if results:
        print(f"Fallback search returned {len(results)} usable URLs for query: {query[:90]}")
    else:
        print(f"All search providers returned zero usable URLs for query: {query[:90]}")
    return results


def search_web_batch(queries):
    """Search independent queries concurrently and log result counts instead of hiding provider errors."""
    queries = [str(query).strip() for query in queries if str(query).strip()]
    if not queries:
        return []

    raw_items = []
    workers = min(max(1, SEARCH_BATCH_SIZE), len(queries), 3)
    with ThreadPoolExecutor(max_workers=workers) as executor:
        future_map = {
            executor.submit(_search_one_query, query): query
            for query in queries
        }
        for future in as_completed(future_map):
            query = future_map[future]
            try:
                raw_items.extend(future.result())
            except Exception as exc:
                print(
                    f"Search task failed for {query[:90]}: "
                    f"{type(exc).__name__}: {exc}"
                )

    deduplicated = []
    seen_links = set()
    for item in raw_items:
        href = (item.get("href") or "").strip()
        key = href.lower().split("#", 1)[0]
        if not key or key in seen_links:
            continue
        seen_links.add(key)
        deduplicated.append(item)

    print(
        f"Search batch returned {len(deduplicated)} unique URLs from "
        f"{len(queries)} queries (DDGS backend={DDGS_SEARCH_BACKENDS})."
    )
    return deduplicated


def scrape_website_details(url):
    """Deep-scan the homepage and relevant same-domain pages with SSRF/size limits."""
    emails_found = set()
    phones_found = set()
    linkedin_found = ""
    text_chunks = []
    evidence_urls = []
    candidate_pages = []
    reachable = False
    page_title = ""
    headings = []
    page_attempts = 0
    max_page_attempts = MAX_DEEP_PAGES

    parsed = urlparse(url)
    base = f"{parsed.scheme}://{parsed.netloc}"
    root_domain = normalize_domain(url)

    session = requests.Session()
    session.headers.update({
        "User-Agent": (
            "OrvexaProspectResearch/2.0 "
            "(+https://github.com/tuythak-netizen/aily-company-finder)"
        ),
        "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5",
    })

    def fetch_and_extract(target_url):
        nonlocal reachable, linkedin_found, page_title, page_attempts

        if page_attempts >= max_page_attempts:
            return

        if normalize_domain(target_url) != root_domain or not is_valid_site(target_url):
            return

        page_attempts += 1

        try:
            response = safe_get(
                session,
                target_url,
                timeout=4,
                max_redirects=1,
                allowed_domain=root_domain,
            )

            if response.status_code != 200:
                response.close()
                return

            content_type = response.headers.get("Content-Type", "").lower()

            if (
                "text/html" not in content_type
                and "application/xhtml+xml" not in content_type
            ):
                response.close()
                return

            final_url = response.url or target_url

            if normalize_domain(final_url) != root_domain:
                response.close()
                return

            reachable = True

            if final_url not in evidence_urls:
                evidence_urls.append(final_url)

            soup = BeautifulSoup(response.text, "html.parser")

            if not page_title:
                page_title = " ".join(
                    (soup.title.get_text(" ") if soup.title else "").split()
                )[:180]

            for heading_element in soup.select("h1, h2")[:12]:
                heading = " ".join(heading_element.get_text(" ").split())

                if heading and heading not in headings:
                    headings.append(heading[:120])

            for anchor in soup.find_all("a", href=True):
                href = (anchor.get("href") or "").strip()
                low = href.lower()

                if low.startswith("mailto:"):
                    address = clean_email(href[7:].split("?")[0])

                    if address:
                        emails_found.add(address)

                elif low.startswith("tel:") or "wa.me/" in low:
                    digits = re.sub(r"\D", "", href)[-10:]

                    if len(digits) == 10 and digits[0] in "6789":
                        phones_found.add("+91" + digits)

                elif "linkedin.com/" in low and not linkedin_found:
                    if low.startswith("http"):
                        linkedin_found = href[:300]

                else:
                    # Follow only relevant navigation paths on the same host/domain.
                    label = " ".join(anchor.get_text(" ").split()).lower()
                    path = urlparse(urljoin(final_url, href)).path.lower()

                    relevance = any(
                        keyword in (label + " " + path)
                        for keyword in (
                            "about", "capabilit", "facilit", "infrastructure",
                            "product", "contact", "enquir", "rfq", "quality",
                            "industry", "machin",
                        )
                    )

                    next_url = urljoin(final_url, href)

                    if (
                        relevance
                        and normalize_domain(next_url) == root_domain
                        and is_valid_site(next_url)
                    ):
                        if (
                            next_url not in candidate_pages
                            and len(candidate_pages) < 30
                        ):
                            candidate_pages.append(next_url)

            for tag in soup(["script", "style", "noscript", "svg"]):
                tag.decompose()

            page_text = " ".join(soup.get_text(" ").split())

            if page_text:
                text_chunks.append(f"[{final_url}] {page_text[:1400]}")

            for match in re.findall(
                r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
                response.text,
            ):
                address = clean_email(match)

                if address:
                    emails_found.add(address)

            for match in re.findall(r"(?:\+91[\s-]?)?[6-9]\d{9}", page_text):
                digits = re.sub(r"\D", "", match)[-10:]

                if len(digits) == 10:
                    phones_found.add("+91" + digits)

            response.close()

        except Exception as exc:
            print(
                f"Website scan skipped {target_url}: {type(exc).__name__}"
            )

    fetch_and_extract(url)

    # Start with likely paths, then add relevant internal links discovered in navigation.
    urls = [urljoin(base, path) for path in DEEP_PATHS]

    for target in urls:
        if len(evidence_urls) >= MAX_DEEP_PAGES or run_budget_nearly_exhausted(SCRAPE_STOP_RESERVE_SECONDS):
            break

        fetch_and_extract(target)

    for target in candidate_pages:
        if len(evidence_urls) >= MAX_DEEP_PAGES or run_budget_nearly_exhausted(SCRAPE_STOP_RESERVE_SECONDS):
            break

        if target not in evidence_urls:
            fetch_and_extract(target)

    session.close()
    summary = " | ".join(text_chunks)

    return {
        "reachable": reachable,
        "page_title": page_title,
        "headings": headings[:12],
        "emails": prioritize_emails(emails_found),
        "phones": sorted(phones_found)[:3],
        "linkedin": linkedin_found,
        "pages_scanned": len(evidence_urls),
        "evidence_urls": evidence_urls[:MAX_DEEP_PAGES],
        "site_summary": summary[:9000],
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
    max_new_hits=MAX_NEW_HITS_PER_BATCH,
):
    """Search, deduplicate, and deeply inspect actual company websites."""
    raw_items = search_web_batch(query_batch)
    raw_result_count = len(raw_items)
    queued_hits = []
    duplicates_detected = 0

    for result in raw_items:
        href = (result.get("href") or "").strip()
        title = (result.get("title") or "").strip()
        snippet = (result.get("body") or "").strip()

        if not is_valid_site(href):
            continue

        domain = normalize_domain(href)

        if not domain or domain in already_checked_domains:
            continue

        already_checked_domains.add(domain)

        if is_duplicate_entity(domain, title, banned_domains, banned_names):
            duplicates_detected += 1
            continue

        combined = f"{title} {snippet}".lower()

        if any(keyword in combined for keyword in DISQUALIFY_KEYWORDS):
            continue

        queued_hits.append({
            "title": title,
            "url": href,
            "domain": domain,
            "snippet": snippet,
            "query_used": result.get("query", ""),
        })

        if len(queued_hits) >= min(max_new_hits, MAX_NEW_HITS_PER_BATCH):
            break

    candidates = []

    print(
        f"Search providers returned {raw_result_count} URLs; "
        f"{len(queued_hits)} passed company-site/domain filtering."
    )

    if run_budget_nearly_exhausted(SCRAPE_STOP_RESERVE_SECONDS):
        return candidates, duplicates_detected, raw_result_count, len(queued_hits)

    with ThreadPoolExecutor(max_workers=MAX_SCRAPE_WORKERS) as executor:
        future_map = {
            executor.submit(scrape_website_details, item["url"]): item
            for item in queued_hits
        }

        for future in as_completed(future_map):
            item = future_map[future]

            try:
                info = future.result()
            except Exception as exc:
                print(
                    f"Candidate scan failed for {item['domain']}: {type(exc).__name__}"
                )
                continue

            if not info.get("reachable") or not info.get("site_summary"):
                continue

            combined = (
                f"{item['title']} {item['snippet']} {info['page_title']} "
                f"{' '.join(info['headings'])} {info['site_summary']}"
            ).lower()

            if any(keyword in combined for keyword in DISQUALIFY_KEYWORDS):
                continue

            candidate_emails = {
                address.strip().lower()
                for address in info.get("emails", [])
                if "@" in address
            }

            email_domains = {
                normalize_domain(address.rsplit("@", 1)[-1])
                for address in candidate_emails
            }

            if (
                candidate_emails & GMAIL_SENT_EMAILS
                or email_domains & banned_domains
            ):
                duplicates_detected += 1
                continue

            candidates.append({
                **item,
                "page_title": info["page_title"],
                "headings": info["headings"],
                "emails": info["emails"],
                "phones": info["phones"],
                "linkedin": info["linkedin"],
                "pages_scanned": info["pages_scanned"],
                "evidence_urls": info["evidence_urls"],
                "site_summary": info["site_summary"],
            })

    print(
        f"Batch researched {len(candidates)} live company websites "
        f"(Search hits: {len(queued_hits)}, duplicates skipped: {duplicates_detected})."
    )

    # Return both the candidate list and duplicate count.
    return candidates, duplicates_detected, raw_result_count, len(queued_hits)


def extract_json_object(text):
    text = (text or "").strip()

    if "```" in text:
        match = re.search(
            r"```(?:json)?\s*(\{.*?\})\s*```",
            text,
            re.DOTALL,
        )

        if match:
            text = match.group(1)

    start = text.find("{")
    end = text.rfind("}")

    if start != -1 and end != -1:
        text = text[start:end + 1]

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


def _candidate_text(candidate):
    return " ".join([
        candidate.get("title", ""),
        candidate.get("snippet", ""),
        candidate.get("page_title", ""),
        " ".join(candidate.get("headings", [])),
        candidate.get("site_summary", ""),
    ]).lower()


def _candidate_evidence_text(candidate):
    # Search title/snippet are useful discovery evidence, but company qualification
    # still requires a reachable first-party website and actual site text.
    return _candidate_text(candidate)


def _company_name_is_generic(name):
    """Reject page labels that contain no distinctive company/brand token."""
    tokens = re.findall(r"[a-z0-9]+", (name or "").lower())
    if not tokens:
        return True

    generic = {
        "about", "home", "welcome", "contact", "contacts", "product", "products",
        "service", "services", "company", "official", "website", "india",
        "vadodara", "gujarat", "ahmedabad", "surat", "indore", "maharashtra",
        "mumbai", "pune", "chennai", "delhi", "noida", "faridabad", "gurugram",
        "cnc", "vmc", "hmc", "precision", "component", "components", "custom",
        "manufacturing", "manufacturer", "manufacturers", "machining", "machined",
        "turned", "turning", "forged", "forging", "swiss", "type", "industrial",
        "industry", "industries", "engineering", "engineer", "engineers", "works",
        "work", "job", "supplier", "suppliers", "parts", "part", "gear", "blank",
        "bearing", "shifter", "sleeve", "sleeves", "etc", "pvt", "private", "ltd",
        "limited", "co", "corp", "corporation", "technology", "technologies",
        "and", "the", "for", "of", "in", "to", "a", "an",
    }
    return not any(token not in generic for token in tokens)


def _domain_company_name(raw_url_or_domain):
    """Build a clearly provisional brand label from the first-party domain."""
    domain = normalize_domain(raw_url_or_domain)
    if not domain:
        return ""

    label = domain.split(".")[0].lower()
    if not re.fullmatch(r"[a-z0-9-]{4,}", label):
        return ""

    suffix_labels = {
        "manufacturing": "Manufacturing", "precision": "Precision",
        "industries": "Industries", "engineering": "Engineering",
        "engineers": "Engineers", "components": "Components",
        "machines": "Machines", "machine": "Machine", "parts": "Parts",
        "tools": "Tools", "technologies": "Technologies",
        "technology": "Technology", "india": "India", "cnc": "CNC",
        "eng": "Eng",
    }
    remaining = label
    suffixes = []
    for suffix in sorted(suffix_labels, key=len, reverse=True):
        if remaining.endswith(suffix) and len(remaining) - len(suffix) >= 3:
            remaining = remaining[:-len(suffix)]
            suffixes.insert(0, suffix_labels[suffix])
            break

    prefix = remaining.upper() if len(remaining) <= 3 else remaining.title()
    name = " ".join(([prefix] if prefix else []) + suffixes).strip()
    return "" if _company_name_is_generic(name) else name


def _candidate_company_name(candidate, allow_domain_fallback=True):
    """Prefer first-party business identity; never treat location/service text as a name."""
    options = [candidate.get("page_title", ""), *(candidate.get("headings") or [])]
    for value in options:
        segments = [
            part.strip(" -|•")
            for part in re.split(r"\s*[|–—:]\s*", value or "")
        ]
        segments.sort(key=lambda part: (
            0 if re.search(
                r"\b(pvt|private|ltd|limited|industries|engineering|works|technologies|components)\b",
                part, re.I,
            ) else 1,
            len(part),
        ))
        for segment in segments:
            segment = re.sub(r"\s+(home|official website)$", "", segment, flags=re.I).strip()
            if len(segment) < 3 or _company_name_is_generic(segment):
                continue
            if re.search(r"\b(directory|list of|top 10|near me)\b", segment, re.I):
                continue
            return segment[:120]

    if allow_domain_fallback:
        return _domain_company_name(candidate.get("domain") or candidate.get("url") or "")
    return ""

def _candidate_locations(text):
    locations = [
        "Delhi", "Faridabad", "Gurugram", "Gurgaon", "Manesar", "Noida", "Ghaziabad",
        "Ludhiana", "Jalandhar", "Mohali", "Jaipur", "Bhiwadi", "Neemrana", "Rajkot",
        "Ahmedabad", "Vadodara", "Surat", "Pune", "Nashik", "Aurangabad", "Mumbai",
        "Thane", "Navi Mumbai", "Kolhapur", "Bengaluru", "Bangalore", "Hosur", "Coimbatore",
        "Chennai", "Hyderabad", "Indore", "Pithampur", "Bhopal", "Kanpur", "Lucknow",
        "Haridwar", "Rudrapur", "Jamshedpur", "Ranchi", "Visakhapatnam", "Vijayawada",
    ]

    found = []

    for location in locations:
        if (
            re.search(rf"\b{re.escape(location)}\b", text, flags=re.I)
            and location not in found
        ):
            found.append(location)

    return found[:2]


def _candidate_processes(text):
    checks = [
        ("CNC Turning", ("cnc turning", "turning center", "turning centre", "turned components")),
        ("CNC Milling", ("cnc milling", "milling machine", "cnc milled")),
        ("VMC", ("vmc", "vertical machining center", "vertical machining centre")),
        ("HMC", ("hmc", "horizontal machining center", "horizontal machining centre")),
        ("5-Axis CNC", ("5 axis", "5-axis", "five axis")),
        ("CNC Grinding", ("cnc grinding", "cylindrical grinding", "surface grinding")),
    ]

    return [
        name for name, terms in checks
        if any(term in text for term in terms)
    ]


def deterministic_strict_qualify(candidates, target_count=TARGET_QUALIFIED):
    """Qualify real CNC manufacturers using first-party site and search evidence.

    Mandatory evidence: CNC machining, a manufacturing signal, and custom or
    component/job-work activity. RFQ/drawing wording increases the score but is
    not mandatory because many legitimate machine shops do not publish those
    exact terms on their websites. Unknown details stay explicitly unverified.
    """
    eligible = []
    rejected = 0

    custom_work_terms = (
        "customer drawing", "customer drawings", "build to print", "build-to-print",
        "as per drawing", "drawing based", "drawing-based", "customer specification",
        "to customer spec", "part drawing", "technical drawing", "drawing supplied",
        "custom machining", "custom machined", "custom components", "custom parts",
        "cnc job work", "job work", "job-work", "jobwork", "made to order",
        "make to order", "customer specific", "customer-specific", "oem components",
        "precision components", "machined components", "turned components",
        "milled components", "industrial components", "component machining",
        "contract manufacturing", "subcontract machining", "sub-contract machining",
        "shafts", "bushes", "bushings", "sleeves", "flanges", "housings",
        "automotive components", "engineering components", "machine components",
        "precision parts", "customised parts", "customized parts", "machined parts",
        "turned parts", "milled parts", "cnc parts", "cnc components",
        "metal components", "metal parts", "machine parts", "engineered parts",
    )
    drawing_terms = custom_work_terms[:12]
    rfq_terms = (
        "rfq", "request for quotation", "enquiry", "inquiry", "quotation",
        "quote request", "vendor registration", "purchase enquiry", "get a quote",
    )
    manufacturing_terms = (
        "manufacturer", "manufacturing", "machining facility", "machine shop",
        "manufactures", "manufactured", "production facility", "components manufacturer",
        "our factory", "factory", "plant", "production unit", "machining services",
        "precision engineering", "cnc workshop", "machining workshop",
    )

    for candidate in candidates:
        text = _candidate_evidence_text(candidate)
        processes = _candidate_processes(text)

        if any(keyword in text for keyword in DISQUALIFY_KEYWORDS):
            rejected += 1
            continue

        has_cnc = bool(processes) or any(
            term in text for term in (
                "cnc machining", "cnc machined", "precision machining",
                "machined components", "cnc machine shop", "cnc machine",
            )
        )
        has_manufacturing = any(term in text for term in manufacturing_terms)
        has_drawing = any(term in text for term in drawing_terms)
        has_custom_work = any(term in text for term in custom_work_terms)
        has_rfq = any(term in text for term in rfq_terms)

        # Directories, resellers and dealers remain excluded separately.
        if not (has_cnc and has_manufacturing and has_custom_work):
            rejected += 1
            continue

        emails = [
            str(value).strip().lower()
            for value in (candidate.get("emails") or [])
            if re.fullmatch(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+", str(value).strip())
        ]
        email_value = emails[0] if emails else ""
        phones = [
            str(value).strip()
            for value in (candidate.get("phones") or [])
            if re.search(r"\d{7,}", str(value))
        ]
        phone_value = phones[0] if phones else ""
        locations = _candidate_locations(text)
        pages_scanned = int(candidate.get("pages_scanned", 0) or 0)

        score = 30
        score += 20 if has_cnc else 0
        score += 15 if has_manufacturing else 0
        score += 12 if has_custom_work else 0
        score += 5 if len(processes) >= 2 else (3 if processes else 0)
        score += 4 if has_rfq else 0
        score += 3 if email_value else 0
        score += 2 if phone_value else 0
        score += 3 if locations else 0
        score += 2 if pages_scanned >= 2 else 0
        score = min(99, score)

        if score < MIN_QUALIFY_SCORE:
            rejected += 1
            continue

        website_name = _candidate_company_name(candidate, allow_domain_fallback=False)
        domain = normalize_domain(candidate.get("domain", ""))
        website = candidate.get("url") or ("https://" + domain if domain else "")
        name = website_name or _domain_company_name(domain)
        name_basis = (
            "Website title/headings"
            if website_name
            else "Provisional first-party domain brand; legal entity name not confirmed"
        )

        if not name or _company_name_is_generic(name) or not domain or not website:
            rejected += 1
            continue

        drawing_status = (
            "Website evidence: customer drawing / build-to-print / drawing-to-spec references"
            if has_drawing else
            "Not explicitly published; custom CNC/component manufacturing evidence found"
        )
        rfq_status = (
            "Website evidence: RFQ / enquiry / quotation references"
            if has_rfq else
            "Not verified from public website; confirm RFQ frequency directly"
        )

        eligible.append({
            "domain": domain,
            "company_name": name,
            "company_name_basis": name_basis,
            "website": website,
            "location": (
                ", ".join(locations) + " (mentioned on website; address not confirmed), India"
                if locations else "India (city/address not verified)"
            ),
            "industry": "CNC Precision Machining & Engineering",
            "employee_size": "Not verified from public website",
            "cnc_processes": ", ".join(processes) if processes else "CNC machining (process detail not verified)",
            "what_they_make": "Custom CNC machined / precision components; exact part family to be confirmed",
            "drawing_based_work": drawing_status,
            "rfq_activity": rfq_status,
            "costing_workflow": "Not verified; confirm current drawing-estimation workflow with the company",
            "decision_maker": "Not verified",
            "linkedin": candidate.get("linkedin") or "Not verified",
            "email": email_value or "Not verified",
            "phone": phone_value or "Not verified",
            "lead_score": score,
            "test_1500_potential": "High" if email_value and has_custom_work else "Medium",
            "future_39000_pilot_potential": "High" if has_drawing and has_rfq else "Medium",
            "buying_reason": "Website evidence supports CNC manufacturing and custom/component work. Confirm drawing availability, RFQ frequency and manual costing process directly.",
            "personalization": f"Website evidence indicates {', '.join(processes) if processes else 'CNC machining'} and custom/precision component work.",
            "sources": candidate.get("evidence_urls") or [website],
            "q1_why_share_drawing": "The website indicates CNC custom/component work; ask whether the prospect has a live drawing requiring costing.",
            "q2_why_pay_1500": "Potential fit only; explain the 24-hour costing deliverable and refund condition before asking for payment.",
            "q3_who_to_approach": "Owner / Managing Director / Estimation Head — identity not verified; use the published business contact.",
            "q4_supporting_evidence": " | ".join((candidate.get("evidence_urls") or [website])[:3]),
            "q5_unknown_info": "Monthly RFQ volume, drawing-based order mix, current estimating process, employee count and decision-maker remain unverified.",
            "_deterministic_score": score,
        })

    # De-duplicate by both company identity and website before counting the early-stop target.
    eligible.sort(key=lambda item: item["_deterministic_score"], reverse=True)
    unique = []
    seen_domains = set()
    seen_names = set()
    seen_emails = set()
    for item in eligible:
        domain = normalize_domain(item.get("domain", ""))
        key = normalize_company_key(item.get("company_name", ""))
        email = (item.get("email") or "").strip().lower()
        if (
            not domain or not key
            or domain in seen_domains
            or key in seen_names
            or (email and email != "Not verified" and email in seen_emails)
        ):
            rejected += 1
            continue
        seen_domains.add(domain)
        seen_names.add(key)
        if email and email != "Not verified":
            seen_emails.add(email)
        unique.append(item)
    return unique, rejected

def select_top15_from_250_pool(
    candidates,
    learnings_data,
    target_count=TARGET_QUALIFIED,
):
    """Return the best deterministic CNC prospects; AI is optional and non-gating."""
    if not candidates:
        return [], 0, {
            "companies": [],
            "ai_analysis_available": False,
            "ai_batches_completed": 0,
            "ai_batches_attempted": 0,
        }

    deterministic, rejected = deterministic_strict_qualify(
        candidates,
        target_count=target_count,
    )

    for item in deterministic:
        item["lead_score"] = int(item.get("_deterministic_score", 0))
        item["ai_evidence_review"] = (
            "Deterministic first-party website and business-fit evidence check; "
            "AI review was skipped to keep discovery fast."
        )
        item["ai_reviewed"] = False

    deterministic.sort(
        key=lambda item: item.get("lead_score", 0),
        reverse=True,
    )

    selected = []
    used_domains = set()
    used_names = set()

    # Return the full ranked list so the final Gmail/history checks can backfill
    # a duplicate safely instead of leaving the published batch short of 15.
    for item in deterministic:
        domain = normalize_domain(item.get("domain", ""))
        key = normalize_company_key(item.get("company_name", ""))

        if not domain or not key or domain in used_domains or key in used_names:
            continue

        used_domains.add(domain)
        used_names.add(key)
        selected.append(item)

    metadata = {
        "companies": [],
        "new_notes": [],
        "suggested_query": "",
        "ai_analysis_available": False,
        "ai_batches_completed": 0,
        "ai_batches_attempted": 0,
        "qualification_method": "deterministic website evidence; AI non-required",
    }

    return selected, rejected, metadata

def call_gemini(prompt):
    if not GEMINI_API_KEY:
        return None

    try:
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            "gemini-2.5-flash:generateContent"
        )

        payload = {
            "contents": [
                {
                    "parts": [
                        {"text": prompt}
                    ]
                }
            ],
            "generationConfig": {
                "temperature": 0.1,
                "responseMimeType": "application/json",
            },
        }

        response = requests.post(
            url,
            params={"key": GEMINI_API_KEY},
            json=payload,
            timeout=max(1, min(AI_REQUEST_TIMEOUT_SECONDS, int(time_remaining_seconds()) - 1)),
        )

        response.raise_for_status()

        raw = response.json()["candidates"][0]["content"]["parts"][0]["text"]
        parsed = extract_json_object(raw)

        return parsed if isinstance(parsed, dict) else None

    except Exception as exc:
        print(f"Gemini analysis unavailable: {type(exc).__name__}")
        return None


def call_groq(prompt, api_key, label):
    if not api_key:
        return None

    try:
        url = "https://api.groq.com/openai/v1/chat/completions"

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

        payload = {
            "model": "openai/gpt-oss-120b",
            "messages": [
                {
                    "role": "user",
                    "content": prompt,
                }
            ],
            "temperature": 0.1,
            "response_format": {
                "type": "json_object",
            },
        }

        response = requests.post(
            url,
            headers=headers,
            json=payload,
            timeout=max(1, min(AI_REQUEST_TIMEOUT_SECONDS, int(time_remaining_seconds()) - 1)),
        )

        response.raise_for_status()

        raw = response.json()["choices"][0]["message"]["content"]
        parsed = extract_json_object(raw)

        return parsed if isinstance(parsed, dict) else None

    except Exception as exc:
        print(f"{label} analysis unavailable: {type(exc).__name__}: {exc}")
        return None


def send_telegram_digest(companies, report, today_str):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return

    lines = [
        f"📊 *Orvexa Daily Lead Research ({today_str})*",
        f"Pool Researched: {report['total_researched']}/{TARGET_CANDIDATE_POOL} | "
        f"Qualified: {report['total_qualified']}/{TARGET_QUALIFIED} | "
        f"Duplicates: {report['duplicates_detected']}\n",
    ]

    for index, company in enumerate(
        companies[:TARGET_QUALIFIED],
        start=1,
    ):
        safe_name = str(company.get("company", "Unknown"))[:100].replace("*", "")

        lines.append(
            f"*{index}. {safe_name}* ({company.get('city_state', 'India')}) — "
            f"Score: {company.get('fit_score', 0)}/100\n"
            f"• Email: `{company.get('contact_email', 'Not verified')}`\n"
        )

    try:
        response = requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
            json={
                "chat_id": TELEGRAM_CHAT_ID,
                "text": "\n".join(lines)[:4000],
                "parse_mode": "Markdown",
            },
            timeout=4,
        )

        response.raise_for_status()

    except Exception as exc:
        print(f"Telegram notification skipped: {type(exc).__name__}")


def run_send_approved():
    pending = load_json(PENDING_FILE, [])
    latest = load_json(OUT_FILE, {})
    raw = APPROVED_NUMBERS.strip().upper()
    sent_in_gmail = set(GMAIL_SENT_EMAILS)

    latest_companies = latest.get("companies", []) if isinstance(latest, dict) else []
    if not (
        isinstance(latest_companies, list)
        and len(latest_companies) == TARGET_QUALIFIED
        and latest.get("batch_complete") is True
    ):
        print(
            f"SEND BLOCKED: a complete {TARGET_QUALIFIED}-company batch is not published. "
            "No email was sent."
        )
        return

    # Legacy fallback retained for installations where the pending queue is empty.
    if (
        not pending
        and isinstance(latest, dict)
        and isinstance(latest.get("companies"), list)
    ):
        for company in latest["companies"]:
            address = (company.get("contact_email") or "").strip().lower()

            if "@" in address:
                pending.append({
                    "index": company.get("index"),
                    "company": company.get("company", ""),
                    "contact_email": address,
                    "email_subject": (
                        company.get("email_subject")
                        or f"Costing & weight sheet for {company.get('company', '')} drawings"
                    ),
                    "email_body": company.get("email_body") or "",
                    "sent": company.get("email_status") == "SENT",
                })

    print(
        f"RUN_MODE=send_approved | APPROVED_NUMBERS='{raw}' | "
        f"Queue count: {len(pending)}"
    )

    if not GMAIL_ADDRESS or not GMAIL_APP_PASSWORD:
        raise SystemExit("Gmail SMTP credentials are missing; refusing to send.")

    if not pending:
        print("No pending emails found in queue.")
        return

    if not raw:
        print("APPROVED_NUMBERS is empty; nothing was sent.")
        return

    send_all = raw == "ALL"

    selected_indices = {
        int(value.strip())
        for value in raw.split(",")
        if value.strip().isdigit()
    }

    selected_to_send = []
    already_sent_indices = set()

    for position, item in enumerate(pending, start=1):
        index = (
            item.get("index")
            if item.get("index") is not None
            else position
        )

        recipient = (item.get("contact_email") or "").strip().lower()
        matched = (
            send_all
            or index in selected_indices
            or position in selected_indices
        )

        recipient_domain = (
            normalize_domain(recipient.rsplit("@", 1)[-1])
            if "@" in recipient
            else ""
        )

        if recipient and (
            recipient in sent_in_gmail
            or recipient_domain in GMAIL_SENT_DOMAINS
        ):
            item["sent"] = True
            item["sent_at"] = (
                item.get("sent_at")
                or "Previously found in Gmail Sent"
            )
            already_sent_indices.add(index)
            continue

        if not matched or item.get("sent"):
            continue

        if not re.fullmatch(
            r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+",
            recipient,
        ):
            print(f"SKIPPED -> #{index}: invalid recipient address")
            continue

        subject = (item.get("email_subject") or "").strip()
        body = item.get("email_body") or ""

        if (
            not subject
            or len(subject) > 180
            or "\r" in subject
            or "\n" in subject
            or not isinstance(body, str)
            or not body.strip()
            or len(body) > 12000
        ):
            print(f"SKIPPED -> #{index}: subject/body validation failed")
            continue

        selected_to_send.append((
            index,
            item,
            recipient,
            subject,
            body,
        ))
        if len(selected_to_send) >= max(1, min(MAX_OUTREACH_EMAILS_PER_RUN, TARGET_QUALIFIED)):
            break

    sent_count = 0
    failed_count = 0
    sent_emails = set()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M IST")

    if selected_to_send:
        try:
            with smtplib.SMTP_SSL(
                "smtp.gmail.com",
                465,
                timeout=30,
            ) as smtp:
                smtp.login(GMAIL_ADDRESS, GMAIL_APP_PASSWORD)

                for index, item, recipient, subject, body in selected_to_send:
                    try:
                        message = EmailMessage()
                        message["From"] = GMAIL_ADDRESS
                        message["To"] = recipient
                        message["Subject"] = subject
                        message.set_content(body)

                        smtp.send_message(message)

                        item["sent"] = True
                        item["sent_at"] = now_str
                        sent_emails.add(recipient)
                        sent_count += 1

                        print(
                            f"SENT -> #{index} {item.get('company')} ({recipient})"
                        )

                    except Exception as exc:
                        failed_count += 1
                        print(
                            f"FAILED -> #{index} {item.get('company')}: "
                            f"{type(exc).__name__}"
                        )

        except Exception as exc:
            print(f"SMTP error: {type(exc).__name__}: {exc}")
            raise SystemExit(
                "SMTP connection failed; review Gmail app-password configuration."
            )

    save_json(PENDING_FILE, pending)

    if isinstance(latest, dict) and isinstance(latest.get("companies"), list):
        sent_recipients = sent_in_gmail | sent_emails
        sent_indices = {
            item.get("index")
            for item in pending
            if item.get("sent")
        }

        for company in latest["companies"]:
            address = (company.get("contact_email") or "").strip().lower()

            if (
                company.get("index") in sent_indices
                or (address and address in sent_recipients)
            ):
                company["email_status"] = "SENT"

        latest["last_outreach_sent_count"] = sent_count
        latest["last_outreach_failed_count"] = failed_count
        latest["last_outreach_at"] = now_str
        latest["already_sent_skipped_count"] = len(already_sent_indices)

        save_json(OUT_FILE, latest)

    print(
        f"Approved outreach complete: {sent_count} sent, {failed_count} failed, "
        f"{len(already_sent_indices)} already-sent recipients skipped."
    )


def main():
    global RUN_DEADLINE
    RUN_DEADLINE = time.monotonic() + max(120, RUN_BUDGET_SECONDS)
    print(
        f"Orvexa run budget: {RUN_BUDGET_SECONDS}s; "
        f"research target: {TARGET_CANDIDATE_POOL}; qualification target: {TARGET_QUALIFIED}."
    )

    # Gmail Sent is checked first for both discovery and approved sending.
    gmail_domains, gmail_names, gmail_ok = check_gmail_banned()

    if not gmail_ok:
        raise SystemExit(
            "STOPPED: Gmail Sent-folder duplicate check could not be verified. "
            "Configure GMAIL_ADDRESS and GMAIL_APP_PASSWORD and retry. "
            "No new leads or emails were processed."
        )

    if RUN_MODE == "send_approved":
        persist_gmail_cache()
        run_send_approved()
        return

    seen = {
        normalize_domain(domain)
        for domain in load_json(SEEN_FILE, [])
        if normalize_domain(domain)
    }

    history = load_json(
        HISTORY_FILE,
        {
            "domains": [],
            "company_keys": [],
        },
    )

    history_domains = {
        normalize_domain(domain)
        for domain in history.get("domains", [])
        if normalize_domain(domain)
    }

    history_keys = {
        normalize_company_key(name)
        for name in history.get("company_keys", [])
        if len(normalize_company_key(name)) >= 3
    }

    learnings = load_json(
        LEARNINGS_FILE,
        {
            "notes": [],
            "best_queries": [],
        },
    )
    if not isinstance(learnings, dict):
        learnings = {"notes": [], "best_queries": []}

    # Keep qualified leads from incomplete attempts. They are NOT added to
    # seen/history until a complete 15-company batch is published.
    raw_buffer = learnings.get("prospect_buffer", [])
    if not isinstance(raw_buffer, list):
        raw_buffer = []
    prospect_buffer = [item for item in raw_buffer if isinstance(item, dict)]
    buffered_companies = []
    buffered_domains = set()
    buffered_names = set()
    buffered_emails = set()
    for item in prospect_buffer:
        domain = normalize_domain(item.get("website_link", ""))
        company_item = dict(item)
        company_label = str(company_item.get("company", "")).strip()
        if _company_name_is_generic(company_label):
            replacement_name = _domain_company_name(domain)
            if not replacement_name:
                print(f"Buffer lead removed: generic/location-only name cannot be grounded ({domain}).")
                continue
            company_item["company"] = replacement_name
            company_item["company_name_basis"] = (
                "Provisional first-party domain brand; legal entity name not confirmed"
            )
            print(f"Buffer name normalized from website domain: '{company_label}' -> '{replacement_name}'.")
        key = normalize_company_key(company_item.get("company", ""))
        address = str(company_item.get("contact_email", "")).strip().lower()
        if not domain or not key:
            continue
        if domain in GMAIL_SENT_DOMAINS or key in GMAIL_SENT_COMPANY_NAMES:
            continue
        if address and address != "Not verified" and address in GMAIL_SENT_EMAILS:
            continue
        if domain in buffered_domains or key in buffered_names:
            continue
        if address and address != "Not verified" and address in buffered_emails:
            continue
        buffered_companies.append(company_item)
        buffered_domains.add(domain)
        buffered_names.add(key)
        if address and address != "Not verified":
            buffered_emails.add(address)

    # Save the completed Gmail UID checkpoint immediately; the workflow already commits learnings.json.
    learnings = persist_gmail_cache(learnings)

    # HubSpot is an additional source; Gmail is the mandatory first duplicate check.
    hubspot_domains, hubspot_names, hubspot_ok = check_hubspot_banned()

    dup_verified = gmail_ok

    full_banned_domains = (
        seen
        | history_domains
        | gmail_domains
        | hubspot_domains
        | buffered_domains
    )

    full_banned_names = (
        history_keys
        | gmail_names
        | hubspot_names
        | buffered_names
    )

    extra_queries = learnings.get("best_queries", [])[-5:]
    all_queries = list(dict.fromkeys(extra_queries + SEARCH_QUERIES))

    day_index = datetime.now().timetuple().tm_yday % len(all_queries)
    ordered_queries = all_queries[day_index:] + all_queries[:day_index]

    candidate_pool = []
    used_pool_domains = set()
    already_checked_domains = set()
    total_duplicates_detected = 0
    total_rejected_count = 0
    all_new_notes = []
    all_suggested_queries = []
    round_num = 0
    total_search_results = 0
    consecutive_zero_result_rounds = 0
    search_provider_issue = False

    while (
        len(candidate_pool) < TARGET_CANDIDATE_POOL
        and round_num < MAX_SEARCH_ROUNDS
        and len(already_checked_domains) < MAX_CANDIDATE_SCAN_CAP
        and time_remaining_seconds() > SEARCH_STOP_RESERVE_SECONDS
    ):
        start_index = (round_num * SEARCH_BATCH_SIZE) % len(ordered_queries)

        query_batch = [
            ordered_queries[
                (start_index + offset) % len(ordered_queries)
            ]
            for offset in range(SEARCH_BATCH_SIZE)
        ]

        round_num += 1

        print(
            f"--- Search round {round_num}/{MAX_SEARCH_ROUNDS} | "
            f"Deep-researched pool {len(candidate_pool)}/{TARGET_CANDIDATE_POOL} | "
            f"URLs checked {len(already_checked_domains)}/{MAX_CANDIDATE_SCAN_CAP} ---"
        )

        candidates, duplicate_count, raw_result_count, usable_site_count = collect_candidates(
            full_banned_domains,
            full_banned_names,
            query_batch,
            already_checked_domains,
            max_new_hits=MAX_NEW_HITS_PER_BATCH,
        )

        total_duplicates_detected += duplicate_count
        total_search_results += raw_result_count

        if raw_result_count == 0:
            consecutive_zero_result_rounds += 1
            print(
                f"No search-provider URLs in consecutive round "
                f"{consecutive_zero_result_rounds}/{SEARCH_PROVIDER_ZERO_STOP_ROUNDS}."
            )
            if consecutive_zero_result_rounds >= SEARCH_PROVIDER_ZERO_STOP_ROUNDS:
                search_provider_issue = True
                print(
                    "Stopping discovery early: every search provider returned zero URLs "
                    "for consecutive rounds. Preserving buffer and saving diagnostics."
                )
                break
        else:
            consecutive_zero_result_rounds = 0

        for candidate in candidates:
            domain = candidate.get("domain")

            if not domain or domain in used_pool_domains:
                continue

            if domain in full_banned_domains:
                total_duplicates_detected += 1
                continue

            # Check the company identity as well as the domain against Gmail/CRM history.
            candidate_name = _candidate_company_name(candidate)
            if candidate_name and is_duplicate_entity(
                domain, candidate_name, full_banned_domains, full_banned_names
            ):
                total_duplicates_detected += 1
                continue

            used_pool_domains.add(domain)
            candidate_pool.append(candidate)

            if len(candidate_pool) >= TARGET_CANDIDATE_POOL:
                break

        eligible_now, _ = deterministic_strict_qualify(
            candidate_pool, target_count=TARGET_QUALIFIED
        )
        needed_this_run = max(0, TARGET_QUALIFIED - len(buffered_companies))

        if needed_this_run == 0:
            print("Early stop: the retained buffer already contains a complete 15-company batch.")
            break

        # Mirror the final name/domain/email checks before deciding to stop discovery.
        candidate_map = {item.get("domain"): item for item in candidate_pool}
        final_check_domains = set()
        final_check_names = set()
        final_check_emails = set()
        final_check_ready = 0
        for prospect in eligible_now:
            prospect_domain = normalize_domain(prospect.get("domain") or prospect.get("website") or "")
            prospect_name = str(prospect.get("company_name") or "").strip()
            prospect_key = normalize_company_key(prospect_name)
            source = candidate_map.get(prospect_domain)

            if (
                not source or not prospect_domain or not prospect_name
                or _company_name_is_generic(prospect_name)
                or prospect_domain in full_banned_domains
                or prospect_domain in final_check_domains
                or len(prospect_key) < 3
                or prospect_key in full_banned_names
                or prospect_key in final_check_names
            ):
                continue

            email_values = [
                str(value).strip().lower()
                for value in (source.get("emails") or [])
                if "@" in str(value)
            ]
            prospect_email = email_values[0] if email_values else ""
            email_domain = normalize_domain(prospect_email.rsplit("@", 1)[-1]) if prospect_email else ""
            if prospect_email and (
                prospect_email in GMAIL_SENT_EMAILS
                or prospect_email in buffered_emails
                or prospect_email in final_check_emails
                or email_domain in full_banned_domains
            ):
                continue

            final_check_ready += 1
            final_check_domains.add(prospect_domain)
            final_check_names.add(prospect_key)
            if prospect_email:
                final_check_emails.add(prospect_email)

        required_ready = needed_this_run + max(0, QUALIFICATION_STOP_BUFFER)
        if final_check_ready >= required_ready:
            print(
                f"Early stop: {final_check_ready} new leads passed final duplicate/name/email checks; "
                f"{len(buffered_companies)} valid leads were already buffered."
            )
            break

    if time_remaining_seconds() <= SEARCH_STOP_RESERVE_SECONDS:
        print(
            f"Research time window ended with {len(candidate_pool)} real websites. "
            "Keeping the actual partial pool and moving to qualification/save."
        )

    # AI reviews the collected pool in batches while respecting the run deadline.
    qualified_raw, rejected_count, ai_meta = select_top15_from_250_pool(
        candidate_pool,
        learnings,
        TARGET_QUALIFIED,
    )

    total_rejected_count += rejected_count

    for note in ai_meta.get("new_notes", []):
        if note and note not in all_new_notes:
            all_new_notes.append(note)

    suggested_query = (ai_meta.get("suggested_query") or "").strip()

    if suggested_query:
        all_suggested_queries.append(suggested_query)

    candidate_by_domain = {
        candidate["domain"]: candidate
        for candidate in candidate_pool
    }

    final_companies = []
    pending_queue = []
    used_domains = set()
    used_keys = set()
    used_emails = set()

    max_new_needed = max(0, TARGET_QUALIFIED - len(buffered_companies))
    for item in qualified_raw:
        if len(final_companies) >= max_new_needed or time_remaining_seconds() < 5:
            break

        domain = normalize_domain(
            item.get("domain") or item.get("website") or ""
        )

        company_name = (item.get("company_name") or "").strip()
        company_key = normalize_company_key(company_name)
        source = candidate_by_domain.get(domain)

        if not source or not domain or not company_name:
            continue

        if domain in full_banned_domains or domain in used_domains:
            total_duplicates_detected += 1
            continue

        if (
            len(company_key) < 3
            or company_key in full_banned_names
            or company_key in used_keys
        ):
            total_duplicates_detected += 1
            continue

        email_value = (source.get("emails") or [""])[0]

        if email_value:
            email_value = email_value.strip().lower()
            email_domain = normalize_domain(
                email_value.rsplit("@", 1)[-1]
            )

            if (
                email_value in GMAIL_SENT_EMAILS
                or email_domain in full_banned_domains
                or email_value in used_emails
                or email_value in buffered_emails
            ):
                total_duplicates_detected += 1
                continue
        else:
            email_value = "Not verified"

        phone_value = (source.get("phones") or [""])[0] or "Not verified"
        linkedin_value = source.get("linkedin") or "Not verified"

        drafts = build_exact_outreach_drafts(
            company_name,
            item.get("what_they_make") or "custom CNC machined components",
        )

        score = int(
            item.get("lead_score")
            or item.get("_deterministic_score")
            or 0
        )

        if score < MIN_QUALIFY_SCORE:
            total_rejected_count += 1
            continue

        sources = (
            item.get("sources")
            or source.get("evidence_urls")
            or [source["url"]]
        )

        index = len(final_companies) + 1

        final_record = {
            "index": index,
            "company": company_name,
            "company_name_basis": item.get("company_name_basis", "Website identity; verify legal entity name if not stated"),
            "city_state": item.get(
                "location",
                "India (city not verified)",
            ),
            "industry": item.get(
                "industry",
                "CNC Precision Machining & Engineering",
            ),
            "what_they_make": item.get(
                "what_they_make",
                "Custom CNC machined components; exact part family to be confirmed",
            ),
            "cnc_processes": item.get("cnc_processes", "Not verified"),
            "employee_size": item.get(
                "employee_size",
                "Not verified from public website",
            ),
            "drawing_based_work": item.get(
                "drawing_based_work",
                "Not verified",
            ),
            "rfq_activity": item.get(
                "rfq_activity",
                "Not verified",
            ),
            "costing_workflow": item.get(
                "costing_workflow",
                "Not verified",
            ),
            "decision_maker": "Not verified",
            "linkedin": linkedin_value,
            "contact_email": email_value,
            "contact_whatsapp": phone_value,
            "website_link": source["url"],
            "sources": sources[:8],
            "fit_score": score,
            "test_1500_potential": item.get(
                "test_1500_potential",
                "Medium",
            ),
            "future_39000_pilot_potential": item.get(
                "future_39000_pilot_potential",
                "Medium",
            ),
            "buying_reason": item.get("buying_reason", ""),
            "personalization": item.get("personalization", ""),
            "website_gap": (
                "Confirm monthly RFQ volume, estimation process, and decision-maker during discovery."
            ),
            "fit_reason": (
                f"Evidence score {score}/100 | "
                f"₹1,500 Test: {item.get('test_1500_potential', 'Medium')} | "
                f"₹39k Pilot: {item.get('future_39000_pilot_potential', 'Medium')}"
            ),
            "q1_why_share_drawing": item.get(
                "q1_why_share_drawing",
                "",
            ),
            "q2_why_pay_1500": item.get(
                "q2_why_pay_1500",
                "",
            ),
            "q3_who_to_approach": item.get(
                "q3_who_to_approach",
                "",
            ),
            "q4_supporting_evidence": item.get(
                "q4_supporting_evidence",
                "",
            ),
            "q5_unknown_info": item.get(
                "q5_unknown_info",
                "",
            ),
            "ai_evidence_review": item.get(
                "ai_evidence_review",
                "Not available",
            ),
            "ai_reviewed": bool(item.get("ai_reviewed")),
            "research_pages_scanned": source.get("pages_scanned", 0),
            "duplicate_status": (
                "History + Seen + Gmail Sent checked"
                if dup_verified
                else "Duplicate check pending"
            ),
            "email_subject": drafts["email_subject"],
            "email_body": drafts["email_body"],
            "whatsapp_msg": drafts["whatsapp_msg"],
            "pipeline_stage": "NEW",
            "email_status": "PENDING APPROVAL",
        }

        final_companies.append(final_record)
        used_domains.add(domain)
        used_keys.add(company_key)
        if "@" in email_value:
            used_emails.add(email_value)

        full_banned_domains.add(domain)
        full_banned_names.add(company_key)

        if "@" in email_value:
            pending_queue.append({
                "index": index,
                "company": company_name,
                "contact_email": email_value,
                "email_subject": drafts["email_subject"],
                "email_body": drafts["email_body"],
                "sent": False,
            })

    # Merge previous incomplete leads with this run's new qualified leads.
    # This allows a 13-company run followed by 2 new companies to publish 15.
    new_companies_this_run = len(final_companies)
    final_companies = merge_prospect_batches(
        buffered_companies,
        final_companies,
        TARGET_QUALIFIED,
    )

    # Rebuild the pending email queue from the merged company batch, never just
    # from the latest run's new discoveries.
    pending_queue = []
    for index, company in enumerate(final_companies, start=1):
        company["index"] = index
        address = str(company.get("contact_email", "")).strip().lower()
        if address and address != "Not verified" and "@" in address:
            pending_queue.append({
                "index": index,
                "company": company.get("company", ""),
                "contact_email": address,
                "email_subject": company.get("email_subject", ""),
                "email_body": company.get("email_body", ""),
                "sent": False,
            })

    batch_is_complete = len(final_companies) == TARGET_QUALIFIED
    learnings["prospect_buffer"] = [] if batch_is_complete else final_companies[:TARGET_QUALIFIED]
    learnings["prospect_buffer_updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M IST")
    learnings = persist_gmail_cache(learnings)

    learnings.setdefault("notes", [])
    learnings.setdefault("best_queries", [])

    for note in all_new_notes:
        if note not in learnings["notes"]:
            learnings["notes"].append(note)

    for query in all_suggested_queries:
        if query not in learnings["best_queries"]:
            learnings["best_queries"].append(query)

    learnings["notes"] = learnings["notes"][-40:]
    learnings["best_queries"] = learnings["best_queries"][-15:]

    verified_decision_makers = sum(
        1
        for company in final_companies
        if company.get("decision_maker") not in (None, "", "Not verified")
    )

    verified_emails = sum(
        1
        for company in final_companies
        if (
            company.get("contact_email") not in (None, "", "Not verified")
            and "@" in company.get("contact_email", "")
            and normalize_domain(
                company.get("contact_email", "").rsplit("@", 1)[-1]
            ) not in FREE_EMAIL_DOMAINS
        )
    )

    high_1500 = [
        company["company"]
        for company in final_companies
        if company["test_1500_potential"].lower() == "high"
    ]

    high_39k = [
        company["company"]
        for company in final_companies
        if company["future_39000_pilot_potential"].lower() == "high"
    ]

    top_five = [
        f"{company['company']} ({company['fit_score']}/100)"
        for company in final_companies[:5]
    ]

    pool_note = ""

    if len(final_companies) == TARGET_QUALIFIED:
        pool_note = (
            f"Early stop after {len(candidate_pool)} first-party websites and {round_num} search rounds: "
            f"a complete {TARGET_QUALIFIED}-company qualified shortlist was ready."
        )
    elif len(candidate_pool) < TARGET_CANDIDATE_POOL:
        pool_note = (
            f"Only {len(candidate_pool)} real websites were deeply researched after {round_num} search rounds "
            f"and {len(already_checked_domains)} domain checks. A partial list will not be published."
        )

    daily_report = {
        "target_pool": TARGET_CANDIDATE_POOL,
        "target_qualified": TARGET_QUALIFIED,
        "total_researched": len(candidate_pool),
        "total_qualified": len(final_companies),
        "published_company_count": TARGET_QUALIFIED if len(final_companies) == TARGET_QUALIFIED else 0,
        "buffered_from_previous_runs": len(buffered_companies),
        "newly_qualified_this_run": new_companies_this_run,
        "remaining_to_complete": max(0, TARGET_QUALIFIED - len(final_companies)),
        "total_rejected": total_rejected_count,
        "duplicates_detected": total_duplicates_detected,
        "verified_decision_makers": verified_decision_makers,
        "verified_business_emails": verified_emails,
        "strong_1500_test_companies": high_1500,
        "top_5_prospects": top_five,
        "strong_39000_pilot_companies": high_39k,
        "gmail_duplicate_check": (
            "Verified — Sent folder only"
            if gmail_ok
            else "Unavailable"
        ),
        "hubspot_duplicate_check": (
            "Verified — all available pages"
            if hubspot_ok
            else "Unavailable / not configured"
        ),
        "ai_analysis_available": bool(ai_meta.get("ai_analysis_available")),
        "ai_batches_completed": ai_meta.get("ai_batches_completed", 0),
        "ai_batches_attempted": ai_meta.get("ai_batches_attempted", 0),
        "search_rounds": round_num,
        "search_provider_results": total_search_results,
        "search_provider_issue": search_provider_issue,
        "search_provider_zero_result_rounds": consecutive_zero_result_rounds,
        "unique_domains_checked": len(already_checked_domains),
        "agent_runtime_budget_seconds": RUN_BUDGET_SECONDS,
        "agent_time_remaining_at_report_seconds": round(time_remaining_seconds(), 1),
        "missing_info_and_limitations": (
            f"Gmail Sent-folder duplicate check: {'Active' if gmail_ok else 'Unavailable'} | "
            f"HubSpot read-only: {'Active' if hubspot_ok else 'Unavailable'} | "
            "Decision makers, exact employee count, RFQ volume, and costing workflow are not invented; "
            "they remain marked Not verified until confirmed. " + pool_note
        ).strip(),
    }

    if search_provider_issue:
        provider_note = (
            "Search-provider issue: DDGS multi-engine search and the independent HTML/RSS fallbacks "
            f"returned zero usable URLs in {consecutive_zero_result_rounds} consecutive rounds. "
            "The existing prospect buffer was preserved; no new prospect was fabricated."
        )
        pool_note = (pool_note + " " + provider_note).strip()

    today_str = datetime.now().strftime("%Y-%m-%d %H:%M IST")
    previous_data = load_json(OUT_FILE, {})
    previous_companies = previous_data.get("companies", []) if isinstance(previous_data, dict) else []
    previous_is_complete = (
        isinstance(previous_companies, list)
        and len(previous_companies) == TARGET_QUALIFIED
        and len({normalize_domain(item.get("website_link", "")) for item in previous_companies if isinstance(item, dict)}) == TARGET_QUALIFIED
    )

    # Strict all-or-nothing publication: never replace a complete 15 with 1..14.
    if len(final_companies) != TARGET_QUALIFIED:
        if not previous_is_complete:
            previous_companies = []

        attempt_summary = {
            "status": "incomplete",
            "attempted_at": today_str,
            "qualified_found": len(final_companies),
            "required": TARGET_QUALIFIED,
            "buffered_from_previous_runs": len(buffered_companies),
            "newly_qualified_this_run": new_companies_this_run,
            "remaining_to_complete": max(0, TARGET_QUALIFIED - len(final_companies)),
            "websites_researched": len(candidate_pool),
            "search_rounds": round_num,
            "duplicates_detected": total_duplicates_detected,
            "search_provider_results": total_search_results,
            "search_provider_issue": search_provider_issue,
            "search_provider_zero_result_rounds": consecutive_zero_result_rounds,
            "message": (
                f"Only {len(final_companies)} of {TARGET_QUALIFIED} qualified new companies were found. "
                "No partial company list was published. The previous complete 15-company batch was retained, if available."
            ),
        }

        safe_output = previous_data if isinstance(previous_data, dict) else {}
        safe_output["batch_complete"] = bool(previous_is_complete)
        safe_output["batch_size"] = len(previous_companies)
        safe_output["companies"] = previous_companies
        safe_output["last_attempt"] = attempt_summary

        if not previous_is_complete:
            safe_output["top_3_summary"] = "No complete 15-company batch available"
            safe_output["source_check"] = attempt_summary["message"]
            safe_output["daily_report"] = {
                "target_pool": TARGET_CANDIDATE_POOL,
                "target_qualified": TARGET_QUALIFIED,
                "total_researched": len(candidate_pool),
                "total_qualified": 0,
                "total_rejected": total_rejected_count,
                "duplicates_detected": total_duplicates_detected,
                "gmail_duplicate_check": "Verified — Sent folder only",
                "missing_info_and_limitations": attempt_summary["message"],
            }

        safe_output["buffered_prospect_count"] = len(learnings.get("prospect_buffer", []))
        safe_output["buffered_companies"] = [
            dict(item) for item in learnings.get("prospect_buffer", [])
            if isinstance(item, dict)
        ]
        safe_output["last_attempt"]["buffered_prospect_count"] = len(learnings.get("prospect_buffer", []))
        save_json(LEARNINGS_FILE, learnings)
        save_json(OUT_FILE, safe_output)
        print(attempt_summary["message"])
        print(
            f"Prospect buffer saved: {len(learnings.get('prospect_buffer', []))}/{TARGET_QUALIFIED}. "
            "Seen/history/pending files were not changed because the complete batch is not ready."
        )
        return

    # Only a full merged batch advances history and becomes visible on the dashboard.
    for company in final_companies:
        domain = normalize_domain(company.get("website_link", ""))
        key = normalize_company_key(company.get("company", ""))
        if domain:
            seen.add(domain)
            history_domains.add(domain)
        if key:
            history_keys.add(key)

    learnings["prospect_buffer"] = []
    learnings["prospect_buffer_completed_at"] = today_str
    save_json(SEEN_FILE, sorted(seen))
    save_json(
        HISTORY_FILE,
        {
            "updated_at": today_str,
            "domains": sorted(history_domains),
            "company_keys": sorted(history_keys),
        },
    )
    save_json(LEARNINGS_FILE, learnings)
    save_json(PENDING_FILE, pending_queue)

    save_json(
        OUT_FILE,
        {
            "updated_at": today_str,
            "batch_complete": True,
            "batch_size": TARGET_QUALIFIED,
            "buffered_prospect_count": 0,
            "buffered_companies": [],
            "last_attempt": {
                "status": "complete",
                "attempted_at": today_str,
                "qualified_found": TARGET_QUALIFIED,
                "required": TARGET_QUALIFIED,
                "message": f"Complete batch: {TARGET_QUALIFIED} new companies passed qualification and Gmail/history duplicate checks.",
            },
            "top_3_summary": ", ".join(company["company"] for company in final_companies[:3]),
            "source_check": (
                f"Pool Researched: {len(candidate_pool)}/{TARGET_CANDIDATE_POOL} | "
                f"Qualified: {len(final_companies)}/{TARGET_QUALIFIED} | "
                f"Rejected: {total_rejected_count} | Duplicates: {total_duplicates_detected}"
            ),
            "daily_report": daily_report,
            "companies": final_companies,
        },
    )

    send_telegram_digest(final_companies, daily_report, today_str)

    print(
        f"Daily research complete: exactly {TARGET_QUALIFIED} new qualified companies published "
        f"from {len(candidate_pool)} deeply researched websites. "
        f"Remaining agent time: {time_remaining_seconds():.1f}s."
    )


if __name__ == "__main__":
    main()
