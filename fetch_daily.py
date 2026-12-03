from datetime import datetime
import json
import os
from duckduckgo_search import DDGS
import requests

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


def clean_with_ai(raw_results, seen_names):
  if not API_KEY:
    return [
        {
            "company_name": r.get("title", ""),
            "website": r.get("href", ""),
            "city": "India",
            "specialty": r.get("body", "")[:120],
        }
        for r in raw_results[:TARGET_COUNT]
    ]

  prompt = f"""
Extract up to {TARGET_COUNT} real, unique manufacturing/industrial companies from the search results below.
Exclude directories (like IndiaMART, Justdial, TradeIndia, LinkedIn) and exclude any company in this already-seen list: {list(seen_names)[-100:]}.

Return ONLY a valid JSON array of objects with keys:
"company_name", "website", "city", "specialty"

Search Results:
{json.dumps(raw_results, ensure_ascii=False)}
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
  resp = requests.post(BASE_URL, headers=headers, json=payload, timeout=45)
  resp.raise_for_status()
  content = resp.json()["choices"][0]["message"]["content"].strip()

  if content.startswith("```"):
    content = content.split("```")[1]
    if content.startswith("json"):
      content = content[4:]
  return json.loads(content.strip())


def main():
  seen = set(load_json(SEEN_FILE, []))
  day_idx = datetime.now().timetuple().tm_yday % len(QUERIES)
  ordered_queries = QUERIES[day_idx:] + QUERIES[:day_idx]

  raw_results = []
  with DDGS() as ddgs:
    for q in ordered_queries:
      for r in ddgs.text(q, max_results=20):
        href = (r.get("href") or "").lower()
        if any(
            bad in href
            for bad in ["indiamart", "justdial", "tradeindia", "linkedin"]
        ):
          continue
        if href not in seen:
          raw_results.append(r)
      if len(raw_results) >= 40:
        break

  companies = clean_with_ai(raw_results, seen)

  final_list = []
  today = datetime.now().strftime("%Y-%m-%d")
  for c in companies:
    key = (c.get("website") or c.get("company_name") or "").strip().lower()
    if not key or key in seen:
      continue
    seen.add(key)
    c["date"] = today
    final_list.append(c)
    if len(final_list) >= TARGET_COUNT:
      break

  save_json(SEEN_FILE, sorted(list(seen)))
  save_json(LATEST_FILE, {"updated_at": today, "companies": final_list})
  print(f"Saved {len(final_list)} new companies for {today}")


if __name__ == "__main__":
  main()
