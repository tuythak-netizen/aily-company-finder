"""
Orvexa Automation — evidence-led prospect research and controlled outreach.

Required environment variables:
  GEMINI_API_KEY / GROQ_API_KEY_1 / GROQ_API_KEY_2 (optional AI providers)
  GMAIL_ADDRESS / GMAIL_APP_PASSWORD (optional read-only history + manual send mode)
  TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID (optional digest)
  RUN_MODE=discover|send_approved
  APPROVED_NUMBERS=1,3 (numeric queue indexes only; ALL is intentionally blocked)

This script does not auto-send discovery drafts. Website-discovered emails are not
mailbox-verified; they remain individually pending human approval.
"""
from datetime import datetime, timezone
from email import message_from_bytes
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
SUPPRESSION_FILE = "data/suppression_list.json"
TARGET_COUNT = 15
MIN_FIT_SCORE = 60
MIN_RFQ_SCORE = 55

BASE_QUERIES = [
    '"heavy fabrication" machining manufacturer India OEM',
    '"structural steel fabrication" "heavy engineering" India manufacturer',
    '"welded machined assemblies" industrial equipment India',
    '"ISO 3834" OR "EN 1090" steel fabrication India manufacturer',
    '"process skid" OR "base frame" OR "pressure vessel" fabrication India',
    '"heavy steel fabrication" NDT machining India manufacturer',
    '"material handling" crane mining equipment fabrication India OEM',
    '"custom heavy fabrication" machining India manufacturer',
    '"S355" structural steel welded assemblies India',
    '"power plant" OR "cement plant" heavy fabrication machining India',
    '"large component machining" heavy fabrication India',
    '"build to print" fabrication machining India OEM supplier',
]

BLOCKED_DOMAINS = [
    "indiamart", "justdial", "tradeindia", "exportersindia", "linkedin",
    "facebook", "instagram", "youtube", "wikipedia", "sulekha", "yellowpages",
    "glassdoor", "ambitionbox", "zaubacorp", "tofler", "amazon", "flipkart",
    "naukri.com", "indeed.com", "shine.com", "alibaba", "globalsources",
    "europages", "kompass", "thomasnet", "dnb.com", "zoominfo", "crunchbase",
    "tracxn", "pitchbook", "fundoodata", "companycheck", "allindiafacts",
    "quickcompany", "falconebiz", "cleartax", "vakilsearch",
]
DISQUALIFY_KEYWORDS = [
    "injection mould", "mould maker", "plastic mould", "mobile accessories",
    "distributor", "authorized dealer", "stockist", "pure trader", "importer",
]
JUNK_EMAIL_TOKENS = [
    "example.com", "sentry.io", "wixpress", "wordpress", "schema.org",
    "cloudflare", "yourdomain", "email.com", "domain.com", ".png", ".jpg",
    ".jpeg", ".svg", ".webp", ".gif", ".css", ".js",
]
DEEP_PATHS = [
    "/contact", "/contact-us", "/about", "/about-us", "/products",
    "/capabilities", "/infrastructure", "/facilities", "/quality",
    "/clients", "/enquiry", "/machines", "/industries",
]
GENERIC_MAIL_DOMAINS = {
    "gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "rediffmail.com",
}

def now_stamp():
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %Z")

def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError, OSError):
