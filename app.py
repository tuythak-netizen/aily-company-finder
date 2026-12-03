import json
import os
import pandas as pd
import streamlit as st

st.set_page_config(
    page_title="Daily 15 CNC & Manufacturing Companies",
    page_icon="🏭",
    layout="centered",
)

st.title("🏭 Daily 15 CNC & Manufacturing")

LATEST_FILE = "data/latest.json"

if not os.path.exists(LATEST_FILE):
  st.info(
      "Abhi tak data generate nahi hua hai. GitHub Actions mein 'Run workflow'"
      " chalayein."
  )
else:
  with open(LATEST_FILE, "r", encoding="utf-8") as f:
    payload = json.load(f)

  companies = payload.get("companies", [])
  st.caption(
      f"Updated: **{payload.get('updated_at', 'N/A')}** | Total:"
      f" **{len(companies)} Companies**"
  )

  search = st.text_input("🔍 Search company, city, or CNC work:")
  if search:
    q = search.lower()
    companies = [
        c
        for c in companies
        if q in c.get("company_name", "").lower()
        or q in c.get("city", "").lower()
        or q in c.get("specialty", "").lower()
    ]

  if not companies:
    st.warning("Koi matching company nahi mili.")
  else:
    for idx, c in enumerate(companies, start=1):
      with st.container(border=True):
        st.subheader(f"{idx}. {c.get('company_name', 'Unknown')}")
        st.write(f"📍 **City:** {c.get('city', 'India')}")
        st.write(f"⚙️ **Work:** {c.get('specialty', '')}")
        site = c.get("website", "")
        if site:
          st.link_button("🌐 Open Website", site, use_container_width=True)

    df = pd.DataFrame(companies)
    csv = df.to_csv(index=False).encode("utf-8")
    st.download_button(
        label="📥 Download CSV (Excel)",
        data=csv,
        file_name=f"cnc_companies_{payload.get('updated_at', 'today')}.csv",
        mime="text/csv",
        use_container_width=True,
    )
