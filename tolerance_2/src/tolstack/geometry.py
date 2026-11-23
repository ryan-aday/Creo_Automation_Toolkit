"""Read color-preserving STEP assemblies through Open Cascade XDE.

By design the analysis works on analytic planar/cylindrical faces only. STEP surface
labels, not Creo internal surface IDs, are used here. Assembly placement is
honored by GetShape on component occurrence labels where available.
"""
from __future__ import annotations
from dataclasses import asdict, dataclass
from pathlib import Path
from math import sqrt
from .colors import classify


@dataclass
class FaceRecord:
    component: str
    index: int
    surface_type: str
    role: str
    rgb: tuple[float,float,float] | None
    area: float
    bbox: tuple[float,float,float,float,float,float]
    point: tuple[float,float,float] | None = None
    axis: tuple[float,float,float] | None = None
    radius: float | None = None

    def to_dict(self):
        return asdict(self)


def _name(label) -> str | None:
    from OCP.TDataStd import TDataStd_Name
    nm = TDataStd_Name()
    if label.FindAttribute(TDataStd_Name.GetID_s(), nm):
        return nm.Get().ToExtString()
    return None


def load_step_faces(filepath: str | Path) -> list[FaceRecord]:
    """Color-qualified B-rep face properties; no mesh tolerance error.

    Runs each component occurrence in its assembled transform. Subshape colors
    are queried against the referenced prototype part labels. Supports ordinary
    STEP assembly trees, but deeply nested/instance overrides require site QA.
    """
    try:
        from OCP.TDocStd import TDocStd_Document
        from OCP.TCollection import TCollection_ExtendedString
        from OCP.STEPCAFControl import STEPCAFControl_Reader
        from OCP.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_ColorSurf, XCAFDoc_ColorGen
        from OCP.Quantity import Quantity_Color
        from OCP.IFSelect import IFSelect_RetDone
        from OCP.TDF import TDF_Label, TDF_LabelSequence
        from OCP.TopExp import TopExp_Explorer
        from OCP.TopAbs import TopAbs_FACE
        from OCP.TopoDS import TopoDS
        from OCP.BRepAdaptor import BRepAdaptor_Surface
        from OCP.GeomAbs import GeomAbs_Plane, GeomAbs_Cylinder
        from OCP.GProp import GProp_GProps
        from OCP.BRepGProp import BRepGProp
        from OCP.Bnd import Bnd_Box
        from OCP.BRepBndLib import BRepBndLib
        from OCP.TopLoc import TopLoc_Location
    except ImportError as exc:
        raise RuntimeError("Install the [cad] extra (cadquery/OCP) for STEP input") from exc

    path = Path(filepath)
    if not path.is_file():
        raise FileNotFoundError(path)
    doc = TDocStd_Document(TCollection_ExtendedString("XmlOcaf"))
    reader = STEPCAFControl_Reader()
    reader.SetColorMode(True)
    reader.SetNameMode(True)
    if reader.ReadFile(str(path.resolve())) != IFSelect_RetDone or not reader.Transfer(doc):
        raise ValueError(f"STEP import failed: {path}")
    st = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    ct = XCAFDoc_DocumentTool.ColorTool_s(doc.Main())
    free = TDF_LabelSequence()
    st.GetFreeShapes(free)
    records: list[FaceRecord] = []

    def traverse(label, path_parts: list[str], loc):
        if st.IsReference_s(label):
            ref = TDF_Label()
            if not st.GetReferredShape_s(label, ref):
                return
            occurrence_name = _name(label) or _name(ref) or "occurrence"
            if occurrence_name.startswith("=>"):
                occurrence_name = _name(ref) or "occurrence"
            traverse(ref, path_parts + [occurrence_name], loc.Multiplied(st.GetLocation_s(label)))
            return
        if st.IsAssembly_s(label):
            children = TDF_LabelSequence()
            st.GetComponents_s(label, children)
            for i in range(1, children.Length()+1):
                traverse(children.Value(i),path_parts,loc)
            return
        name = _name(label) or f"part_{len(records)}"
        component = "/".join(path_parts+[name])
        solid = st.GetShape_s(label)
        ex = TopExp_Explorer(solid, TopAbs_FACE)
        idx = 0
        while ex.More():
            raw_face = TopoDS.Face_s(ex.Current())
            sub_label = TDF_Label()
            found = st.FindSubShape(label,raw_face,sub_label)
            q = Quantity_Color()
            rgb = None
            if found:
                if ct.GetColor_s(sub_label,XCAFDoc_ColorSurf,q) or ct.GetColor_s(sub_label,XCAFDoc_ColorGen,q):
                    rgb = (q.Red(),q.Green(),q.Blue())
            if rgb is None and (ct.GetColor_s(label,XCAFDoc_ColorSurf,q) or ct.GetColor_s(label,XCAFDoc_ColorGen,q)):
                rgb = (q.Red(),q.Green(),q.Blue())
            face = TopoDS.Face_s(raw_face.Moved(loc)) if not loc.IsIdentity() else raw_face
            adaptor=BRepAdaptor_Surface(face)
            b = Bnd_Box()
            BRepBndLib.Add_s(face,b)
            bbox = tuple(float(x) for x in b.Get())
            props = GProp_GProps()
            BRepGProp.SurfaceProperties_s(face,props)
            typ="other";pt=None;ax=None;radius=None
            if adaptor.GetType()==GeomAbs_Plane:
                typ="plane";s=adaptor.Plane();p=s.Location();v=s.Axis().Direction()
                pt=(p.X(),p.Y(),p.Z());ax=(v.X(),v.Y(),v.Z())
            elif adaptor.GetType()==GeomAbs_Cylinder:
                typ="cylinder";s=adaptor.Cylinder();p=s.Location();v=s.Axis().Direction()
                pt=(p.X(),p.Y(),p.Z());ax=(v.X(),v.Y(),v.Z());radius=s.Radius()
            records.append(FaceRecord(component,idx,typ,classify(rgb),rgb,props.Mass(),bbox,pt,ax,radius))
            idx+=1
            ex.Next()

    for i in range(1, free.Length()+1):
        traverse(free.Value(i),[],TopLoc_Location())
    if not records:
        raise ValueError("STEP imported but no part faces were detected")
    return records


def dot(a,b) -> float:
    return sum(x*y for x,y in zip(a,b))


def norm(v) -> float:
    return sqrt(dot(v,v))


def vector(a,b):
    return tuple(y-x for x,y in zip(a,b))


def coaxial(a: FaceRecord,b: FaceRecord, tol=1e-3) -> bool:
    """Parallel axes with transverse separation <tol; ignores axial offsets."""
    if a.point is None or b.point is None or a.axis is None or b.axis is None:
        return False
    if abs(dot(a.axis,b.axis)) < 1-1e-6:
        return False
    q=vector(a.point,b.point)
    projected=dot(q,a.axis)
    perp=tuple(q[i]-projected*a.axis[i] for i in range(3))
    return norm(perp) <= tol


def detect_face_glands(faces: list[FaceRecord], *, tolerance=1e-3) -> list[dict]:
    """Recognize annular, axial rectangular grooves (plane floor+2 coaxial walls).

    Requires explicit blue floor, green coaxial inner/outer walls in the SAME
    component, and purple mating plane in a DIFFERENT component. Does not yet
    support radial seals, multiple overlapping glands, helices, or dovetails.
    """
    found=[]
    floors=[f for f in faces if f.role=="gland_floor" and f.surface_type=="plane"]
    walls=[f for f in faces if f.role=="gland_wall" and f.surface_type=="cylinder"]
    mates=[f for f in faces if f.role=="mating_seal" and f.surface_type=="plane"]
    for floor in floors:
        candidates=[]
        for w in walls:
            if w.component != floor.component or w.point is None or floor.point is None:
                continue
            if abs(dot(floor.axis,w.axis)) < 1-1e-6:
                continue
            v=vector(w.point,floor.point)
            axdot=dot(v,w.axis)
            tdist=norm(tuple(v[i]-axdot*w.axis[i] for i in range(3)))
            if tdist<=tolerance:
                # cylindrical wall spans floor's plane and has a positive height
                candidates.append(w)
        radius_groups={round(w.radius,5):w for w in candidates if w.radius and w.radius>0}
        if len(radius_groups)!=2:
            # Can't disambiguate neighboring grooves automatically.
            continue
        sorted_w=sorted(radius_groups.values(),key=lambda w:w.radius)
        inner,outer=sorted_w
        if not coaxial(inner,outer,tol=tolerance):
            continue
        if inner.radius>=outer.radius:
            continue
        # Check both cylindrical walls span the floor station.
        # Axis-aligned illustrative feature recognition; arbitrary rotations
        # need a full parametric extrema evaluation rather than an AABB check.
        primary_axis=max(range(3),key=lambda k:abs(floor.axis[k]))
        if abs(floor.axis[primary_axis])<1-1e-6:
            continue
        if any(not (w.bbox[primary_axis]-tolerance <= floor.point[primary_axis] <= w.bbox[primary_axis+3]+tolerance) for w in [inner,outer]):
            continue
        candidate_mates=[]
        for mate in mates:
            if mate.component==floor.component or mate.point is None:
                continue
            if abs(dot(mate.axis,floor.axis))<1-1e-6:
                continue
            H=abs(dot(vector(floor.point,mate.point),floor.axis))
            if H<=tolerance:
                continue
            # Need lid spanning the annular footprint (coarse AABB test).
            if any(mate.bbox[j]>floor.bbox[j]+tolerance or mate.bbox[j+3]<floor.bbox[j+3]-tolerance for j in range(3) if j!=primary_axis):
                continue
            candidate_mates.append((H,mate))
        if not candidate_mates:
            continue
        H,mate=min(candidate_mates,key=lambda t:t[0])
        found.append({"id":f"face_gland_{len(found)+1}","floor_component":floor.component,
                      "mate_component":mate.component,"floor_face_index":floor.index,
                      "mate_face_index":mate.index,"inner_wall_face_index":inner.index,
                      "outer_wall_face_index":outer.index,
                      "height_nominal_mm":H,"width_nominal_mm":outer.radius-inner.radius,
                      "radius_inner_mm":inner.radius,"radius_outer_mm":outer.radius,
                      "confidence":"candidate: colored planar/cylindrical, coaxial and axis-aligned; confirm in CAD"})
    return found


def detect_radial_pairs(faces: list[FaceRecord], role: str, *, same_component: bool,
                        tol: float=1e-3) -> list[dict]:
    """Simple coaxial cylinder radial offset; not a B-rep Boolean collision test."""
    cylinders=[f for f in faces if f.role==role and f.surface_type=="cylinder"]
    out=[]
    for i,a in enumerate(cylinders):
        for b in cylinders[i+1:]:
            if (a.component==b.component)!=same_component:
                continue
            if not coaxial(a,b,tol):
                continue
            primary_axis=max(range(3),key=lambda j:abs(a.axis[j]))
            overlap=min(a.bbox[primary_axis+3],b.bbox[primary_axis+3])-max(a.bbox[primary_axis],b.bbox[primary_axis])
            if overlap<=tol:
                continue
            out.append({"component_a":a.component,"face_a":a.index,
                        "component_b":b.component,"face_b":b.index,
                        "radial_difference_nominal_mm":abs(a.radius-b.radius),
                        "axial_overlap_mm":overlap,
                        "note":"Cylindrical radius difference only; distinguish bore-vs-shaft and control eccentricity before calling it clearance"})
    return out


def measure_assembly_pairs(step_path: str | Path, *, max_pairs: int=200,
                           penetration_volume_tolerance: float=1e-5) -> list[dict]:
    """Exact analytic B-rep minimum separation and Boolean-common volume.

    These checks use NOMINAL solids. They do not evaluate dimensional tolerance
    excursions, GD&T, or symbolic mating conditions. Avoid on very large
    assemblies without spatial filtering (deliberate pair-count guard).
    """
    from itertools import combinations
    from OCP.TDocStd import TDocStd_Document
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.STEPCAFControl import STEPCAFControl_Reader
    from OCP.XCAFDoc import XCAFDoc_DocumentTool
    from OCP.TDF import TDF_Label,TDF_LabelSequence
    from OCP.TopLoc import TopLoc_Location
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    doc=TDocStd_Document(TCollection_ExtendedString("XmlOcaf"))
    rd=STEPCAFControl_Reader()
    rd.SetNameMode(True)
    if rd.ReadFile(str(Path(step_path).resolve()))!=IFSelect_RetDone or not rd.Transfer(doc):
        raise ValueError("Cannot import STEP solids for pairwise analysis")
    st=XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    free=TDF_LabelSequence()
    st.GetFreeShapes(free)
    parts=[]
    def walk(label, name_parts, loc):
        if st.IsReference_s(label):
            ref=TDF_Label()
            if not st.GetReferredShape_s(label,ref):
                return
            name=_name(label) or _name(ref) or "occurrence"
            if name.startswith("=>"):
                name=_name(ref) or "occurrence"
            walk(ref,name_parts+[name],loc.Multiplied(st.GetLocation_s(label)))
        elif st.IsAssembly_s(label):
            children=TDF_LabelSequence()
            st.GetComponents_s(label,children)
            for i in range(1,children.Length()+1):walk(children.Value(i),name_parts,loc)
        else:
            name="/".join(name_parts+[_name(label) or "PART"])
            shape=st.GetShape_s(label)
            if not loc.IsIdentity():shape=shape.Moved(loc)
            parts.append((name,shape))
    for i in range(1,free.Length()+1):walk(free.Value(i),[],TopLoc_Location())
    paircount=len(parts)*(len(parts)-1)//2
    if paircount>max_pairs:
        raise ValueError(f"{paircount} nominal solid pairs > limit {max_pairs}; filter components first")
    out=[]
    for (name_a,a),(name_b,b) in combinations(parts,2):
        dist=BRepExtrema_DistShapeShape(a,b)
        dist.Perform()
        if not dist.IsDone():
            raise RuntimeError(f"B-rep distance calculation failed: {name_a}, {name_b}")
        gap=max(0.,float(dist.Value()))
        intersection=BRepAlgoAPI_Common(a,b)
        intersection.Build()
        if not intersection.IsDone():
            raise RuntimeError(f"B-rep intersection failed: {name_a}, {name_b}")
        props=GProp_GProps()
        BRepGProp.VolumeProperties_s(intersection.Shape(),props)
        volume=max(0.,float(props.Mass()))
        classification="interference" if volume>penetration_volume_tolerance else ("contact" if gap<=1e-6 else "separated")
        out.append({"component_a":name_a,"component_b":name_b,
                    "nominal_min_distance_mm":gap,"nominal_overlap_volume_mm3":volume,
                    "nominal_condition":classification,
                    "warning":"Boolean overlap and distance reflect nominal STEP solids, not tolerant assembly"})
    return out
