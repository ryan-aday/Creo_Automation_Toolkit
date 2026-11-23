"""Launch with: streamlit run streamlit_app.py"""
import json
from pathlib import Path
import tempfile
import streamlit as st
from tolstack.colors import PALETTE
from tolstack.engine import analyze

st.set_page_config(page_title="Creo Surface Tolerance",layout="wide",page_icon="📐")
st.title("CAD Surface Tolerance • Prototype")
st.caption("Color-preserving STEP + analytic B-rep faces • Non-qualifying engineering screening")
with st.sidebar:
    st.subheader("Inputs")
    step=st.file_uploader("STEP assembly",type=["step","stp"])
    cfgfile=st.file_uploader("Tolerance rules (JSON)",type=["json"])
    st.markdown("**Surface-color convention**")
    for role,rgb in PALETTE.items():
        hx="#"+"".join(f"{round(x*255):02x}" for x in rgb)
        st.markdown(f"<span style='display:inline-block;background:{hx};width:13px;height:13px'></span> {role}",unsafe_allow_html=True)
    st.info("Sample STEP and example_tolerances.json are included in examples/.")
    check_solids=st.checkbox("Nominal solid interference check",value=True,help="Capped at 200 component pairs by default")

if step is None:
    st.info("Upload a color-coded STEP file, or use a bundled reference assembly.")
else:
    cfg=json.loads(cfgfile.getvalue()) if cfgfile is not None else {
        "units":"mm",
        "seal":{"cross_section_nominal":3.53,"cross_section_minus":0.10,"cross_section_plus":0.10,
                "width_minus":0.10,"width_plus":0.10,"height_terms":[],
                "criteria":{"squeeze_min_pct":15,"squeeze_max_pct":30,"fill_max_pct":85}}
    }
    with st.expander("Edit the tolerance rules",expanded=cfgfile is None):
        raw=st.text_area("JSON model",json.dumps(cfg,indent=2),height=270)
    if st.button("Analyze STEP",type="primary"):
        try:
            config=json.loads(raw)
            with tempfile.TemporaryDirectory() as directory:
                f=Path(directory)/step.name
                f.write_bytes(step.getvalue())
                result=analyze(f,config,check_solids=check_solids)
            st.session_state["report"]=result
        except Exception as exc:
            st.error(f"Analysis failed: {exc}")
    if "report" in st.session_state:
        r=st.session_state["report"]
        c1,c2,c3=st.columns(3)
        c1.metric("CAD faces",r["face_count"])
        c2.metric("Gland candidates",r["glands_detected"])
        c3.metric("Checks",len(r["findings"]))
        st.metric("Nominal volume interferences",r.get("nominal_interference_count",0))
        for w in r["warnings"]:st.warning(w)
        for f in r["findings"]:
            with st.container(border=True):
                st.subheader(f["type"].replace("_"," ").title()+(" — PASS" if f["pass"] else " — FAIL"))
                if f["type"]=="face_gland":
                    data=f["result"]
                    st.write({k:round(data[k],3) for k in ["squeeze_min_pct","squeeze_nominal_pct","squeeze_max_pct","fill_min_pct","fill_max_pct"]})
                else:
                    st.json(f)
        if r.get("nominal_solid_pairs"):
            st.subheader("Nominal B-rep part-pair contacts")
            st.dataframe(r["nominal_solid_pairs"],use_container_width=True)
        with st.expander("Face identities, metadata, and matching roles"):
            st.dataframe(r["faces"],use_container_width=True)
        st.download_button("Download analysis.json",json.dumps(r,indent=2),file_name="tolerance_analysis.json",mime="application/json")
        st.caption(r["model_limitation"])
