from datetime import datetime
import json
import os
from urllib.parse import urlparse
from ddgs import DDGS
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


def fallback_from_search(raw_results, seen_keys, query_used):
  items = []
  for r in raw_results:
    title = (r.get("title") or "").strip()
    href = (r.get("href") or "").strip()
    body = (r.get("body") or "").strip()
    key = (href or title).lower()
    if not key or key in seen_keys:
      continue

    domain = urlparse(href).netloc.replace("www.", "")
    city_guess = query_used.split(" in ")[-1] if " in " in query_used else "India"
    items.append({
        "company_name": title[:90] or domain,
        "website": href,
        "city": city_guess,
        "specialty": body[:140],
    })
    if len(items) >= TARGET_COUNT:
      break
  return items


def clean_with_ai(raw_results, seen_keys, query_used):
  if not API_KEY:
    return fallback_from_search(raw_results, seen_keys, query_used)

  prompt = f"""
Extract up to {TARGET_COUNT} real, unique manufacturing/industrial companies from the search results below.
Exclude directories (like IndiaMART, Justdial, TradeIndia, LinkedIn) and exclude any entry in this already-seen list: {list(seen_keys)[-100:]}.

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
    resp = requests.post(BASE_URL, headers=headers, json=payload, timeout=45)
    resp.raise_for_status()
    content = resp.json()["choices"][0]["message"]["content"].strip()
    if content.startswith("```"):
      parts = content.split("```")
      content = parts[1] if len(parts) > 1 else content
      if content.startswith("json"):
        content = content[4:]
    parsed = json.loads(content.strip())
    if isinstance(parsed, list) and parsed:
      return parsed
  except Exception as exc:
    print(f"AI step skipped due to API issue ({exc}). Using search fallback.")

  return fallback_from_search(raw_results, seen_keys, query_used)


def main():
  seen = set(load_json(SEEN_FILE, []))
  day_idx = datetime.now().timetuple().tm_yday % len(QUERIES)
  ordered_queries = QUERIES[day_idx:] + QUERIES[:day_idx]
  active_query = ordered_queries[0]

  raw_results = []
  with DDGS() as ddgs:
    for q in ordered_queries:
      active_query = q
      for r in ddgs.text(q, max_results=25):
        href = (r.get("href") or "").lower()
        if any(
            bad in href
            for bad in ["indiamart", "justdial", "tradeindia", "linkedin"]
        ):
          continue
        if href and href not in seen:
          raw_results.append(r)
      if len(raw_results) >= 35:
        break

  companies = clean_with_ai(raw_results, seen, active_query)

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
