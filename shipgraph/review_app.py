"""The review page: one case at a time, with the facts, a map, the repairs and a clock.

    uv run --group app streamlit run shipgraph/review_app.py

Every answer is saved at once to build/answers_<reviewer>.csv, so a reviewer can stop and go on later.
The page never says which cases are injected or what the automatic rule and the LLM chose.
"""

import csv
import json
import os
import re
import time
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import streamlit as st

BUILD = Path("build")
FIELDS = ["case_id", "choice", "seconds", "note", "answered_at"]


def answered(path):
    if not path.exists():
        return []
    with open(path, encoding="utf-8", newline="") as f:
        return [r["case_id"] for r in csv.DictReader(f)]


def save(path, row):
    new = not path.exists()
    with open(path, "a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, FIELDS, lineterminator="\n")
        if new:
            w.writeheader()
        w.writerow(row)
        f.flush()
        os.fsync(f.fileno())  # on the disk now, so a power cut cannot take it


st.set_page_config(page_title="Ship graph review", layout="wide")
cases = json.loads((BUILD / "cases.json").read_text(encoding="utf-8"))
reviewer = st.sidebar.text_input("Your short name (letters only)", key="reviewer").strip().lower()
if not re.fullmatch(r"[a-z]{2,20}", reviewer):
    st.title("Who should fix ship data?")
    st.write(
        f"You will see {len(cases)} problems in ship-tracking data from Danish waters on 26 October 2026. "
        "For each one, read the facts and choose the repair you think is right. If the facts do not decide it, "
        "say so: that is a real answer. The time per case is recorded. You can stop at any point and go on later."
    )
    st.info("Enter a short name on the left to start.")
    st.stop()

path = BUILD / f"answers_{reviewer}.csv"
done = answered(path)
left = [c for c in cases if c["case_id"] not in done]
st.sidebar.progress(len(done) / len(cases), text=f"{len(done)} of {len(cases)} answered")
if not left:
    st.success("All cases are answered. Thank you!")
    st.stop()

case = left[0]
clock = f"start_{reviewer}_{case['case_id']}"
if st.sidebar.button("Take a break"):
    st.session_state["paused"] = True
if st.session_state.get("paused"):
    # The clock of the open case starts again after the break
    st.session_state.pop(clock, None)
    st.info("Paused. The case is hidden while the clock is stopped.")
    if st.button("Continue"):
        st.session_state["paused"] = False
        st.rerun()
    st.stop()
st.session_state.setdefault(clock, time.time())

st.subheader(case["question"])
facts, side = st.columns([3, 2])
facts.markdown("\n".join(f"- {f}" for f in case["facts"]))
if case["points"]:
    side.map(pd.DataFrame(case["points"]), latitude="lat", longitude="lon", size=5000, zoom=5)
    side.caption("Places on the map: " + "; ".join(p["label"] for p in case["points"]))
with st.form(case["case_id"], clear_on_submit=True):
    texts = {o["id"]: o["text"] for o in case["options"]}
    choice = st.radio("Which repair is right?", list(texts), format_func=texts.get, index=None)
    note = st.text_input("Why? (optional)")
    if st.form_submit_button("Save and go on"):
        if choice is None:
            st.warning("Choose one answer first.")
        else:
            seconds = round(time.time() - st.session_state[clock], 1)
            now = datetime.now(UTC).isoformat(timespec="seconds")
            save(path, dict(zip(FIELDS, (case["case_id"], choice, seconds, note, now), strict=True)))
            st.rerun()
