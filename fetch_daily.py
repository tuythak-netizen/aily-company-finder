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

QUERIES = [
    "heavy fabrication companies in Ahmedabad GIDC",
    "precision CNC machining manufacturers Pune",
    "industrial automation companies Mumbai",
    "sheet metal fabrication suppliers Vadodara",
    "custom machinery manufacturers Rajkot",
    "industrial engineering companies Chennai",
    "metal fabrication and machining Bengaluru",
    "process equipment manufacturers Surat",
]

SEED_COMPANIES = [
    {
        "company_name": "Larsen & Toubro Heavy Engineering",
        "website": "https://www.larsentoubro.com",
        "city": "Mumbai / Vadodara",
        "specialty": "Heavy fabrication and process equipment",
    },
    {
        "company_name": "Bharat Forge Limited",
        "website": "https://www.bharatforge.com",
        "city": "Pune",
        "specialty": "Forging and precision machined components",
    },
    {
        "company_name": "Thermax Limited",
        "website": "https://www.thermaxglobal.com",
        "city": "Pune",
        "specialty": "Industrial boilers, heat recovery, and engineering",
    },
    {
        "company_name": "ISGEC Heavy Engineering",
        "website": "https://www.isgec.com",
        "city": "Noida / Yamunanagar",
        "specialty": "Heavy fabrication, presses, and industrial machinery",
    },
    {
        "company_name": "Elecon Engineering Company",
        "website": "https://www.elecon.com",
        "city": "Vallabh Vidyanagar / Anand",
        "specialty": "Industrial gearboxes and material handling equipment",
    },
    {
        "company_name": "Jyoti CNC Automation",
        "website": "https://www.jyoti.co.in",
        "city": "Rajkot",
        "specialty": "CNC turning centers and machining centers",
    },
    {
        "company_name": "Macpower CNC Machines",
        "website": "https://www.macpowercnc.com",
        "city": "Rajkot",
        "specialty": "CNC machines and precision industrial automation",
    },
    {
        "company_name": "Kirloskar Pneumatic Company",
        "website": "https://www.kirloskarpneumatic.com",
        "city": "Pune",
        "specialty": "Air compressors and industrial systems",
    },
    {
        "company_name": "Walchandnagar Industries",
        "website": "https://www.walchand.com",
        "city": "Pune / Walchandnagar",
        "specialty": "Heavy engineering and custom fabrication",
    },
    {
        "company_name": "Gala Precision Engineering",
        "website": "https://www.galagroup.com",
        "city": "Palghar / Mumbai",
        "specialty": "Precision engineering components and springs",
    },
    {
        "company_name": "SLK Software & Industrial Automation",
        "website": "https://www.slkgroup.com",
        "city": "Bengaluru",
        "specialty": "Enterprise and industrial engineering solutions",
    },
    {
        "company_name": "Godrej Enterprises Group",
        "website": "https://www.godrej.com",
        "city": "Mumbai",
        "specialty": "Precision engineering, aerospace, and industrial systems",
    },
    {
        "company_name": "Pennar Industries",
        "website": "https://www.pennarindia.com",
        "city": "Hyderabad",
        "specialty": "Steel profiles, sheet metal, and engineered products",
    },
    {
        "company_name": "Crompton Greaves Consumer & Industrial",
        "website": "https://www.cgpower.com",
        "city": "Mumbai",
        "specialty": "Industrial motors, transformers, and switchgear",
    },
    {
        "company_name": "AIA Engineering",
        "website": "https://www.aiaengineering.com",
        "city": "Ahmedabad",
        "specialty": "High chrome grinding media and wear castings",
    },
    {
        "company_name": "Electrotherm (India) Limited",
        "website": "https://www.electrotherm.com",
        "city": "Ahmedabad",
        "specialty": "Induction furnaces and heavy engineering equipment",
    },
    {
        "company_name": "Anup Engineering",
        "website": "https://www.anupengg.com",
        "city": "Ahmedabad",
        "specialty": "Heat exchangers, vessels, and heavy fabrication",
    },
    {
        "company_name": "Patel Airtemp (India)",
        "website": "https://www.patelairtemp.com",
        "city": "Ahmedabad",
        "specialty": "Heat exchangers and industrial cooling equipment",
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


def fetch_ddgs_results(ordered_queries):
  raw_results = []
  if DDGS is None:
    return raw_results

  for q in ordered_queries:
    try:
      with DDGS(timeout=15) as ddgs:
        for r in ddgs.text(q, max_results=15):
          href = (r.get("href") or "").strip()
          href_l = href.lower()
          if not href_l:
            continue
          if any(
              bad in href_l
              for bad in ["indiamart", "justdial", "tradeindia", "linkedin"]
          ):
            continue
          raw_results.append(r)
      if len(raw_results) >= 25:
        break
    except Exception as exc:
      print(f"Search skipped for query '{q}': {exc}")
      continue

  return raw_results


def clean_with_ai(raw_results, seen_keys, query_used):
  if not API_KEY or not raw_results:
    return []

  prompt = f"""
Extract up to {TARGET_COUNT} real, unique manufacturing/industrial companies from the search results below.
Exclude directories (like IndiaMART, Justdial, TradeIndia, LinkedIn) and exclude any entry in this already-seen list: {list(seen_keys)[-100:]}.

Return ONLY a valid JSON array of objects with keys:
"company_name", "website", "city", "specialty"

Search Results:
{json.dumps(raw_results[:20], ensure_ascii=False)}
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
    print(f"AI formatting skipped: {exc}")

  return []


def main():
  seen = set(load_json(SEEN_FILE, []))
  day_idx = datetime.now().timetuple().tm_yday % len(QUERIES)
  ordered_queries = QUERIES[day_idx:] + QUERIES[:day_idx]
  active_query = ordered_queries[0]
  today = datetime.now().strftime("%Y-%m-%d")

  raw_results = fetch_ddgs_results(ordered_queries)
  ai_companies = clean_with_ai(raw_results, seen, active_query)

  final_list = []

  def add_company(item, default_city="India"):
    if len(final_list) >= TARGET_COUNT:
      return
    name = (item.get("company_name") or item.get("title") or "").strip()
    site = (item.get("website") or item.get("href") or "").strip()
    city = (item.get("city") or default_city).strip()
    spec = (item.get("specialty") or item.get("body") or "").strip()[:140]
    key = (site or name).lower()
    if not key or key in seen:
      return
    seen.add(key)
    final_list.append({
        "date": today,
        "company_name": name[:90] or urlparse(site).netloc,
        "website": site,
        "city": city,
        "specialty": spec,
    })

  for c in ai_companies:
    add_company(c, active_query.split(" in ")[-1])

  for r in raw_results:
    add_company(r, active_query.split(" in ")[-1])

  # Agar live search block ho ya kam results milein to seed companies se 15 poore karein
  for s in SEED_COMPANIES:
    if len(final_list) >= TARGET_COUNT:
      break
    add_company(s, s.get("city", "India"))

  save_json(SEEN_FILE, sorted(list(seen)))
  save_json(LATEST_FILE, {"updated_at": today, "companies": final_list})
  print(f"Saved {len(final_list)} new companies for {today}")


if __name__ == "__main__":
  main()
