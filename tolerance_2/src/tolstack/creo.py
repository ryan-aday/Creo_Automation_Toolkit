"""Optional, non-destructive Creopyson connection and STEP export bridge.

A live Creo installation and matching CREOSON server must be running on the
same workstation. STEP export results depend on the site's Creo export profile;
face appearance export MUST be verified. CREOSON geometry IDs are intentionally
not equated to the STEP/XDE face indexes.
"""
from __future__ import annotations
from pathlib import Path
import json


def export_active_from_creo(export_dir: str | Path, *, filename: str="creo_tolerance_export.step",
                            host: str="localhost",port: int=9056) -> dict:
    try:
        import creopyson
    except ImportError as exc:
        raise RuntimeError("Install creopyson and start CREOSON before using live Creo export") from exc
    client=creopyson.Client(ip_adress=host,port=port)
    client.connect()
    active=client.file_get_active()
    if not active or not active.get("file"):
        raise RuntimeError("Creo has no active model")
    model=active["file"]
    directory=Path(export_dir).resolve()
    directory.mkdir(parents=True,exist_ok=True)
    dimensions=client.dimension_list_detail(file_=model) or []
    surfaces=client.geometry_get_surfaces(file_=model) or []
    export=client.interface_export_file("STEP",file_=model,filename=filename,
                                        dirname=str(directory),geom_flags="solids",advanced=True)
    target=directory/filename
    if not target.exists():
        possible=Path(str(export.get("dirname",directory)))/str(export.get("filename",filename))
        if not possible.is_file():
            raise RuntimeError(f"Creo export returned {export} but STEP not visible on this machine")
        target=possible
    snapshot={"creo_model":model,"step":str(target),"creo_dim_details":dimensions,
              "creo_surfaces":surfaces,"warnings":[
                  "Verify that the Creo STEP export profile preserves face-level colors (AP214/AP242 recommended)",
                  "Raw Creo surface IDs must NOT be assumed equal to STEP face indexes",
                  "Tolerance association to tagged faces is not automatic; define dimension-to-function chains in config",
                  "Advanced export requires compatible Creo version and settings"]}
    manifest=directory/(target.stem+"_creo_metadata.json")
    manifest.write_text(json.dumps(snapshot,indent=2,default=str),encoding="utf-8")
    return {"step":str(target),"metadata":str(manifest),"model":model}


def import_step_into_creo(step_path: str | Path, *, model_name: str="TOLERANCE_DEMO",
                          host: str="localhost", port: int=9056) -> dict:
    """Import generated STEP as Creo-managed imported-feature assembly.

    Does NOT create parametric Creo feature history; CAD model must be saved in
    Creo after import. This action alters the live Creo session.
    """
    try:
        import creopyson
    except ImportError as exc:
        raise RuntimeError("Install creopyson before importing into Creo") from exc
    path=Path(step_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(path)
    client=creopyson.Client(ip_adress=host,port=port)
    client.connect()
    model=client.interface_import_file(filename=path.name, dirname=str(path.parent),
                                       file_type="STEP",new_name=model_name,new_model_type="asm")
    return {"imported_creo_model":model,"source_step":str(path),
            "note":"Open/save imported model from Creo; imported feature history is not a recreated parametric design"}
