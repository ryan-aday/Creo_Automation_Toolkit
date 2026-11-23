"""Generate exact colored STEP reference assemblies using CadQuery + OCP XDE.

The STEP files can be opened/imported into Creo Parametric for a demonstration.
These are NOT native parametric Creo .PRT/.ASM files.
"""
from __future__ import annotations
from pathlib import Path
import json

from .colors import PALETTE


def _write_step(parts: list[tuple[str,object,object]], output: Path) -> None:
    from OCP.TDocStd import TDocStd_Document
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_ColorSurf
    from OCP.Quantity import Quantity_Color, Quantity_TOC_RGB
    from OCP.TDataStd import TDataStd_Name
    from OCP.STEPCAFControl import STEPCAFControl_Writer
    from OCP.STEPControl import STEPControl_AsIs
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS
    from OCP.TopLoc import TopLoc_Location
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Plane, GeomAbs_Cylinder

    doc = TDocStd_Document(TCollection_ExtendedString("XmlOcaf"))
    st = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    ct = XCAFDoc_DocumentTool.ColorTool_s(doc.Main())
    asm=st.NewShape()
    TDataStd_Name.Set_s(asm,TCollection_ExtendedString("COLOR_TAGGED_TOLERANCE_DEMO"))
    for item in parts:
        name,shape,role_function,*placement=item
        original=shape.wrapped
        native_location=original.Location()
        neutral_shape=original.Located(TopLoc_Location())
        part=st.AddShape(neutral_shape,False)
        TDataStd_Name.Set_s(part,TCollection_ExtendedString(name))
        it=TopExp_Explorer(neutral_shape,TopAbs_FACE)
        while it.More():
            face=TopoDS.Face_s(it.Current())
            adaptor=BRepAdaptor_Surface(face)
            role=role_function(adaptor)
            rgb=PALETTE[role]
            face_label=st.AddSubShape(part,face)
            ct.SetColor(face_label,Quantity_Color(*rgb,Quantity_TOC_RGB),XCAFDoc_ColorSurf)
            it.Next()
        st.AddComponent(asm,part,(placement[0].Multiplied(native_location)) if placement else native_location)
    st.UpdateAssemblies()
    writer=STEPCAFControl_Writer()
    writer.SetColorMode(True)
    writer.SetNameMode(True)
    if not writer.Transfer(doc,STEPControl_AsIs):
        raise RuntimeError("STEP transfer failed")
    output.parent.mkdir(parents=True,exist_ok=True)
    if writer.Write(str(output.resolve()))!=IFSelect_RetDone:
        raise RuntimeError(f"Cannot write {output}")


def generate_demo(dest: str | Path) -> dict:
    """Return paths of 2 analytic multi-part STEP assemblies and a JSON config."""
    import cadquery as cq
    from OCP.GeomAbs import GeomAbs_Plane, GeomAbs_Cylinder
    from OCP.gp import gp_Trsf,gp_Vec
    from OCP.TopLoc import TopLoc_Location
    output=Path(dest)
    output.mkdir(parents=True,exist_ok=True)

    # Face seal: housing top at z=10; annular 2.65-deep groove has r=14..18.7.
    # Lid bottom at z=10; thus installed gland height=2.65 and width=4.70.
    housing=(cq.Workplane("XY").circle(32).circle(8).extrude(10)
             .cut(cq.Workplane("XY").workplane(offset=7.35)
                  .circle(18.7).circle(14).extrude(2.65))).val()
    lid=(cq.Workplane("XY").circle(32).circle(8).extrude(4)).val()
    lid_trsf=gp_Trsf()
    lid_trsf.SetTranslation(gp_Vec(0,0,10))

    def housing_roles(s):
        if s.GetType()==GeomAbs_Plane and abs(s.Plane().Location().Z()-7.35)<1e-5:
            return "gland_floor"
        if s.GetType()==GeomAbs_Cylinder and any(abs(s.Cylinder().Radius()-r)<1e-5 for r in (14,18.7)):
            return "gland_wall"
        return "neutral"

    def lid_roles(s):
        if s.GetType()==GeomAbs_Plane and abs(s.Plane().Location().Z()-0)<1e-5:
            return "mating_seal"
        return "neutral"

    gland_step=output/"example_face_gland_assembly.step"
    _write_step([("GLAND_HOUSING",housing,housing_roles),("MATING_LID",lid,lid_roles,TopLoc_Location(lid_trsf))],gland_step)

    # Separate fixture: coaxial shaft radius 10, sleeve bore radius 10.2, and
    # standalone thin-tube red critical walls r=20 to 21.5.
    shaft=cq.Workplane("XY").circle(10).extrude(18).val()
    sleeve=cq.Workplane("XY").circle(18).circle(10.2).extrude(18).val()
    thin_tube=cq.Workplane("XY").circle(21.5).circle(20).extrude(18).val()

    def shaft_roles(s):
        return "clearance" if s.GetType()==GeomAbs_Cylinder else "neutral"

    def sleeve_roles(s):
        return "clearance" if s.GetType()==GeomAbs_Cylinder and abs(s.Cylinder().Radius()-10.2)<1e-5 else "neutral"

    def thin_tube_roles(s):
        return "critical_wall" if s.GetType()==GeomAbs_Cylinder else "neutral"

    clearance_step=output/"example_radial_clearance_and_wall.step"
    _write_step([("SHAFT",shaft,shaft_roles),("SLEEVE",sleeve,sleeve_roles),
                 ("THIN_WALL_TUBE",thin_tube,thin_tube_roles)],clearance_step)

    config={
        "units":"mm",
        "seal":{"cross_section_nominal":3.53,"cross_section_minus":0.10,"cross_section_plus":0.10,
                "width_minus":0.10,"width_plus":0.10,
                "height_terms":[
                    {"name":"groove machining depth", "nominal":0.0,"minus":0.06,"plus":0.06,"coefficient":1},
                    {"name":"closure / mating-face envelope", "nominal":0.0,"minus":0.02,"plus":0.02,"coefficient":1}
                ],
                "criteria":{"squeeze_min_pct":15.0,"squeeze_max_pct":30.0,"fill_max_pct":85.0}
        },
        "radial_clearance":{"shaft_radius_minus":0.05,"shaft_radius_plus":0.05,
                            "bore_radius_minus":0.05,"bore_radius_plus":0.05},
        "critical_wall":{"wall_minus":0.15,"wall_plus":0.15,"minimum_allowable":1.25},
        "metadata":{"notes":"Demo only. Tolerances are assumptions, not transferred Creo model GD&T. Color cues must be deliberately assigned in Creo."}
    }
    cfg=output/"example_tolerances.json"
    cfg.write_text(json.dumps(config,indent=2),encoding="utf-8")
    return {"face_gland_step":str(gland_step),"clearance_wall_step":str(clearance_step),"configuration":str(cfg)}
