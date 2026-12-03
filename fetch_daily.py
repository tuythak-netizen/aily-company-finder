from datetime import datetime
import json
import os
from urllib.parse import urlparse
import requests

try:
  from ddgs import DDGS
except ImportError:
  DDGS = None

API_KEY = os.getenv("EXPLABS_API_KEY", "")
BASE_URL = "https://api.experientiallabs.ai/v1/chat/completions"
MODEL = "gpt-6-luna"

SEEN_FILE = "data/seen_companies.json"
LATEST_FILE = "data/latest.json"
TARGET_COUNT = 15

# Sirf CNC aur Manufacturing focused searches
QUERIES = [
    "CNC machining manufacturing companies in Pune",
    "CNC turning and VMC job work manufacturers Ahmedabad",
    "precision CNC component manufacturers Rajkot",
    "industrial manufacturing and CNC machining Bengaluru",
    "CNC machine shop and metal manufacturing Coimbatore",
    "precision engineering and CNC manufacturing Chennai",
    "CNC machined parts manufacturers Faridabad",
    "sheet metal and CNC manufacturing companies Vadodara",
    "CNC precision engineering manufacturers Mumbai",
    "industrial CNC component manufacturers Ludhiana",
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

# Backup real CNC & Manufacturing companies (sabki official website ke saath)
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


def fetch_ddgs_results(ordered_queries):
  raw_results = []
  if DDGS is None:
    return raw_results

  for q in ordered_queries:
    try:
      with DDGS(timeout=15) as ddgs:
        for r in ddgs.text(q, max_results=20):
          href = (r.get("href") or "").strip()
          if is_valid_company_site(href):
            raw_results.append(r)
      if len(raw_results) >= 30:
        break
    except Exception as exc:
      print(f"Search skipped for '{q}': {exc}")
      continue
  return raw_results


def clean_with_ai(raw_results, seen_domains):
  if not API_KEY or not raw_results:
    return []

  prompt = f"""
Extract up to {TARGET_COUNT} real, unique CNC machining or industrial manufacturing companies from the search results below.
Rules:
1. Every company MUST have its official website URL (http/https).
2. Exclude directories, marketplaces, social media, and already-seen domains: {list(seen_domains)[-100:]}.

Return ONLY a valid JSON array of objects with keys:
"company_name", "website", "city", "specialty"

Search Results:
{json.dumps(raw_results[:25], ensure_ascii=False)}
"""
  headers = {
      "Authorization": f"Bearer {API_KEY}",
      "Content-Type": "application/json",
  }
  payload = {
      "model": MODEL,
      "messages": [{"role": "user", "content": prompt}],
      "temperature": 0.2,
  }

  try:
    resp = requests.post(BASE_URL, headers=headers, json=payload, timeout=30)
    resp.raise_for_status()
    content = resp.json()["choices"][0]["message"]["content"].strip()
    if content.startswith("```"):
      parts = content.split("```")
      content = parts[1] if len(parts) > 1 else content
      if content.startswith("json"):
        content = content[4:]
    parsed = json.loads(content.strip())
    if isinstance(parsed, list):
      return parsed
  except Exception as exc:
    print(f"AI step skipped: {exc}")

  return []


def main():
  seen = set(load_json(SEEN_FILE, []))
  day_idx = datetime.now().timetuple().tm_yday % len(QUERIES)
  ordered_queries = QUERIES[day_idx:] + QUERIES[:day_idx]
  active_query = ordered_queries[0]
  today = datetime.now().strftime("%Y-%m-%d")

  raw_results = fetch_ddgs_results(ordered_queries)
  ai_companies = clean_with_ai(raw_results, seen)

  final_list = []

  def add_company(item, default_city="India"):
    if len(final_list) >= TARGET_COUNT:
      return
    site_raw = (item.get("website") or item.get("href") or "").strip()
    if not is_valid_company_site(site_raw):
      return

    site = clean_url(site_raw)
    domain_key = urlparse(site).netloc.lower().replace("www.", "")
    if not domain_key or domain_key in seen:
      return

    name = (item.get("company_name") or item.get("title") or "").strip()
    name = name.split("|")[0].split(" - ")[0].strip()[:80] or domain_key
    city = (item.get("city") or default_city).strip()
    spec = (item.get("specialty") or item.get("body") or "").strip()[:140]

    seen.add(domain_key)
    final_list.append({
        "date": today,
        "company_name": name,
        "website": site,
        "city": city,
        "specialty": spec or "CNC & Industrial Manufacturing",
    })

  for c in ai_companies:
    add_company(c, active_query.split(" in ")[-1])

  for r in raw_results:
    add_company(r, active_query.split(" in ")[-1])

  for s in SEED_COMPANIES:
    if len(final_list) >= TARGET_COUNT:
      break
    add_company(s, s.get("city", "India"))

  save_json(SEEN_FILE, sorted(list(seen)))
  save_json(LATEST_FILE, {"updated_at": today, "companies": final_list})
  print(f"Saved {len(final_list)} CNC/Manufacturing companies for {today}")


if __name__ == "__main__":
  main()
