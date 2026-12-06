import json
from pathlib import Path
import pandas as pd
import streamlit as st

st.set_page_config(page_title="VoiceGuard", page_icon="🛡️", layout="wide")
st.title("🛡️ VoiceGuard — Safety & Invariant Monitor")
st.caption("Auditable evaluation of AI voice-agent conversations")
report_path = Path("report.json")
if not report_path.exists():
    st.info("Run `make run` to generate report.json, then refresh this dashboard.")
    st.stop()
data = json.loads(report_path.read_text(encoding="utf-8"))
s = data["summary"]
a, b, c, d = st.columns(4)
a.metric("Calls evaluated", s.get("total_calls", 0))
b.metric("Passed", s.get("pass", 0))
c.metric("Needs review", s.get("review", 0))
d.metric("Failed", s.get("fail", 0))
st.subheader("Performance")
st.json({k: s.get(k) for k in ["wall_time_seconds", "throughput_calls_per_second", "latency_ms", "invalid_records"]})
rows = []
for result in data.get("results", []):
    for v in result.get("violations", []):
        rows.append({"call_id": result["call_id"], "status": result["status"], "rule": v["rule_id"], "severity": v["severity"], "category": v["category"], "message": v["message"], "turn": v.get("turn_index")})
st.subheader("Violation audit log")
if rows:
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
else:
    st.success("No violations detected in this report.")
