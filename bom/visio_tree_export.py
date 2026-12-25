#!/usr/bin/env python3
"""
Visio Feature-Tree Export for Creo Assembly Mass Reports
========================================================

Consumes the JSON sidecar (preferred) or the ``BOM Hierarchy`` worksheet
produced by ``creo_assembly_mass_report.py`` and creates a hierarchy diagram
for high-value parts/assemblies.

High-value selection can come from either:

* user-configured model-name substrings, and/or
* Creo/Windchill workspace drawings whose base names match model base names
  (for example 13810001.DRW -> 13810001-001.PRT).

All ancestors of selected high-value nodes can be retained as context so the
Visio diagram still represents the true feature-tree parentage. Nodes are
aligned in rows by hierarchy depth, while horizontal positions are assigned by
a subtree-aware layout to keep children visually beneath their parent.

A native .vsdx file is created through Microsoft Visio COM automation when
Visio is installed on Windows. An SVG preview and machine-readable tree-spec
JSON can be created without Visio and are useful for troubleshooting.
"""

from __future__ import annotations

import argparse
import base64
import fnmatch
import html
import json
import math
import mimetypes
import os
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable, Optional, Sequence

from model_names import clean_model_name


APP_NAME = "Creo High-Value Visio Feature Tree"
APP_VERSION = "1.2.2"


DEFAULT_VISIO_CONFIG: dict[str, Any] = {
    "enabled": False,
    "required": False,
    "output": None,
    "high_value_substrings": [],
    "match_workspace_drawings": True,
    "drawing_patterns": ["*.drw", "*.DRW"],
    "drawing_match_mode": "prefix_boundary",
    "include_ancestors": True,
    "include_images": True,
    "visible": False,
    "create_svg_preview": True,
    "create_tree_spec": True,
    "page_name": "High Value Feature Tree",
    "node_width_in": 2.8,
    "node_height_in": 0.8,
    "image_width_in": 0.75,
    "image_gap_in": 0.12,
    "horizontal_gap_in": 0.55,
    "vertical_gap_in": 0.9,
    "page_margin_in": 0.6,
    "font_size_pt": 8.5,
    "root_label": True,
    "progid": None,
    "use_running_instance": False,
    "prefer_invisible_app": True,
}


@dataclass
class TreeNode:
    path: str
    name: str
    model_type: str
    parent_path: str
    depth: int
    thumbnail_path: Optional[str] = None
    material: Optional[str] = None
    descriptor: Optional[str] = None
    qty: int = 1
    high_value: bool = False
    selection_priority: Optional[str] = None
    selection_reasons: list[str] = field(default_factory=list)
    matched_drawings: list[str] = field(default_factory=list)
    x: float = 0.0
    y: float = 0.0
    width: float = 0.0
    height: float = 0.0
    revision: Optional[str] = None

    @property
    def is_assembly(self) -> bool:
        return self.model_type.upper() == "ASSEMBLY" or bool(re.search(r"\.asm(?:\.\d+)?$", clean_model_name(self.name), re.I))


@dataclass
class TreeSpec:
    top_assembly: str
    nodes: list[TreeNode]
    page_width_in: float
    page_height_in: float
    drawing_files: list[str]
    config: dict[str, Any]


def natural_path_key(path: str) -> tuple:
    parts = re.split(r"[./\\:_-]+", str(path))
    result: list[tuple[int, Any]] = []
    for token in parts:
        if token.isdigit():
            result.append((0, int(token)))
        else:
            result.append((1, token.casefold()))
    return tuple(result)


def parent_path(path: str) -> str:
    if path in ("", "0"):
        return ""
    if "." not in path:
        return "0"
    return path.rsplit(".", 1)[0]


def depth_from_path(path: str) -> int:
    if not path or path == "0":
        return 0
    return len(path.split(".")) - 1


def strip_revision_extension(name: str) -> str:
    """Strip Creo extension and optional numeric disk revision (.1, .2, ...)."""
    value = clean_model_name(Path(str(name)).name)
    # Examples: PART.PRT, PART.PRT.12, DRAWING.DRW.3
    value = re.sub(r"\.(?:prt|asm|drw)(?:\.\d+)?$", "", value, flags=re.IGNORECASE)
    return value


def normalize_file_name(item: Any) -> Optional[str]:
    if isinstance(item, str):
        return clean_model_name(Path(item).name)
    if isinstance(item, dict):
        for key in ("file", "filename", "name", "number"):
            value = item.get(key)
            if isinstance(value, str) and value.strip():
                return clean_model_name(Path(value).name)
    return None


def normalize_file_list(items: Iterable[Any]) -> list[str]:
    result: list[str] = []
    for item in items or []:
        name = normalize_file_name(item)
        if name:
            result.append(name)
    return sorted(set(result), key=str.casefold)


def model_matches_drawing(model: str, drawing: str, mode: str = "prefix_boundary") -> bool:
    """
    Determine whether a drawing belongs to a model.

    Default ``prefix_boundary`` behavior intentionally supports common schemes:
      13810001.DRW      -> 13810001-001.PRT
      13812421.DRW      -> 13812421_insert_text.ASM

    while avoiding a loose numeric prefix match such as 13810001 -> 138100011.
    """
    model_stem = strip_revision_extension(model).upper()
    drawing_stem = strip_revision_extension(drawing).upper()
    if not model_stem or not drawing_stem:
        return False
    if model_stem == drawing_stem:
        return True

    mode = (mode or "prefix_boundary").lower()
    if mode == "substring":
        return drawing_stem in model_stem or model_stem in drawing_stem
    if mode == "prefix":
        return model_stem.startswith(drawing_stem)

    # Prefix followed by a normal part-number/name separator.
    if model_stem.startswith(drawing_stem):
        remainder = model_stem[len(drawing_stem):]
        return not remainder or remainder[0] in "-_ ."
    return False


def merge_visio_config(root_config: Optional[dict[str, Any]]) -> dict[str, Any]:
    merged = dict(DEFAULT_VISIO_CONFIG)
    if root_config:
        nested = root_config.get("visio", root_config)
        if isinstance(nested, dict):
            merged.update(nested)
    # Normalize list-like values.
    for key in ("high_value_substrings", "drawing_patterns"):
        value = merged.get(key)
        if value is None:
            merged[key] = []
        elif isinstance(value, str):
            merged[key] = [value]
        else:
            merged[key] = [str(x) for x in value]
    return merged


def load_root_config(path: Optional[Path]) -> dict[str, Any]:
    if not path:
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Config JSON must contain an object at the top level.")
    lookup = data.get("descriptor_lookup", {})
    if lookup.get("path"):
        lookup["path"] = str((path.resolve().parent / lookup["path"]).resolve())
    if lookup:
        data.setdefault("visio", {})["descriptor_lookup"] = lookup
    return data


def _rows_to_nodes(rows: Sequence[dict[str, Any]], top_assembly: str) -> dict[str, TreeNode]:
    nodes: dict[str, TreeNode] = {
        "0": TreeNode(
            path="0",
            name=clean_model_name(top_assembly),
            model_type="ASSEMBLY",
            parent_path="",
            depth=0,
        )
    }
    for row in rows:
        raw_indices = row.get("indices", row.get("index", []))
        if isinstance(raw_indices, str):
            indices = [x.strip() for x in re.split(r"[\n;,]+", raw_indices) if x.strip()]
        else:
            indices = [str(x).strip() for x in (raw_indices or []) if str(x).strip()]
        name = clean_model_name(row.get("name", row.get("Name", "")))
        if not name:
            continue
        model_type = str(row.get("type", row.get("Type", "PART"))).upper()
        thumbnail = row.get("thumbnail_path", row.get("Thumbnail Path"))
        for index in indices:
            nodes[index] = TreeNode(
                path=index,
                name=name,
                model_type=model_type,
                parent_path=parent_path(index),
                depth=depth_from_path(index),
                thumbnail_path=str(thumbnail) if thumbnail else None,
                material=row.get("material"),
                descriptor=row.get("descriptor"),
                revision=row.get("revision", row.get("Revision")),
            )
    return nodes


def load_report_json(path: Path) -> tuple[str, dict[str, TreeNode], list[str], dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Report JSON must contain an object.")
    top = clean_model_name(payload.get("top_assembly") or "TOP.asm")
    drawing_files = normalize_file_list(payload.get("workspace_drawings", []))

    if isinstance(payload.get("occurrences"), list) and payload["occurrences"]:
        nodes: dict[str, TreeNode] = {}
        for item in payload["occurrences"]:
            if not isinstance(item, dict):
                continue
            index = str(item.get("index", "")).strip()
            if not index:
                continue
            nodes[index] = TreeNode(
                path=index,
                name=clean_model_name(item.get("name", "")),
                model_type=str(item.get("type", "PART")).upper(),
                parent_path=str(item.get("parent_index", parent_path(index)) or ""),
                depth=int(item.get("depth", depth_from_path(index))),
                thumbnail_path=item.get("thumbnail_path"),
                material=item.get("material"),
                descriptor=item.get("descriptor"),
                revision=item.get("revision"),
            )
        nodes.setdefault(
            "0",
            TreeNode("0", top, "ASSEMBLY", "", 0),
        )
    else:
        rows = payload.get("hierarchy", [])
        if not isinstance(rows, list):
            raise ValueError("Report JSON does not contain a hierarchy list.")
        nodes = _rows_to_nodes(rows, top)
    if nodes["0"].revision is None:
        nodes["0"].revision = payload.get("top_assembly_revision")
    return top, nodes, drawing_files, payload


def load_report_xlsx(path: Path) -> tuple[str, dict[str, TreeNode], list[str], dict[str, Any]]:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise RuntimeError("Reading XLSX input requires openpyxl.") from exc

    wb = load_workbook(path, read_only=True, data_only=True)
    if "BOM Hierarchy" not in wb.sheetnames:
        raise ValueError("Workbook does not contain a 'BOM Hierarchy' worksheet.")
    ws = wb["BOM Hierarchy"]
    headers = {str(cell.value).strip(): idx for idx, cell in enumerate(ws[1], start=1) if cell.value}

    def val(row: int, name: str, default: Any = None) -> Any:
        col = headers.get(name)
        return ws.cell(row, col).value if col else default

    rows: list[dict[str, Any]] = []
    for r in range(2, ws.max_row + 1):
        name = val(r, "Name")
        index = val(r, "Index")
        if not name or not index:
            continue
        rows.append(
            {
                "indices": [x.strip() for x in str(index).splitlines() if x.strip()],
                "name": str(name),
                "type": str(val(r, "Type", "PART")),
                "thumbnail_path": val(r, "Thumbnail Path"),
                "material": val(r, "Material"),
                "descriptor": val(r, "Descriptor"),
                "revision": val(r, "Revision"),
            }
        )

    top = "TOP.asm"
    top_revision = None
    if "Report Metadata" in wb.sheetnames:
        meta = wb["Report Metadata"]
        for row in meta.iter_rows(min_row=2, values_only=True):
            if len(row) >= 2 and row[0] == "Top Assembly" and row[1]:
                top = clean_model_name(row[1])
            elif len(row) >= 2 and row[0] == "Top Assembly Revision":
                top_revision = row[1]
    wb.close()
    nodes = _rows_to_nodes(rows, top)
    nodes["0"].revision = top_revision
    return top, nodes, [], {"source": str(path), "hierarchy": rows}


def load_report(path: Path) -> tuple[str, dict[str, TreeNode], list[str], dict[str, Any]]:
    suffix = path.suffix.lower()
    if suffix == ".json":
        return load_report_json(path)
    if suffix == ".xlsx":
        return load_report_xlsx(path)
    raise ValueError("Input must be a report .json sidecar or .xlsx workbook.")


def discover_workspace_drawings(
    host: str = "localhost",
    port: int = 9056,
    patterns: Sequence[str] = ("*.drw",),
) -> list[str]:
    """Best-effort discovery through CREOSON/creopyson."""
    try:
        import creopyson
    except ImportError as exc:
        raise RuntimeError("creopyson is required for live workspace drawing discovery.") from exc

    client = creopyson.Client(host, port)
    client.connect()
    result: list[Any] = []

    # Windchill workspace is the preferred source.
    method = getattr(client, "windchill_list_workspace_files", None)
    if callable(method):
        for pattern in patterns:
            try:
                result.extend(method(filename=pattern) or [])
            except Exception:
                pass

    # Fallback: Creo working directory / loaded-session files.
    if not result:
        try:
            files = client.creo_list_files() or []
            for item in files:
                name = normalize_file_name(item)
                if name and any(fnmatch.fnmatch(name, pat) for pat in patterns):
                    result.append(item)
        except Exception:
            pass
    if not result:
        method = getattr(client, "file_list", None)
        if callable(method):
            for pattern in patterns:
                try:
                    result.extend(method(file_=pattern) or [])
                except Exception:
                    pass
    return normalize_file_list(result)


def mark_high_value_nodes(
    nodes: dict[str, TreeNode],
    drawing_files: Sequence[str],
    config: dict[str, Any],
) -> set[str]:
    raw = config.get("high_value_substrings", []) or []
    if isinstance(raw, str):
        raw = [raw]
    substrings = list(dict.fromkeys(str(s).strip().upper() for s in raw if s is not None and str(s).strip()))
    match_mode = str(config.get("drawing_match_mode", "prefix_boundary"))
    drawing_enabled = bool(config.get("match_workspace_drawings", True))
    drawings = [d for d in normalize_file_list(drawing_files) if re.search(r"\.drw(?:\.\d+)?$", d, re.I)]
    high_value_paths: set[str] = set()
    for node in nodes.values():
        node.high_value = False
        node.selection_priority = None
        node.selection_reasons.clear()
        node.matched_drawings.clear()
        stem = strip_revision_extension(node.name).upper()
        matches = [d for d in drawings if drawing_enabled and model_matches_drawing(node.name, d, match_mode)]
        matches.sort(key=lambda d: (strip_revision_extension(d).upper() != stem, -len(strip_revision_extension(d)), d.casefold()))
        tokens = [t for t in substrings if t in node.name.upper()]
        if matches:
            node.selection_priority = "DRAWING_EXACT" if strip_revision_extension(matches[0]).upper() == stem else "DRAWING_SUFFIX"
            node.matched_drawings.extend(matches)
            node.selection_reasons.extend(f"drawing:{d}" for d in matches)
        elif tokens:
            node.selection_priority = "REDLIST_SUBSTRING"
        node.selection_reasons.extend(f"config:{t}" for t in tokens)
        node.high_value = bool(matches or tokens)
        if node.high_value:
            high_value_paths.add(node.path)
    return high_value_paths


def validate_tree_links(nodes: dict[str, TreeNode]) -> None:
    """Repair inconsistent parent references using authoritative occurrence paths."""
    for key, node in nodes.items():
        if key != node.path:
            print(f"[WARNING] Node key {key!r} differs from path {node.path!r}; using key.", file=sys.stderr)
            node.path = key
        expected = parent_path(key)
        if node.parent_path != expected:
            print(f"[WARNING] {key}: parent {node.parent_path!r} corrected to {expected!r}.", file=sys.stderr)
            node.parent_path = expected
        node.depth = depth_from_path(key)


def selected_with_ancestors(
    nodes: dict[str, TreeNode], high_value_paths: set[str], include_ancestors: bool = True
) -> dict[str, TreeNode]:
    validate_tree_links(nodes)
    selected = set(high_value_paths)
    if include_ancestors:
        for path in list(high_value_paths):
            cur = path
            while cur:
                selected.add(cur)
                cur = nodes.get(cur).parent_path if cur in nodes else parent_path(cur)
                if cur == "":
                    break
        if high_value_paths:
            selected.add("0")
    return {p: nodes[p] for p in selected if p in nodes}


def _children_map(nodes: dict[str, TreeNode]) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {p: [] for p in nodes}
    for node in nodes.values():
        if node.parent_path in result:
            result[node.parent_path].append(node.path)
    for key in result:
        result[key].sort(key=natural_path_key)
    return result


def layout_tree(nodes: dict[str, TreeNode], config: dict[str, Any]) -> tuple[float, float]:
    if not nodes:
        return (8.5, 11.0)

    node_w = float(config.get("node_width_in", 2.8))
    node_h = float(config.get("node_height_in", 0.8))
    image_w = float(config.get("image_width_in", 0.75)) if config.get("include_images", True) else 0.0
    image_gap = float(config.get("image_gap_in", 0.12)) if image_w else 0.0
    footprint_w = node_w + image_w + image_gap
    h_gap = float(config.get("horizontal_gap_in", 0.55))
    v_gap = float(config.get("vertical_gap_in", 0.9))
    margin = float(config.get("page_margin_in", 0.6))

    validate_tree_links(nodes)
    children = _children_map(nodes)
    leaf_counter = 0
    raw_x: dict[str, float] = {}

    roots = sorted(
        [p for p, n in nodes.items() if not n.parent_path or n.parent_path not in nodes],
        key=natural_path_key,
    )

    def assign(path: str) -> float:
        nonlocal leaf_counter
        child_paths = children.get(path, [])
        if not child_paths:
            x = leaf_counter * (footprint_w + h_gap)
            leaf_counter += 1
            raw_x[path] = x
            return x
        xs = [assign(ch) for ch in child_paths]
        x = sum(xs) / len(xs)
        raw_x[path] = x
        return x

    for root in roots:
        assign(root)
        # Small separation between disconnected roots if any.
        leaf_counter += 1

    missing = set(nodes) - set(raw_x)
    if missing:
        raise ValueError(f"Unpositioned occurrence indices: {sorted(missing, key=natural_path_key)}")

    min_x = min(raw_x.values()) if raw_x else 0.0
    max_x = max(raw_x.values()) if raw_x else 0.0
    max_depth = max(n.depth for n in nodes.values())
    page_w = max(8.5, (max_x - min_x) + footprint_w + 2 * margin)
    page_h = max(5.5, (max_depth + 1) * node_h + max_depth * v_gap + 2 * margin)

    for path, node in nodes.items():
        node.width = node_w
        node.height = node_h
        # Shift so left-most footprint is inside margin.
        node.x = margin + (raw_x[path] - min_x) + footprint_w / 2
        # Visio/SVG coordinate convention here: y grows downward in spec.
        node.y = margin + node.depth * (node_h + v_gap) + node_h / 2
    return page_w, page_h


def build_tree_spec(
    top_assembly: str,
    all_nodes: dict[str, TreeNode],
    drawing_files: Sequence[str],
    config: dict[str, Any],
) -> TreeSpec:
    # Avoid mutating data if function is called more than once.
    nodes = {p: TreeNode(**asdict(n)) for p, n in all_nodes.items()}
    from descriptor_lookup import load_descriptors, find_descriptor
    from collections import Counter
    validate_tree_links(nodes)
    entries = load_descriptors(config.get("descriptor_lookup", {}))
    for n in nodes.values():
        n.name = clean_model_name(n.name)
    counts = Counter((n.parent_path, n.name.casefold()) for n in nodes.values())
    for n in nodes.values():
        n.qty = counts[n.parent_path, n.name.casefold()]
        n.descriptor = find_descriptor(n.name, entries) or n.descriptor
    high = mark_high_value_nodes(nodes, drawing_files, config)
    selected = selected_with_ancestors(nodes, high, bool(config.get("include_ancestors", True)))
    if not high:
        raise ValueError(
            "No high-value models were selected. Add visio.high_value_substrings "
            "or enable workspace drawing matching."
        )
    config = dict(config)
    config["node_height_in"] = max(1.25, float(config.get("node_height_in", 1.25)), 1.5 if any(n.revision is not None for n in selected.values()) else 1.25)
    page_w, page_h = layout_tree(selected, config)
    return TreeSpec(
        top_assembly=clean_model_name(top_assembly),
        nodes=sorted(selected.values(), key=lambda n: natural_path_key(n.path)),
        page_width_in=page_w,
        page_height_in=page_h,
        drawing_files=list(drawing_files),
        config=dict(config),
    )


def tree_spec_to_dict(spec: TreeSpec) -> dict[str, Any]:
    return {
        "schema": "creo-high-value-feature-tree/v1",
        "top_assembly": spec.top_assembly,
        "page_width_in": spec.page_width_in,
        "page_height_in": spec.page_height_in,
        "workspace_drawings": spec.drawing_files,
        "config": spec.config,
        "nodes": [asdict(n) for n in spec.nodes],
        "edges": [
            {"from": n.parent_path, "to": n.path}
            for n in spec.nodes
            if n.parent_path and any(p.path == n.parent_path for p in spec.nodes)
        ],
    }


def write_tree_spec(spec: TreeSpec, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(tree_spec_to_dict(spec), indent=2), encoding="utf-8")
    return path


def _image_data_uri(path: str) -> Optional[str]:
    p = Path(path)
    if not p.exists() or not p.is_file():
        return None
    mime = mimetypes.guess_type(p.name)[0] or "image/jpeg"
    try:
        data = base64.b64encode(p.read_bytes()).decode("ascii")
    except Exception:
        return None
    return f"data:{mime};base64,{data}"


def node_lines(node):
    lines = [node.path + f" | QTY (siblings): {node.qty}", node.name]
    if node.revision is not None and str(node.revision).strip():
        lines.append("Revision: " + str(node.revision))
    if not node.is_assembly:
        lines.append("Material: " + str(node.material or "Unknown"))
    if node.descriptor:
        lines.append(str(node.descriptor))
    return lines


def write_svg_preview(spec: TreeSpec, path: Path) -> Path:
    """Write a standalone SVG preview with optional embedded thumbnails."""
    scale = 96.0
    width = spec.page_width_in * scale
    height = spec.page_height_in * scale
    node_by_path = {n.path: n for n in spec.nodes}
    include_images = bool(spec.config.get("include_images", True))
    image_w = float(spec.config.get("image_width_in", 0.75)) * scale if include_images else 0.0
    image_gap = float(spec.config.get("image_gap_in", 0.12)) * scale if include_images else 0.0

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" height="{height:.0f}" viewBox="0 0 {width:.0f} {height:.0f}">',
        '<defs><marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8 z" fill="#666"/></marker></defs>',
        '<rect width="100%" height="100%" fill="white"/>',
    ]

    # Connectors first so nodes render over them.
    for node in spec.nodes:
        parent = node_by_path.get(node.parent_path)
        if not parent:
            continue
        x1, y1 = parent.x * scale, (parent.y + parent.height / 2) * scale
        x2, y2 = node.x * scale, (node.y - node.height / 2) * scale
        mid = (y1 + y2) / 2
        lines.append(
            f'<path d="M{x1:.1f},{y1:.1f} V{mid:.1f} H{x2:.1f} V{y2:.1f}" fill="none" stroke="#666" stroke-width="1.5" marker-end="url(#arrow)"/>'
        )

    for node in spec.nodes:
        node_w = node.width * scale
        node_h = node.height * scale
        x = node.x * scale
        y = node.y * scale
        has_image = include_images and node.thumbnail_path and Path(node.thumbnail_path).exists()
        total_w = node_w + (image_w + image_gap if has_image else 0.0)
        left = x - total_w / 2
        rect_x = left + (image_w + image_gap if has_image else 0.0)
        rect_y = y - node_h / 2

        if node.high_value:
            fill = "#FFF2CC"
            stroke = "#BF9000"
            sw = 2.2
        elif node.is_assembly:
            fill = "#D9EAF7"
            stroke = "#5B9BD5"
            sw = 1.4
        else:
            fill = "#F2F2F2"
            stroke = "#A6A6A6"
            sw = 1.2

        lines.append(
            f'<rect x="{rect_x:.1f}" y="{rect_y:.1f}" width="{node_w:.1f}" height="{node_h:.1f}" rx="5" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'
        )
        if has_image:
            uri = _image_data_uri(node.thumbnail_path or "")
            if uri:
                image_h = min(node_h, image_w)
                lines.append(
                    f'<image href="{uri}" x="{left:.1f}" y="{y-image_h/2:.1f}" width="{image_w:.1f}" height="{image_h:.1f}" preserveAspectRatio="xMidYMid meet"/>'
                )

        font_size = float(spec.config.get("font_size_pt", 8.5)) * 96 / 72
        weight = "700" if node.high_value else "500"
        labels = node_lines(node)
        for i, label in enumerate(labels):
            yy = y + (i - (len(labels)-1)/2) * (font_size+3)
            lines.append(f'<text x="{rect_x+node_w/2:.1f}" y="{yy:.1f}" text-anchor="middle" font-family="Segoe UI,Arial,sans-serif" font-size="{font_size:.1f}" fill="#1F1F1F">{html.escape(label)}</text>')

    lines.append("</svg>")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def _set_cell_formula(shape: Any, cell: str, formula: str) -> None:
    try:
        shape.CellsU(cell).FormulaU = formula
    except Exception:
        pass


def _set_cell_result(shape: Any, cell: str, value: float) -> None:
    try:
        shape.CellsU(cell).ResultIU = float(value)
    except Exception:
        pass



def _visio_progid_candidates(
    preferred: Optional[str] = None,
    *,
    visible: bool = False,
    prefer_invisible: bool = True,
) -> list[str]:
    """Return Visio COM ProgIDs in preferred activation order."""
    candidates: list[str] = []
    if preferred and str(preferred).strip():
        candidates.append(str(preferred).strip())

    if visible or not prefer_invisible:
        candidates.extend([
            "Visio.Application",
            "Visio.Application.16",
            "Visio.Application.15",
            "Visio.Application.14",
            "Visio.InvisibleApp",
        ])
    else:
        candidates.extend([
            "Visio.InvisibleApp",
            "Visio.Application",
            "Visio.Application.16",
            "Visio.Application.15",
            "Visio.Application.14",
        ])
    return list(dict.fromkeys(candidates))


def _visio_registry_status(progids: Sequence[str]) -> dict[str, Optional[str]]:
    """Return ProgID -> CLSID registrations visible through HKEY_CLASSES_ROOT."""
    if os.name != "nt":
        return {}
    try:
        import winreg
    except Exception:
        return {}

    found: dict[str, Optional[str]] = {}
    for progid in progids:
        try:
            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, progid) as key:
                clsid = None
                try:
                    with winreg.OpenKey(key, "CLSID") as clsid_key:
                        clsid = winreg.QueryValueEx(clsid_key, None)[0]
                except OSError:
                    pass
                found[progid] = str(clsid) if clsid else None
        except OSError:
            pass
    return found


def _find_visio_executable() -> Optional[str]:
    """Best-effort lookup of VISIO.EXE through Windows App Paths."""
    if os.name != "nt":
        return None
    try:
        import winreg
    except Exception:
        return None

    subkey = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\VISIO.EXE"
    roots = (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE)
    views = [0]
    if hasattr(winreg, "KEY_WOW64_64KEY"):
        views.extend([winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY])

    for root in roots:
        for view in views:
            try:
                with winreg.OpenKey(root, subkey, 0, winreg.KEY_READ | view) as key:
                    value = winreg.QueryValueEx(key, None)[0]
                    if value:
                        return str(value)
            except OSError:
                pass
    return None


def visio_com_diagnostics(
    preferred: Optional[str] = None,
    *,
    visible: bool = False,
    prefer_invisible: bool = True,
) -> dict[str, Any]:
    """Collect non-destructive Visio COM registration diagnostics."""
    candidates = _visio_progid_candidates(
        preferred,
        visible=visible,
        prefer_invisible=prefer_invisible,
    )
    return {
        "platform": sys.platform,
        "python_bits": 64 if sys.maxsize > 2**32 else 32,
        "candidates": candidates,
        "registered_progids": _visio_registry_status(candidates),
        "visio_executable": _find_visio_executable(),
    }


def _format_visio_com_failure(
    attempts: Sequence[tuple[str, str, str]],
    diagnostics: dict[str, Any],
) -> str:
    registered = diagnostics.get("registered_progids") or {}
    registered_text = (
        ", ".join(f"{k} -> {v or '<no CLSID>'}" for k, v in registered.items())
        if registered else "<none of the tried ProgIDs>"
    )
    attempt_text = "; ".join(
        f"{mode}({progid}): {message}"
        for mode, progid, message in attempts[-8:]
    )
    exe = diagnostics.get("visio_executable") or "<not found in App Paths>"

    return (
        "Microsoft Visio COM automation could not be started.\n"
        f"Registered Visio ProgIDs visible to this Python process: {registered_text}\n"
        f"VISIO.EXE registry path: {exe}\n"
        f"Activation attempts: {attempt_text or '<none>'}\n\n"
        "This normally means the full desktop Microsoft Visio application is "
        "not installed/registered for COM, or its COM registration is damaged. "
        "The Visio web app and Visio Viewer are not substitutes for the desktop "
        "Automation server.\n\n"
        "Quick checks:\n"
        "  PowerShell: New-Object -ComObject Visio.Application\n"
        "  Python: python -c \"import win32com.client; "
        "print(win32com.client.Dispatch('Visio.Application').Version)\"\n\n"
        "If desktop Visio is installed but those checks fail, close Visio and "
        "run VISIO.EXE /r (or /s for silent registration), then retry."
    )


def _create_visio_application(
    win32_client: Any,
    *,
    preferred: Optional[str] = None,
    visible: bool = False,
    use_running_instance: bool = False,
    prefer_invisible: bool = True,
) -> tuple[Any, bool, str]:
    """
    Start or attach to Visio and return (app, owns_app, progid).

    owns_app is False only if the exporter attached to a user-owned running
    Visio instance, so the exporter will not Quit() that instance afterward.
    """
    candidates = _visio_progid_candidates(
        preferred,
        visible=visible,
        prefer_invisible=prefer_invisible,
    )
    attempts: list[tuple[str, str, str]] = []

    if use_running_instance:
        for progid in [p for p in candidates if "InvisibleApp" not in p]:
            try:
                app = win32_client.GetActiveObject(progid)
                return app, False, progid
            except Exception as exc:
                attempts.append(("GetActiveObject", progid, str(exc)))

    for progid in candidates:
        try:
            app = win32_client.DispatchEx(progid)
            return app, True, progid
        except Exception as exc:
            attempts.append(("DispatchEx", progid, str(exc)))

    # Compatibility fallback for installations where Dispatch works but
    # DispatchEx does not.
    for progid in candidates:
        try:
            app = win32_client.Dispatch(progid)
            return app, False, progid
        except Exception as exc:
            attempts.append(("Dispatch", progid, str(exc)))

    diagnostics = visio_com_diagnostics(
        preferred,
        visible=visible,
        prefer_invisible=prefer_invisible,
    )
    raise RuntimeError(_format_visio_com_failure(attempts, diagnostics))


def write_visio_com(spec: TreeSpec, output: Path, visible: bool = False) -> Path:
    """Create an editable VSDX using installed Microsoft Visio via COM."""
    if os.name != "nt":
        raise RuntimeError("Native Visio export requires Windows with Microsoft Visio installed.")
    try:
        import win32com.client
    except ImportError as exc:
        raise RuntimeError("Native Visio export requires pywin32 (pip install pywin32).") from exc

    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    app = None
    doc = None
    owns_app = False
    activated_progid = None
    try:
        app, owns_app, activated_progid = _create_visio_application(
            win32com.client,
            preferred=spec.config.get("progid"),
            visible=bool(visible),
            use_running_instance=bool(spec.config.get("use_running_instance", False)),
            prefer_invisible=bool(spec.config.get("prefer_invisible_app", True)),
        )
        try:
            app.Visible = bool(visible)
        except Exception:
            pass
        print(f"[INFO] Visio COM activated with {activated_progid}")
        doc = app.Documents.Add("")
        page = doc.Pages.Item(1)
        try:
            page.Name = str(spec.config.get("page_name", "High Value Feature Tree"))[:31]
        except Exception:
            pass

        # Explicit page size keeps very broad trees from being cropped.
        try:
            page.PageSheet.CellsU("PageWidth").FormulaU = f"{spec.page_width_in:.6f} in"
            page.PageSheet.CellsU("PageHeight").FormulaU = f"{spec.page_height_in:.6f} in"
        except Exception:
            pass

        include_images = bool(spec.config.get("include_images", True))
        image_w = float(spec.config.get("image_width_in", 0.75)) if include_images else 0.0
        image_gap = float(spec.config.get("image_gap_in", 0.12)) if include_images else 0.0
        font_size = float(spec.config.get("font_size_pt", 8.5))
        shape_by_path: dict[str, Any] = {}

        # Convert top-down SVG/spec Y into Visio bottom-up page coordinates.
        def visio_y(node: TreeNode) -> float:
            return spec.page_height_in - node.y

        for node in spec.nodes:
            has_image = include_images and node.thumbnail_path and Path(node.thumbnail_path).exists()
            total_w = node.width + (image_w + image_gap if has_image else 0.0)
            left = node.x - total_w / 2
            rect_left = left + (image_w + image_gap if has_image else 0.0)
            rect_center_x = rect_left + node.width / 2
            cy = visio_y(node)
            shape = page.DrawRectangle(
                rect_center_x - node.width / 2,
                cy - node.height / 2,
                rect_center_x + node.width / 2,
                cy + node.height / 2,
            )
            shape.Text = "\n".join(node_lines(node))
            _set_cell_formula(shape, "Char.Size", f"{font_size} pt")
            _set_cell_formula(shape, "Para.HorzAlign", "1")
            _set_cell_formula(shape, "VerticalAlign", "1")
            _set_cell_formula(shape, "Rounding", "0.08 in")

            if node.high_value:
                _set_cell_formula(shape, "FillForegnd", "RGB(255,242,204)")
                _set_cell_formula(shape, "LineColor", "RGB(191,144,0)")
                _set_cell_formula(shape, "LineWeight", "1.5 pt")
                _set_cell_formula(shape, "Char.Style", "1")
            elif node.is_assembly:
                _set_cell_formula(shape, "FillForegnd", "RGB(217,234,247)")
                _set_cell_formula(shape, "LineColor", "RGB(91,155,213)")
            else:
                _set_cell_formula(shape, "FillForegnd", "RGB(242,242,242)")
                _set_cell_formula(shape, "LineColor", "RGB(166,166,166)")
            shape_by_path[node.path] = shape

            if has_image:
                try:
                    image_shape = page.Import(str(Path(node.thumbnail_path).resolve()))
                    _set_cell_result(image_shape, "PinX", left + image_w / 2)
                    _set_cell_result(image_shape, "PinY", cy)
                    _set_cell_result(image_shape, "Width", image_w)
                    _set_cell_result(image_shape, "Height", min(node.height, image_w))
                except Exception as exc:
                    print(f"[WARNING] Could not import thumbnail for {node.name}: {exc}")

        # Native connectors. Glue to the lower-center of the parent and the
        # upper-center of the child so a depth-based tree routes vertically.
        # GlueToPos keeps the endpoints attached if the user later moves nodes.
        for node in spec.nodes:
            parent = shape_by_path.get(node.parent_path)
            child = shape_by_path.get(node.path)
            if parent is None or child is None:
                continue
            connector = page.Drop(app.ConnectorToolDataObject, 0, 0)
            try:
                connector.CellsU("BeginX").GlueToPos(parent, 0.5, 0.0)
                connector.CellsU("EndX").GlueToPos(child, 0.5, 1.0)
            except Exception:
                # Fallback to dynamic glue on PinY, which gives Visio a
                # vertical walking preference for this top-to-bottom tree.
                try:
                    connector.CellsU("BeginX").GlueTo(parent.CellsU("PinY"))
                    connector.CellsU("EndX").GlueTo(child.CellsU("PinY"))
                except Exception:
                    _set_cell_formula(connector, "BeginX", f"Sheet.{parent.ID}!PinX")
                    _set_cell_formula(connector, "BeginY", f"Sheet.{parent.ID}!PinY")
                    _set_cell_formula(connector, "EndX", f"Sheet.{child.ID}!PinX")
                    _set_cell_formula(connector, "EndY", f"Sheet.{child.ID}!PinY")
            _set_cell_formula(connector, "LineColor", "RGB(102,102,102)")
            _set_cell_formula(connector, "EndArrow", "4")

        doc.SaveAs(str(output))
        return output
    finally:
        if doc is not None:
            try:
                doc.Close()
            except Exception:
                pass
        if app is not None and owns_app:
            try:
                app.Quit()
            except Exception:
                pass


def export_feature_tree(
    report_path: Path,
    config: dict[str, Any],
    output: Optional[Path] = None,
    drawing_files: Optional[Sequence[str]] = None,
    preview_only: bool = False,
    discover_drawings: bool = False,
    host: str = "localhost",
    port: int = 9056,
) -> dict[str, Optional[Path]]:
    visio_cfg = merge_visio_config(config)
    top, nodes, report_drawings, _payload = load_report(report_path)
    drawings = normalize_file_list(drawing_files if drawing_files is not None else report_drawings)
    if discover_drawings or (visio_cfg.get("match_workspace_drawings") and not drawings):
        try:
            live_drawings = discover_workspace_drawings(
                host=host,
                port=port,
                patterns=visio_cfg.get("drawing_patterns", ["*.drw"]),
            )
            drawings = normalize_file_list(live_drawings)
        except Exception as exc:
            print(f"[WARNING] Workspace drawing discovery failed: {exc}")

    spec = build_tree_spec(top, nodes, drawings, visio_cfg)
    if output is None:
        configured = visio_cfg.get("output")
        output = Path(configured) if configured else report_path.with_name(report_path.stem + "_high_value_tree.vsdx")
    output = output.resolve()
    if output.suffix.lower() != ".vsdx":
        output = output.with_suffix(".vsdx")

    result: dict[str, Optional[Path]] = {"vsdx": None, "svg": None, "spec": None}
    if bool(visio_cfg.get("create_tree_spec", True)):
        result["spec"] = write_tree_spec(spec, output.with_suffix(".tree.json"))
    if bool(visio_cfg.get("create_svg_preview", True)):
        result["svg"] = write_svg_preview(spec, output.with_suffix(".svg"))
    if not preview_only:
        try:
            result["vsdx"] = write_visio_com(
                spec,
                output,
                visible=bool(visio_cfg.get("visible", False)),
            )
        except Exception as exc:
            extras = []
            if result.get("svg"):
                extras.append(f"SVG preview: {result['svg']}")
            if result.get("spec"):
                extras.append(f"tree spec: {result['spec']}")
            suffix = (
                "\nNon-COM diagnostic outputs were still created: " + "; ".join(extras)
                if extras else ""
            )
            raise RuntimeError(f"{exc}{suffix}") from exc
    return result


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Create a high-value Creo feature-tree diagram in Microsoft Visio.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument(
        "report",
        type=Path,
        nargs="?",
        help="Mass-report JSON sidecar or XLSX workbook. Not required with --diagnose-com.",
    )
    p.add_argument("--config", type=Path, help="Shared report config JSON containing a visio section.")
    p.add_argument("--output", type=Path, help="Destination .vsdx file.")
    p.add_argument("--high-value", action="append", default=[], help="Additional high-value model-name substring. Repeat as needed.")
    p.add_argument("--discover-drawings", action="store_true", help="Query Creo/Windchill for workspace .DRW files.")
    p.add_argument("--host", default=None, help="CREOSON host override for drawing discovery.")
    p.add_argument("--port", type=int, default=None, help="CREOSON port override for drawing discovery.")
    p.add_argument("--preview-only", action="store_true", help="Write tree-spec/SVG only; do not start Visio.")
    p.add_argument("--visible", action="store_true", help="Show Visio while generating the diagram.")
    p.add_argument("--no-images", action="store_true", help="Do not place report thumbnails in the diagram.")
    p.add_argument(
        "--visio-progid",
        help="Override Visio COM ProgID, e.g. Visio.Application or Visio.InvisibleApp.",
    )
    p.add_argument(
        "--use-running-visio",
        action="store_true",
        help="Try an already-running Visio instance before creating a new one.",
    )
    p.add_argument(
        "--diagnose-com",
        action="store_true",
        help="Print Visio COM registration diagnostics and exit.",
    )
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.diagnose_com:
            print(json.dumps(
                visio_com_diagnostics(
                    args.visio_progid,
                    visible=bool(args.visible),
                    prefer_invisible=not bool(args.visible),
                ),
                indent=2,
            ))
            return 0

        if args.report is None:
            raise ValueError("A report JSON/XLSX path is required unless --diagnose-com is used.")

        root_cfg = load_root_config(args.config)
        visio_cfg = merge_visio_config(root_cfg)
        if args.high_value:
            visio_cfg["high_value_substrings"] = list(visio_cfg.get("high_value_substrings", [])) + args.high_value
        if args.visible:
            visio_cfg["visible"] = True
        if args.no_images:
            visio_cfg["include_images"] = False
        if args.visio_progid:
            visio_cfg["progid"] = args.visio_progid
        if args.use_running_visio:
            visio_cfg["use_running_instance"] = True
        # export_feature_tree accepts the shared root config; inject the updated nested config.
        cfg = dict(root_cfg)
        cfg["visio"] = visio_cfg
        host = args.host or str(root_cfg.get("host", root_cfg.get("creo_host", "localhost")))
        port = args.port or int(root_cfg.get("port", root_cfg.get("creo_port", 9056)))
        result = export_feature_tree(
            args.report,
            cfg,
            output=args.output,
            preview_only=args.preview_only,
            discover_drawings=args.discover_drawings,
            host=host,
            port=port,
        )
        print(f"[INFO] {APP_NAME} v{APP_VERSION}")
        for key in ("vsdx", "svg", "spec"):
            if result.get(key):
                print(f"[INFO] {key.upper()}: {result[key]}")
        return 0
    except Exception as exc:
        import traceback
        print(f"[ERROR] {type(exc).__name__}: {exc}", file=sys.stderr)
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
