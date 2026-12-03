import json
import os
import pandas as pd
import streamlit as st

st.set_page_config(page_title="Daily 15 Companies", layout="wide")
st.title("Daily 15 New Companies Finder")

LATEST_FILE = "data/latest.json"

if not os.path.exists(LATEST_FILE):
  st.info(
      "Abhi tak koi data nahi aaya hai. GitHub Actions se pehla run chalayein."
  )
else:
  with open(LATEST_FILE, "r", encoding="utf-8") as f:
    payload = json.load(f)

  st.caption(f"Last Updated: **{payload.get('updated_at', 'N/A')}**")
  df = pd.DataFrame(payload.get("companies", []))

  if df.empty:
    st.warning("Aaj koi nayi company nahi mili.")
  else:
    search = st.text_input("Filter by name, city, or specialty:")
    if search:
      mask = df.apply(
          lambda row: row.astype(str).str.contains(search, case=False).any(),
          axis=1,
      )
      df = df[mask]

    st.dataframe(df, use_container_width=True)

    csv = df.to_csv(index=False).encode("utf-8")
    st.download_button(
        label="Download CSV",
        data=csv,
        file_name=f"companies_{payload.get('updated_at', 'today')}.csv",
        mime="text/csv",
    )
