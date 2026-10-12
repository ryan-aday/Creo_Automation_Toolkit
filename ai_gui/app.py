from __future__ import annotations

import json
import os
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from cad_bridge import execute_plan, inspect_model, save_json, validate_against_live_model
from devin_client import DevinClient, extract_latest_plan
from plan_schema import validate_plan

load_dotenv()
st.set_page_config(page_title="Devin × Creo CAD Copilot", page_icon="🧰", layout="wide")

st.markdown("""
<style>
.block-container {max-width: 1500px; padding-top: 1.6rem;}
[data-testid="stSidebar"] {min-width: 330px;}
.small-note {font-size: 0.88rem; opacity: 0.78;}
</style>
""", unsafe_allow_html=True)

DEFAULT_PLAN = {
    "template": "BRACKET_WORKING_COPY.PRT",
    "dimensions": {"WIDTH": 45.0, "HEIGHT": 60.0, "THICKNESS": 6.0},
    "assembly_context": {"assembly": "MOUNTING_ASM.ASM", "references": ["ASM_FRONT", "ASM_TOP"]},
    "drawing": {
        "template": "A3_TEMPLATE",
        "name": "BRACKET_WORKING_COPY",
        "general_views": [{"model_view": "FRONT", "point": {"x": 120.0, "y": 100.0}, "scale": 1.0}],
        "projected_views": [{"parent_view": "FRONT", "point": {"y": 80.0}, "name": "TOP"}],
    },
    "notes": ["Work on a disposable Creo copy; inspect before release."],
    "output": {"save": True},
}

for key, value in {
    "devin_id": None,
    "devin_url": None,
    "transcript": [],
    "creo_context": {},
    "plan_text": json.dumps(DEFAULT_PLAN, indent=2),
    "audit": [],
}.items():
    if key not in st.session_state:
        st.session_state[key] = value


def audit(event: str, details=None):
    st.session_state.audit.append({"event": event, "details": details})


def client_from_settings():
    token = st.session_state.get("api_key") or os.getenv("DEVIN_API_KEY", "")
    org = st.session_state.get("org_id") or os.getenv("DEVIN_ORG_ID", "")
    if not token or not org:
        raise ValueError("Enter DEVIN_API_KEY and DEVIN_ORG_ID in Settings or .env.")
    return DevinClient(token, org)


with st.sidebar:
    st.title("CAD Copilot")
    st.caption("Devin planning + local Creopyson execution")
    mode = st.radio("Execution mode", ["Planner only", "Local Creo"], horizontal=False,
                    help="Local Creo requires this Streamlit process to reach CREOSON.")
    host = st.text_input("CREOSON host", value=os.getenv("CREOSON_HOST", "localhost"))
    port = st.number_input("CREOSON port", value=int(os.getenv("CREOSON_PORT", "9056")), min_value=1, max_value=65535)
    st.divider()
    st.subheader("Active context")
    if st.session_state.creo_context:
        st.success(st.session_state.creo_context.get("model", "Context loaded"))
        st.caption(f"Dimensions: {len(st.session_state.creo_context.get('dimensions', []))} · Features: {len(st.session_state.creo_context.get('features', []))}")
    else:
        st.info("No Creo inspection context loaded.")
    if st.session_state.devin_id:
        st.success(f"Devin: {st.session_state.devin_id}")
        if st.session_state.devin_url:
            st.link_button("Open in Devin", st.session_state.devin_url)

st.title("Devin × Creo CAD Copilot")
st.caption("Describe the CAD change conversationally, ground it in real Creo names, review the JSON plan, then explicitly execute allowlisted operations.")

tab_chat, tab_context, tab_plan, tab_execute, tab_settings, tab_audit = st.tabs(
    ["💬 Chat", "🧩 Creo Context", "📝 Plan", "▶ Execute", "⚙ Settings", "📋 Audit"]
)

with tab_chat:
    left, right = st.columns([3, 1])
    with right:
        st.subheader("Conversation")
        if st.button("Refresh from Devin", use_container_width=True, disabled=not st.session_state.devin_id):
            try:
                st.session_state.transcript = client_from_settings().messages(st.session_state.devin_id)
                audit("refresh_devin", {"messages": len(st.session_state.transcript)})
                st.rerun()
            except Exception as exc:
                st.error(str(exc))
        if st.button("Import latest CAD plan", use_container_width=True, disabled=not st.session_state.transcript):
            candidate = extract_latest_plan(st.session_state.transcript)
            if candidate is None:
                st.warning("No CAD_PLAN_JSON block found yet.")
            else:
                try:
                    validate_plan(candidate)
                    st.session_state.plan_text = json.dumps(candidate, indent=2)
                    audit("import_plan", candidate)
                    st.success("Plan copied to the Plan tab.")
                except Exception as exc:
                    st.error(f"Found JSON, but it did not pass the executor schema: {exc}")
        if st.button("New conversation", use_container_width=True):
            st.session_state.devin_id = None
            st.session_state.devin_url = None
            st.session_state.transcript = []
            audit("new_conversation")
            st.rerun()

    with left:
        for item in st.session_state.transcript:
            role = "assistant" if item.get("source") == "devin" else "user"
            with st.chat_message(role):
                st.markdown(item.get("message", ""))

        prompt = st.chat_input("Describe the part, dimensions, datums, assembly relationship, or drawing you want…")
        if prompt:
            try:
                devin = client_from_settings()
                if not st.session_state.devin_id:
                    result = devin.create_session(prompt, context=st.session_state.creo_context,
                                                  title="Creo CAD Copilot")
                    st.session_state.devin_id = result.get("session_id") or result.get("devin_id")
                    st.session_state.devin_url = result.get("url")
                    audit("create_devin_session", {"id": st.session_state.devin_id})
                else:
                    devin.send_message(st.session_state.devin_id, prompt, context=st.session_state.creo_context)
                    audit("send_devin_message", {"id": st.session_state.devin_id})
                st.session_state.transcript = devin.messages(st.session_state.devin_id)
                st.rerun()
            except Exception as exc:
                st.error(str(exc))

with tab_context:
    st.subheader("Inspect a real Creo model or assembly")
    st.write("This gives Devin real dimension, feature, bounding-box, and assembly path information instead of letting it invent model identifiers.")
    model = st.text_input("Creo model filename", value=st.session_state.creo_context.get("model", ""), placeholder="EXAMPLE.PRT or TOP.ASM")
    col1, col2, col3 = st.columns(3)
    if col1.button("Inspect in Creo", type="primary", use_container_width=True, disabled=(mode != "Local Creo" or not model)):
        try:
            context = inspect_model(model, host, int(port))
            st.session_state.creo_context = context
            audit("inspect_model", {"model": model})
            st.success("Context captured.")
        except Exception as exc:
            st.error(str(exc))
    uploaded = col2.file_uploader("Or load context JSON", type=["json"], label_visibility="collapsed")
    if uploaded:
        try:
            st.session_state.creo_context = json.loads(uploaded.getvalue())
            audit("load_context_json", {"name": uploaded.name})
            st.success("Context JSON loaded.")
        except Exception as exc:
            st.error(str(exc))
    if col3.button("Clear context", use_container_width=True):
        st.session_state.creo_context = {}
        st.rerun()

    if st.session_state.creo_context:
        st.download_button("Download context.json", json.dumps(st.session_state.creo_context, indent=2, default=str),
                           file_name="context.json", mime="application/json")
        with st.expander("Raw inspection context", expanded=True):
            st.json(st.session_state.creo_context)

with tab_plan:
    st.subheader("Reviewed executable plan")
    st.warning("Only this JSON is eligible for local execution. Chat text and AI-generated code are never executed automatically.")
    upload_plan = st.file_uploader("Load plan JSON", type=["json"], key="plan_upload")
    if upload_plan:
        st.session_state.plan_text = upload_plan.getvalue().decode("utf-8")
    st.session_state.plan_text = st.text_area("plan.json", value=st.session_state.plan_text, height=520)
    c1, c2 = st.columns(2)
    if c1.button("Validate schema", use_container_width=True):
        try:
            plan = validate_plan(json.loads(st.session_state.plan_text))
            st.success(f"Schema valid for {plan['template']}")
            audit("validate_schema", {"template": plan["template"]})
        except Exception as exc:
            st.error(str(exc))
    try:
        parsed_for_download = json.dumps(json.loads(st.session_state.plan_text), indent=2)
        c2.download_button("Download plan.json", parsed_for_download, file_name="plan.json", mime="application/json", use_container_width=True)
    except Exception:
        pass

with tab_execute:
    st.subheader("Validate against Creo, then execute")
    st.write("The executor checks requested dimension names against the live model before modification. Use a disposable working copy, not a production master.")
    try:
        plan_preview = validate_plan(json.loads(st.session_state.plan_text))
        st.json(plan_preview)
    except Exception as exc:
        st.error(f"Plan is not executable: {exc}")
        plan_preview = None

    c1, c2 = st.columns(2)
    if c1.button("Live preflight", use_container_width=True, disabled=(mode != "Local Creo" or plan_preview is None)):
        try:
            report = validate_against_live_model(plan_preview, host, int(port))
            audit("live_preflight", report)
            if report["ok"]:
                st.success("Live-model dimension preflight passed.")
            else:
                st.error(f"Missing dimensions: {report['missing_dimensions']}")
            st.json(report)
        except Exception as exc:
            st.error(str(exc))

    confirm = st.checkbox("I confirm this is a reviewed working copy and I authorize the listed Creo edits.")
    if c2.button("Execute in Creo", type="primary", use_container_width=True,
                 disabled=(mode != "Local Creo" or plan_preview is None or not confirm)):
        try:
            result = execute_plan(plan_preview, host, int(port), save=True)
            audit("execute_plan", result)
            st.success("Allowlisted Creo operations completed.")
            st.json(result)
        except Exception as exc:
            audit("execute_error", str(exc))
            st.error(str(exc))

with tab_settings:
    st.subheader("Devin API")
    st.session_state.api_key = st.text_input("DEVIN_API_KEY", value=os.getenv("DEVIN_API_KEY", ""), type="password")
    st.session_state.org_id = st.text_input("DEVIN_ORG_ID", value=os.getenv("DEVIN_ORG_ID", ""), placeholder="org-...")
    st.caption("For persistent deployment, store these as environment variables or Streamlit secrets rather than committing them to source control.")
    st.subheader("Creo")
    st.code("CREOSON_HOST=localhost\nCREOSON_PORT=9056\nCREO_MAJOR_VERSION=", language="text")
    st.subheader("Capability boundary")
    st.info("This release supports inspection, existing named-dimension edits, regeneration/save, and drawing general/projected views. New sketches/features/datums, assembly constraints, GD&T and full drawing detailing require a separately tested J-Link/Toolkit adapter.")

with tab_audit:
    st.subheader("In-session audit trail")
    st.json(st.session_state.audit)
    if st.session_state.audit:
        st.download_button("Download audit.json", json.dumps(st.session_state.audit, indent=2, default=str),
                           file_name="audit.json", mime="application/json")
