"""Connect analytic tagged faces to manufacturing tolerance calculations."""
from __future__ import annotations
from pathlib import Path
from dataclasses import asdict
import json
from .geometry import load_step_faces, detect_face_glands, detect_radial_pairs, measure_assembly_pairs
from .intervals import Interval,StackTerm,worst_case_stack,rss_stack
from .seals import evaluate_face_gland


def analyze(step_path: str | Path, config: dict, *, include_faces: bool=True, check_solids: bool=True) -> dict:
    if config.get("units","mm") != "mm":
        raise ValueError("v0.1 supports millimeters only: set config units='mm' and verify STEP translation units")
    faces=load_step_faces(step_path)
    glands=detect_face_glands(faces)
    radial=detect_radial_pairs(faces,"clearance",same_component=False)
    walls=detect_radial_pairs(faces,"critical_wall",same_component=True)
    findings=[]
    if "seal" in config:
        spec=config["seal"]
        for g in glands:
            height_terms=[StackTerm.from_dict(x) for x in spec.get("height_terms",[])]
            height=worst_case_stack(g["height_nominal_mm"],height_terms)
            width=Interval.from_tolerance(g["width_nominal_mm"],
                float(spec.get("width_minus",0)),float(spec.get("width_plus",0)))
            cs=Interval.from_tolerance(float(spec["cross_section_nominal"]),
                float(spec.get("cross_section_minus",0)),float(spec.get("cross_section_plus",0)))
            limits=spec.get("criteria",{})
            r=evaluate_face_gland(cs,height,width,
                   squeeze_min_limit=float(limits.get("squeeze_min_pct",15)),
                   squeeze_max_limit=float(limits.get("squeeze_max_pct",30)),
                   fill_max_limit=float(limits.get("fill_max_pct",85)))
            findings.append({"type":"face_gland","id":g["id"],"geometry":g,
                "height_stack_worst_case_mm":[height.low,height.high],
                "height_stack_rss_mm":rss_stack(g["height_nominal_mm"],height_terms),
                "result":r.to_dict(),"pass":r.squeeze_pass and r.fill_pass})

    if "radial_clearance" in config:
        t=config["radial_clearance"]
        for pair in radial:
            # This model assumes tagged larger radius is a BORE and smaller a SHAFT.
            # Use an instance-specific model for eccentricity, position GD&T, etc.
            nominal=pair["radial_difference_nominal_mm"]
            low=nominal-float(t.get("shaft_radius_plus",0))-float(t.get("bore_radius_minus",0))
            high=nominal+float(t.get("shaft_radius_minus",0))+float(t.get("bore_radius_plus",0))
            findings.append({"type":"radial_clearance","geometry":pair,
                             "radial_clearance_mm":[low,high],"pass":low>0,
                             "caveat":"Coaxial, concentric cylinder envelope only; eccentricity and form GD&T excluded"})

    if "critical_wall" in config:
        t=config["critical_wall"]
        for pair in walls:
            nominal=pair["radial_difference_nominal_mm"]
            lo=nominal-float(t.get("wall_minus",0))
            hi=nominal+float(t.get("wall_plus",0))
            allowed=float(t.get("minimum_allowable",0))
            findings.append({"type":"critical_wall","geometry":pair,
                             "radial_wall_mm":[lo,hi],"required_min_mm":allowed,
                             "pass":lo>=allowed,
                             "caveat":"Coaxial nominal wall; does not model local defects, overcut envelope, or eccentricity"})
    options=config.get("analysis_options",{})
    do_nominal_pairs=check_solids and options.get("check_nominal_solid_pairs",True)
    nominal_pairs=measure_assembly_pairs(step_path,max_pairs=int(options.get("max_nominal_pairs",200))) if do_nominal_pairs else []
    warnings=[]
    collision_count=sum(1 for x in nominal_pairs if x["nominal_condition"]=="interference")
    if collision_count:
        warnings.append(f"{collision_count} positive-volume NOMINAL solid interference(s) found; inspect nominal_solid_pairs")
        for x in nominal_pairs:
            if x["nominal_condition"]=="interference":
                findings.append({"type":"nominal_solid_interference","geometry":x,
                                 "pass":False,"caveat":"Nominal B-rep overlap only; tolerance envelopes are not simulated"})
    if not glands and "seal" in config:
        warnings.append("No axial annular gland found (need blue plane, 2 green concentric cylinder walls, purple opposing plane)")
    if not radial and "radial_clearance" in config:
        warnings.append("No orange cross-component coaxial cylindrical face pair found")
    if not walls and "critical_wall" in config:
        warnings.append("No red same-component coaxial wall pair found")
    colors={}
    for f in faces:
        colors[f.role]=colors.get(f.role,0)+1
    return {"step":str(step_path),"units":config.get("units","unknown"),
            "face_count":len(faces),"color_roles":colors,"glands_detected":len(glands),"nominal_interference_count":collision_count,
            "findings":findings,"nominal_solid_pairs":nominal_pairs,"warnings":warnings,
            "model_limitation":"Early-stage axis-aligned analytic geometry checks, NOT native Creo GD&T validation or certified production inspection",
            "faces":[f.to_dict() for f in faces] if include_faces else []}


def analyze_files(step_path: str | Path, config_path: str | Path, output_path: str | Path, *, check_solids: bool=True) -> dict:
    config=json.loads(Path(config_path).read_text(encoding="utf-8"))
    report=analyze(step_path,config,check_solids=check_solids)
    Path(output_path).parent.mkdir(parents=True,exist_ok=True)
    Path(output_path).write_text(json.dumps(report,indent=2),encoding="utf-8")
    return report
