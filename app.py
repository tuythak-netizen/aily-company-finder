from datetime import datetime
import json
import os
from urllib.parse import urlparse
import pandas as pd
import streamlit as st

try:
  from ddgs import DDGS
except ImportError:
  DDGS = None

st.set_page_config(
    page_title="CNC & Manufacturing Finder",
    page_icon="🏭",
    layout="centered",
)

st.title("🏭 CNC & Manufacturing Finder")

SEEN_FILE = "data/seen_companies.json"
LATEST_FILE = "data/latest.json"
TARGET_COUNT = 15

QUERIES = [
    "CNC machining manufacturing companies in Pune",
    "CNC turning and VMC job work manufacturers Ahmedabad",
    "precision CNC component manufacturers Rajkot",
    "industrial manufacturing and CNC machining Bengaluru",
    "CNC machine shop and metal manufacturing Coimbatore",
    "precision engineering and CNC manufacturing Chennai",
    "CNC machined parts manufacturers Faridabad",
    "sheet metal and CNC manufacturing companies Vadodara",
]

BLOCKED_DOMAINS = [
    "indiamart",
    "justdial",
    "tradeindia",
    "linkedin",
    "facebook",
    "instagram",
    "youtube",
    "wikipedia",
    "exportersindia",
    "sulekha",
    "yellowpages",
    "glassdoor",
    "ambitionbox",
    "zaubacorp",
    "tofler",
    "amazon",
    "flipkart",
]

SEED_COMPANIES = [
    {
        "company_name": "Jyoti CNC Automation Ltd",
        "website": "https://www.jyoti.co.in",
        "city": "Rajkot",
        "specialty": "CNC turning centers, VMC, and 5-axis machining centers",
    },
    {
        "company_name": "Macpower CNC Machines Ltd",
        "website": "https://www.macpowercnc.com",
        "city": "Rajkot",
        "specialty": "CNC turning, VMC, HMC, and precision manufacturing",
    },
    {
        "company_name": "Ace Micromatic Group",
        "website": "https://www.acemicromatic.net",
        "city": "Bengaluru",
        "specialty": "CNC lathes, machining centers, and grinding machines",
    },
    {
        "company_name": "Bharat Fritz Werner (BFW)",
        "website": "https://www.bfwindia.com",
        "city": "Bengaluru",
        "specialty": "CNC machining centers and industrial manufacturing",
    },
    {
        "company_name": "Lakshmi Machine Works (LMW)",
        "website": "https://www.lmwglobal.com",
        "city": "Coimbatore",
        "specialty": "CNC turning centers and precision machining systems",
    },
    {
        "company_name": "Cosmos Impex India Pvt Ltd",
        "website": "https://www.cosmos.in",
        "city": "Vadodara",
        "specialty": "CNC machining centers and vertical turning lathes",
    },
    {
        "company_name": "Lokesh Machines Limited",
        "website": "https://www.lokeshmachines.com",
        "city": "Hyderabad",
        "specialty": "CNC machines and precision machined auto components",
    },
    {
        "company_name": "MTAB Engineers Pvt Ltd",
        "website": "https://www.mtab.in",
        "city": "Chennai",
        "specialty": "CNC milling, turning machines, and robotics",
    },
    {
        "company_name": "Gala Precision Engineering Ltd",
        "website": "https://www.galagroup.com",
        "city": "Mumbai / Palghar",
        "specialty": "Precision CNC machined components and industrial fasteners",
    },
    {
        "company_name": "Bharat Forge Limited",
        "website": "https://www.bharatforge.com",
        "city": "Pune",
        "specialty": "Heavy forging and precision CNC machined components",
    },
    {
        "company_name": "Sansera Engineering Limited",
        "website": "https://www.sansera.in",
        "city": "Bengaluru",
        "specialty": "High-precision CNC machined automotive and aerospace parts",
    },
    {
        "company_name": "Maini Precision Products",
        "website": "https://www.mainiprecision.com",
        "city": "Bengaluru",
        "specialty": "Precision CNC machined components and assemblies",
    },
    {
        "company_name": "Endurance Technologies Ltd",
        "website": "https://www.endurancegroup.com",
        "city": "Aurangabad / Pune",
        "specialty": "Aluminium die casting and CNC machined components",
    },
    {
        "company_name": "Craftsman Automation Limited",
        "website": "https://www.craftsmanautomation.com",
        "city": "Coimbatore",
        "specialty": "Precision CNC machining and industrial engineering",
    },
    {
        "company_name": "Rico Auto Industries Ltd",
        "website": "https://www.ricoauto.in",
        "city": "Gurugram",
        "specialty": "High-precision CNC machined ferrous & aluminium components",
    },
    {
        "company_name": "Sundram Fasteners Limited",
        "website": "https://www.sundram.com",
        "city": "Chennai",
        "specialty": "Precision forged and CNC machined engineering parts",
    },
    {
        "company_name": "Rolex Rings Limited",
        "website": "https://www.rolexrings.com",
        "city": "Rajkot",
        "specialty": "Forged and CNC machined bearing rings and auto parts",
    },
    {
        "company_name": "Harsha Engineers International",
        "website": "https://www.harshaengineers.com",
        "city": "Ahmedabad",
        "specialty": "Precision bearing cages and stamped/machined components",
    },
    {
        "company_name": "Anup Engineering Limited",
        "website": "https://www.anupengg.com",
        "city": "Ahmedabad",
        "specialty": "Heavy engineering, vessels, and precision fabrication",
    },
    {
        "company_name": "ISGEC Heavy Engineering",
        "website": "https://www.isgec.com",
        "city": "Noida / Yamunanagar",
        "specialty": "Heavy manufacturing, presses, and industrial machinery",
    },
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


def is_valid_company_site(url):
  if not url or not url.startswith(("http://", "https://")):
    return False
  domain = urlparse(url).netloc.lower()
  if not domain or "." not in domain:
    return False
  return not any(bad in domain for bad in BLOCKED_DOMAINS)


def clean_url(url):
  parsed = urlparse(url.strip())
  return f"{parsed.scheme}://{parsed.netloc}"


def fetch_15_new_companies():
  seen = set(load_json(SEEN_FILE, []))
  now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
  day_idx = datetime.now().timetuple().tm_yday % len(QUERIES)
  ordered_queries = QUERIES[day_idx:] + QUERIES[:day_idx]

  new_list = []

  def try_add(name_raw, site_raw, city_val, spec_val):
    if len(new_list) >= TARGET_COUNT:
      return
    if not is_valid_company_site(site_raw):
      return
    site = clean_url(site_raw)
    domain_key = urlparse(site).netloc.lower().replace("www.", "")
    if not domain_key or domain_key in seen:
      return

    name = (
        (name_raw or "").split("|")[0].split(" - ")[0].strip()[:80]
        or domain_key
    )
    seen.add(domain_key)
    new_list.append({
        "fetched_at": now_str,
        "company_name": name,
        "website": site,
        "city": (city_val or "India").strip(),
        "specialty": (spec_val or "CNC & Industrial Manufacturing").strip()[
            :140
        ],
    })

  if DDGS is not None:
    for q in ordered_queries:
      if len(new_list) >= TARGET_COUNT:
        break
      city_guess = q.split(" in ")[-1] if " in " in q else "India"
      try:
        with DDGS(timeout=12) as ddgs:
          for r in ddgs.text(q, max_results=15):
            try_add(r.get("title"), r.get("href"), city_guess, r.get("body"))
            if len(new_list) >= TARGET_COUNT:
              break
      except Exception:
        continue

  for s in SEED_COMPANIES:
    if len(new_list) >= TARGET_COUNT:
      break
    try_add(
        s.get("company_name"),
        s.get("website"),
        s.get("city"),
        s.get("specialty"),
    )

  save_json(SEEN_FILE, sorted(list(seen)))
  payload = {"updated_at": now_str, "companies": new_list}
  save_json(LATEST_FILE, payload)
  return payload


if st.button("🔄 Fetch 15 New Companies Now", use_container_width=True):
  with st.spinner("15 nayi CNC & Manufacturing companies nikaal raha hoon..."):
    payload = fetch_15_new_companies()
  st.success(f"{len(payload.get('companies', []))} nayi companies ready hain!")
elif os.path.exists(LATEST_FILE):
  payload = load_json(LATEST_FILE, {"updated_at": "N/A", "companies": []})
else:
  payload = fetch_15_new_companies()

companies = payload.get("companies", [])
st.caption(
    f"Last Updated: **{payload.get('updated_at', 'N/A')}** | Showing:"
    f" **{len(companies)}**"
)

search = st.text_input("🔍 Search name, city, or CNC work:")
if search:
  q = search.lower()
  companies = [
      c
      for c in companies
      if q in c.get("company_name", "").lower()
      or q in c.get("city", "").lower()
      or q in c.get("specialty", "").lower()
  ]

for idx, c in enumerate(companies, start=1):
  with st.container(border=True):
    st.subheader(f"{idx}. {c.get('company_name', 'Unknown')}")
    st.write(f"📍 **City:** {c.get('city', 'India')}")
    st.write(f"⚙️ **Work:** {c.get('specialty', '')}")
    site = c.get("website", "")
    if site:
      st.link_button("🌐 Open Website", site, use_container_width=True)

if companies:
  df = pd.DataFrame(companies)
  csv = df.to_csv(index=False).encode("utf-8")
  st.download_button(
      label="📥 Download CSV",
      data=csv,
      file_name="cnc_manufacturing_companies.csv",
      mime="text/csv",
      use_container_width=True,
  )
