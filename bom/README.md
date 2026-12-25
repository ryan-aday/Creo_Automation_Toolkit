# Creo Assembly Mass Report

A console-first Python reporting tool for **PTC Creo Parametric** using
**creopyson + CREOSON**. It converts the live assembly BOM into a structured,
hierarchy-aware Excel workbook with mass, material, ownership, creator/modifier
metadata, revision, warning flags, optional thumbnails, and category summary charts.

## Overview (v5.4)

The central design rule is that de-duplication is **parent-local**, not global.

If four identical bolts exist in the full assembly, but two occur under
`SUBASM_A` and two under `SUBASM_C`, the `BOM Hierarchy` sheet keeps one bolt
row under `SUBASM_A` with `Qty = 2` and a second bolt row under `SUBASM_C` with
`Qty = 2`. Their component indices are combined in the `Index` cell.

A separate `Unique Rollup` sheet performs the global de-duplication by model
name and lists all occurrence paths and parent assemblies.

## Main workbook sheets

- **Summary**
  - Derived overall assembly mass and top assembly revision, for reconciliation.
  - No top-level component mass breakdown.
- **Categories**
  - Mass allocated to configured categories, in configuration order.
  - Unclassified components are assigned to OTHER.
  - Each terminal occurrence contributes once; assembly subtotals are not counted again.
- **Categories Pie** (optional native Excel chart sheet)
  - Uses the Categories worksheet only; omitted when the category data are incomplete or invalid for a pie.
- **BOM Hierarchy**
  - Index / combined occurrence indices.
  - Cleaned model name and revision.
  - Mass units.
  - Individual mass.
  - Quantity under the same immediate parent occurrence.
  - Total mass.
  - Type (assembly or part).
  - Immediate owning assembly and its occurrence index.
  - Full assembly path.
  - Quantity in the full top-level assembly.
  - Native mass unit.
  - Material.
  - Category (index or filename classification, including inherited category).
  - Owner.
  - Creator / last modifier.
  - Windchill created/modified timestamps where exposed.
  - Thumbnail path.
  - Warning codes.
- **Unique Rollup**
  - One row per unique model name across the entire BOM.
  - Combined occurrence indices and all parent assemblies.
- **Warnings**
  - Mass failures.
  - Unsupported/missing mass units.
  - Non-positive or unusually high mass.
  - Default / missing material.
  - Missing owner metadata.
  - Thumbnail failures.
  - Derived assembly mass failures caused by descendant data.
- **Report Metadata**
  - Configuration and report methodology.

## Assembly mass method

Part mass comes from `file_massprops()`.

Assembly mass is **not** taken from `file_massprops()` because some Creo /
CREOSON combinations can return unusable values for assemblies. Instead, each
assembly occurrence is recursively evaluated as:

```text
assembly occurrence mass = sum(direct child occurrence masses)
```

Since child assembly masses are themselves derived recursively, this produces a
top-level assembly mass from the leaf parts while preserving quantities.

All recognized part masses are first converted to kilograms internally and then
converted to the chosen report unit. This prevents mixed model units from being
summed directly.

Supported built-in units:

- kg
- g
- mg
- lb / lbm
- oz
- tonne

Extend `MASS_UNIT_TO_KG` in the script if your site returns a different unit
string.

## Ownership and Windchill metadata

Default owner priority:

```text
OWNER
DESIGNER
DRAWN_BY
PTC_WM_CREATED_BY
```

Default creator priority:

```text
PTC_WM_CREATED_BY
CREATED_BY
CREATOR
```

Default modifier priority:

```text
PTC_WM_MODIFIED_BY
MODIFIED_BY
LAST_MODIFIED_BY
```

For Windchill-managed models, `PTC_WM_CREATED_BY`,
`PTC_WM_MODIFIED_BY`, `PTC_WM_CREATED_ON`, and `PTC_WM_MODIFIED_ON` are
available only when those system attributes are mapped/exposed to Creo. CREOSON
itself provides limited Windchill workspace operations; this script therefore
uses the model parameters that Creo can see instead of attempting a direct
Windchill database query.

## Thumbnail behavior

With `--thumbnails`, each unique model is displayed and exported once as a JPEG.

The script searches saved model views in this default priority:

1. `ISO`
2. `ISOMETRIC`
3. `TRIMETRIC`
4. `DEFAULT`
5. First available saved view

The image is embedded in Excel and the original JPEG path is retained as a
clickable link.

Because this is based on the saved model view, use your site's normal ISO view
name via repeated `--thumbnail-view` options if necessary.

## Installation

Use the Python installation that can communicate with your local CREOSON server.

```bash
python -m pip install -r requirements.txt
```

You must already have:

1. Creo Parametric running or startable.
2. CREOSON configured for that Creo installation.
3. The assembly and required dependencies available to the Creo session /
   workspace.

## Basic usage

Use the current active Creo assembly:

```bash
python creo_assembly_mass_report.py
```

Specify an assembly and output file:

```bash
python creo_assembly_mass_report.py \
  --assembly MAIN_ASSEMBLY.asm \
  --output reports/main_assembly_mass.xlsx
```

On Windows PowerShell:

```powershell
python .\creo_assembly_mass_report.py `
  --assembly MAIN_ASSEMBLY.asm `
  --output .\reports\main_assembly_mass.xlsx
```

With thumbnails and Creo 11:

```powershell
python .\creo_assembly_mass_report.py `
  --assembly MAIN_ASSEMBLY.asm `
  --creo-version 11 `
  --thumbnails `
  --thumbnail-view ISO `
  --thumbnail-view ISOMETRIC
```

## Custom categories

Index rules take priority globally. The longest matching whole-segment index prefix wins;
for filename-only matches, configuration order determines priority.

For example:

```powershell
python .\creo_assembly_mass_report.py `
  --category "FASTENER=NAS,MS,AN" `
  --category "ASE=ASE" `
  --category "HARNESS=HARNESS,WIRE"
```

FASTENER is an ordinary configured category in v5.4. Each occurrence contributes to
exactly one category. Index rules can override filename-based FASTENER classification.
Unclassified descendants inherit a classified parent category; descendants with their
own matching rule use that rule. Completely unmatched branches go to OTHER.

If you define categories from the command line, those entries replace the
default category set.

## Custom owner / creator / modifier parameters

```powershell
python .\creo_assembly_mass_report.py `
  --owner-parameter RESPONSIBLE_ENGINEER `
  --owner-parameter OWNER `
  --creator-parameter PTC_WM_CREATED_BY `
  --modifier-parameter PTC_WM_MODIFIED_BY
```

Repeated options define priority order.

## JSON configuration

Copy `config.example.json` and customize it:

```powershell
python .\creo_assembly_mass_report.py `
  --config .\config.example.json `
  --assembly MAIN_ASSEMBLY.asm
```

Command-line arguments override matching JSON settings.

## Notes on warnings

- `Inf` in the Excel mass columns is intentional: it means the source mass could
  not be read or safely converted.
- A non-finite leaf-part mass propagates upward to every containing assembly.
- `MATERIAL_DEFAULT_OR_MISSING` is raised if the current material is blank,
  contains `DEFAULT`, or contains `_NO_MATL_ASSIGNED`.
- The default high-mass threshold is `50` in the chosen report unit.

## CREOSON / creopyson API calls used

The implementation uses public creopyson client methods including:

- `bom_get_paths(..., paths=True)`
- `file_massprops()`
- `file_get_mass_units()`
- `file_get_cur_material()`
- `parameter_list()`
- `view_list()`
- `view_activate()`
- `interface_export_image()`

## Recommended validation on your installation

Before using the report for release/signoff, validate one known assembly with:

1. A repeated fastener under one subassembly.
2. The same fastener under a second subassembly.
3. A nested subassembly.
4. A deliberately missing/default material.
5. A model with known `PTC_WM_CREATED_BY` / `PTC_WM_MODIFIED_BY` values.
6. A known part mass in each mass unit your organization uses.
7. A known top-level mass from Creo for comparison with the recursive rollup.

CREOSON behavior can vary with Creo version, Windchill mapping, simplified
representations, and local model standards, so this validation step is
important.

---

# Version 3: Wiring Harness Mass Analysis

Version 3 adds `harness_mass_report.py`, a separate Cabling-focused workflow.
The base assembly report also writes a machine-readable JSON sidecar beside the
XLSX workbook, for example:

```text
MAIN_ASSEMBLY_mass_report.xlsx
MAIN_ASSEMBLY_mass_report.json
```

## Cleaner person fields

The BOM worksheets now show the values people care about:

- `Owner`
- `Created By`
- `Last Modified By`
- `Created On`
- `Modified On`

The repetitive `Owner Parameter`, `Created By Parameter`, and
`Modified By Parameter` columns have been removed from the BOM worksheets. The
script can still use a prioritized list of Creo/Windchill parameter names
internally to locate those values.

## Harness discovery

By default the harness script searches assembly names for `_ROUT`. Additional or
replacement tokens can be supplied in `harness_config.example.json` or from the
command line:

```powershell
python .\harness_mass_report.py .\MAIN_ASSEMBLY_mass_report.json `
  --token _ROUT `
  --token _HARNESS
```

The source can be either the JSON sidecar or the Excel workbook. Only matching
`.asm` models are selected.

## Generating one XML per harness

Creo Parametric Cabling can export logical data as Creo Schematics XML. CREOSON
does not expose a dedicated Cabling XML-export endpoint, so the automation uses
`interface_mapkey()`.

Record a mapkey in your own Creo release that performs:

```text
Cabling -> Logical Data -> Export -> Creo Schematic
```

Save the mapkey script body in a text file and replace the recorded output path
with this exact placeholder:

```text
{xml_path}
```

Then set `mapkey_template` in `harness_config.example.json`, or copy
`cabling_export_mapkey.example.txt` and use it as your starting point.

Run:

```powershell
python .\harness_mass_report.py .\MAIN_ASSEMBLY_mass_report.json `
  --config .\harness_config.json `
  --export-xml `
  --excel .\MAIN_ASSEMBLY_mass_report.xlsx
```

The script displays/activates each discovered routing assembly, substitutes a
unique XML destination into the mapkey, executes the mapkey through CREOSON,
and waits for the XML to appear in the configured XML directory.

If the XML files already exist, omit `--export-xml`; the remaining analysis is
fully automatic.

## XML parsing model

The parser uses Python's standard `xml.etree.ElementTree` library and converts
XML element attributes/parameter entries into normalized dictionaries. It is
intentionally schema-tolerant because Creo/Schematics XML varies between
versions and site conventions.

It searches spool records for fields such as:

- `SPOOL_NAME`
- `TYPE` / `OBJ_TYPE`
- `WIRE_GAUGE`
- `THICKNESS`, `DIAMETER`, or `OUTER_DIAMETER`
- `DENSITY`
- `MASS_UNITS`
- `UNITS`
- insulation/material/construction metadata

It searches connection records for:

- connection/wire/cable name
- spool reference
- routed length
- length units
- from/to references when present

## Wire and cable mass equations

### Creo spool linear-density mode — default

PTC defines Cabling spool `DENSITY` as a **linear density** in mass per unit
length. Accordingly, the default calculation is:

```text
m_wire = lambda * L
```

where:

- `m_wire` = wire/cable mass
- `lambda` = spool linear density
- `L` = routed connection length

Diameter is **not multiplied into this equation**, because it is already
implicitly represented by the spool's linear density.

### Volumetric-density mode

For custom XML where density represents material density instead of Creo linear
density, set:

```json
"density_mode": "volumetric"
```

The calculation becomes:

```text
A = pi*d^2/4
m_wire = rho*A*L
```

where `rho` is volumetric density and `d` is diameter.

### Gauge fallback

If XML does not contain `THICKNESS` / diameter but contains an AWG gauge, the
script derives the **bare conductor diameter** from:

```text
d_mm = 0.127 * 92^((36-AWG)/39)
```

This is deliberately reported as an `AWG bare-conductor fallback`, because the
insulated outside diameter can be materially larger. Explicit Creo spool
`THICKNESS` is preferred whenever present.

## Tape mass

When tape is only cosmetic in Creo, a rule can specify width, thickness,
material density, overlap, and either a length override or a factor applied to
the routed connection length.

For helical tape wrapping:

```text
pitch = width * (1 - overlap)
L_tape = L_axial * sqrt(1 + (pi*D/pitch)^2)
V_tape = L_tape * width * thickness
m_tape = rho_tape * V_tape
```

An areal-density input may be used instead of volumetric density.

## Overbraid mass

For an assumed thin overbraid shell:

```text
A_surface = pi*D*L
V_braid ~= A_surface * thickness * coverage
m_braid = rho_braid * V_braid
```

Alternatively, if an areal density is known:

```text
m_braid = areal_density * A_surface * coverage
```

The `coverage_fraction` is useful because braided sleeving is not a fully dense
solid cylindrical shell.

## Cosmetic-rule example

See `harness_config.example.json`. A rule can be scoped independently by both
harness and connection wildcard patterns:

```json
{
  "name": "HARNESS_TAPE",
  "kind": "tape",
  "harness_pattern": "*_ROUT*",
  "connection_pattern": "PWR_*",
  "thickness_mm": 0.13,
  "width_mm": 19.0,
  "material_density_kg_m3": 1200.0,
  "overlap_fraction": 0.5,
  "length_factor": 1.0
}
```

A fixed cosmetic application length can be supplied with `length_m` when the
covering length does not match the routed connection length.

## Harness workbook sheets

Running the harness analyzer against an Excel report adds/replaces:

### `Harness Masses`

A detailed connection-level table containing:

- source assembly index
- harness assembly
- immediate owning assembly
- owner
- creator
- last modifier
- connection name
- spool/covering name
- item type
- wire gauge
- effective diameter
- density mode and normalized density
- routed/application length
- calculated mass
- from/to references
- material/construction field
- assumptions / diameter source
- XML source file
- warnings

Tape and overbraid assumption rows are visually separated from ordinary
wire/cable rows.

### `Harness Summary`

One row per routing assembly containing:

- harness/model name and source indices
- immediate assembly
- owner/creator/modifier
- XML path
- number of parsed spools
- number of connections
- calculated total harness mass
- unresolved row count
- warnings

A harness-mass bar chart is added to the summary sheet.

## Suggested workflow

```powershell
# 1. Build the ordinary assembly report + JSON sidecar.
python .\creo_assembly_mass_report.py `
  --assembly MAIN_ASSEMBLY.asm `
  --output .\MAIN_ASSEMBLY_mass_report.xlsx

# 2. Discover routing assemblies, export their XML, calculate mass,
#    and attach Harness Masses / Harness Summary to the workbook.
python .\harness_mass_report.py .\MAIN_ASSEMBLY_mass_report.json `
  --config .\harness_config.json `
  --export-xml `
  --excel .\MAIN_ASSEMBLY_mass_report.xlsx
```

For the first validation run, compare at least one known harness against Creo
Cabling mass properties and manually check the XML spool density units and
connection lengths. Site-specific spool libraries sometimes use nonstandard
unit strings; add aliases if your installation does.

---

# Version 4: High-Value Visio Feature-Tree Export

Version 4 adds a hierarchy-aware Visio export to the original
`creo_assembly_mass_report.py` and also includes the independent
`visio_tree_export.py` troubleshooting utility.

The feature tree is occurrence-based rather than globally de-duplicated. This
is important because the component index is the hierarchy key:

```text
0
├── 0.1
│   ├── 0.1.1
│   └── 0.1.2
│       └── 0.1.2.6
└── 0.2
```

`0.1.2.6` therefore always connects directly to `0.1.2`; the diagram does not
infer parentage from model names.

## Selecting high-value models

A model is considered high-value when **either** of these tests succeeds.

### 1. Explicit configured substrings

The shared `config.example.json` can contain:

```json
"visio": {
  "high_value_substrings": [
    "13810001",
    "13812421",
    "13817000"
  ]
}
```

Matching is case-insensitive and checks the complete Creo model filename.

You can add values from the command line as well:

```powershell
python .\creo_assembly_mass_report.py `
  --assembly MAIN_ASSEMBLY.asm `
  --output .\MAIN_ASSEMBLY_mass_report.xlsx `
  --visio `
  --visio-high-value 13810001 `
  --visio-high-value 13812421
```

### 2. Drawings present in the workspace

When `match_workspace_drawings` is enabled, the integrated script queries the
active Windchill workspace for `.DRW` files. If Windchill listing is not
available it falls back to the Creo working directory/session where possible.

The default `prefix_boundary` rule intentionally supports the following naming
conventions:

```text
13810001.DRW  ->  13810001-001.PRT
13812421.DRW  ->  13812421_insert_text.ASM
```

The drawing stem must be followed by a normal separator such as `-` or `_`, so
`13810001.DRW` does not loosely match an unrelated `138100011.PRT`.

Available drawing-match modes are:

- `prefix_boundary` — recommended/default.
- `prefix` — any model name beginning with the drawing stem.
- `substring` — most permissive; drawing/model stem may occur inside the other.

## Ancestor/context nodes

By default `include_ancestors` is `true`.

This means that if only `0.1.2.6` is high-value, the diagram still includes
`0`, `0.1`, and `0.1.2` as context nodes so the high-value component can be
mapped to its actual immediate subassembly. Context nodes use a more subdued
style than selected high-value nodes.

## Depth-row layout

Nodes at the same hierarchy depth are assigned the same vertical position.
For example:

```text
0.1.1.2
0.1.2.4
```

both have depth 4 and therefore appear on the same diagram row.

Horizontal placement is subtree-aware rather than simple sequential placement:
leaf nodes are distributed left-to-right and each parent is centered over its
retained children. The page width expands automatically for broad trees instead
of wrapping a depth level onto multiple rows.

## Thumbnail images

When both of the following are true:

```json
"thumbnails": true,
"visio": {
  "include_images": true
}
```

the Visio export reuses the ISO/model JPEGs already generated by the mass-report
script. It does not re-render the models a second time.

If a thumbnail is missing, the feature-tree node is still generated normally.

## Integrated Visio generation

The simplest command is:

```powershell
python .\creo_assembly_mass_report.py `
  --assembly MAIN_ASSEMBLY.asm `
  --output .\MAIN_ASSEMBLY_mass_report.xlsx `
  --config .\config.json `
  --thumbnails `
  --visio
```

Or enable it entirely in `config.json`:

```json
"visio": {
  "enabled": true,
  "output": "MAIN_ASSEMBLY_high_value_tree.vsdx",
  "high_value_substrings": ["13810001", "13812421"],
  "match_workspace_drawings": true,
  "include_ancestors": true,
  "include_images": true
}
```

The normal report now stores an occurrence-level hierarchy and any discovered
workspace drawing names in its JSON sidecar. That makes the same hierarchy
available to the independent exporter without re-querying the full BOM.

## Native Visio output

The `.vsdx` backend uses Microsoft Visio COM automation. Therefore native Visio
creation requires:

- Windows.
- Microsoft Visio desktop installed.
- `pywin32` installed in the Python environment running the script.

The exporter creates ordinary editable Visio rectangles and native dynamic
connectors. Parent/child connectors are glued to the shapes so the diagram can
still be edited after generation.

By default Visio runs hidden. Set:

```json
"visible": true
```

or use:

```powershell
--visio-visible
```

to watch the diagram being built.

## Standalone troubleshooting exporter

If report generation works but the Visio integration does not, run the same
feature-tree export independently:

```powershell
python .\visio_tree_export.py `
  .\MAIN_ASSEMBLY_mass_report.json `
  --config .\config.json `
  --output .\MAIN_ASSEMBLY_high_value_tree.vsdx
```

It also accepts the Excel workbook:

```powershell
python .\visio_tree_export.py `
  .\MAIN_ASSEMBLY_mass_report.xlsx `
  --config .\config.json
```

The JSON input is preferred because Version 4 stores the exact ungrouped
occurrence tree there.

If the JSON was created before workspace drawing discovery or the standalone
script is being run independently, use:

```powershell
python .\visio_tree_export.py `
  .\MAIN_ASSEMBLY_mass_report.json `
  --config .\config.json `
  --discover-drawings
```

## Preview-only diagnostic mode

A Visio installation is **not** required to test selection and tree layout.
Run:

```powershell
python .\visio_tree_export.py `
  .\MAIN_ASSEMBLY_mass_report.json `
  --config .\config.json `
  --preview-only
```

This produces:

```text
MAIN_ASSEMBLY_mass_report_high_value_tree.svg
MAIN_ASSEMBLY_mass_report_high_value_tree.tree.json
```

The SVG is useful for visually checking:

- which models were selected;
- whether the expected ancestor chain was retained;
- whether indices are mapped to the correct parent;
- whether the depth rows look correct;
- whether cached thumbnails resolve correctly.

The `.tree.json` file records each node's position, selection reason, matched
drawing names, parent index, and the generated edges. It is intended to make
COM/Visio problems distinguishable from hierarchy-selection problems.

## Failure behavior in the integrated report

`visio.required` defaults to `false`.

Therefore a missing Visio installation or COM error does **not** destroy an
otherwise valid Excel/JSON mass report. The console prints the Visio error and
the rest of the report remains available. Set:

```json
"required": true
```

if your release workflow requires Visio generation to succeed before the report
run is considered successful.

## Shared configuration file

`config.example.json` now contains report, Visio, and harness settings in one
file. `harness_mass_report.py` remains backward-compatible with the original
flat `harness_config.json`, but it can also read the nested `harness` object from
the shared config.


## Visio COM troubleshooting (`Invalid class string`)

If native `.vsdx` generation reports:

```text
(-2147221005, 'Invalid class string')
```

Windows failed while resolving a Microsoft Visio COM Automation class. This is
separate from the Creo hierarchy, high-value selection, and tree-layout logic.

Version 4.1 tries `Visio.InvisibleApp`, `Visio.Application`, versioned
application ProgIDs, and a `Dispatch()` fallback. It also reports the Visio
ProgIDs/CLSIDs that Windows exposes to the current Python process.

Run:

```powershell
python .\visio_tree_export.py --diagnose-com
```

Also test the Windows registration directly:

```powershell
New-Object -ComObject Visio.Application
```

or:

```powershell
python -c "import win32com.client; print(win32com.client.Dispatch('Visio.Application').Version)"
```

If those fail, verify that the full desktop Microsoft Visio application is
installed. Visio for the web and Visio Viewer do not provide the desktop
Automation server.

If desktop Visio is installed but the class is not registered, close Visio and
run the installed `VISIO.EXE` with `/r` to register Visio or `/s` for silent
registration, then retry.

A specific ProgID can be forced with:

```powershell
python .\visio_tree_export.py .\MAIN_ASSEMBLY_mass_report.json `
  --config .\config.json `
  --visio-progid Visio.InvisibleApp
```

The integrated report accepts:

```powershell
python .\creo_assembly_mass_report.py `
  --assembly MAIN_ASSEMBLY.asm `
  --visio `
  --visio-progid Visio.InvisibleApp
```

Use `--use-running-visio` in the standalone exporter or
`--visio-use-running` in the integrated report to try an existing Visio
instance first.

The SVG preview and `.tree.json` are generated before native COM export, so
they remain available even if native `.vsdx` creation fails.

## v5 additions

Categories accept legacy filename lists, `index:0.2` entries, or objects with `filename_substrings` and `index_prefixes`. Prefixes match whole path segments, including the branch itself. For current category rules and chart behavior, see v5.4 below. Density is the native Creo mass-properties density when returned, not a converted SI value; missing values remain blank. Material is retained. Descriptor lookup uses an optional Excel file, header names and longest matching substring (ties combined); paths are relative to config. Visio retains one node per occurrence and displays total identical siblings as QTY, not a multiplier for each node. Older JSON may lack material. Windows COM and live Creo require local validation.

## v5.1: BOM column ordering and index priority

Set `column_order` in the shared JSON configuration to a list of exact BOM header names (see config.example.json for all 26). The listed columns appear first, in that order, in both BOM Hierarchy and Unique Rollup. Unlisted columns are appended in their original order; none are deleted. An empty list preserves the original order. Unknown or repeated headers raise a configuration error. Formatting, widths, hyperlinks and thumbnail anchors follow the header. Other worksheet column layouts are independent of BOM column ordering.

Index rules take priority over filename rules globally. Exact matches and deepest matching index prefixes win, with configuration order breaking ties. Trailing dots are accepted; `2.3` does not match `0.1.2.3`. The Categories summary counts terminal occurrence masses once and allows more specific descendant classifications to override inherited categories. Fasteners within index-classified branches inherit those classifications unless a more specific index rule applies.

Offline checks: `python -m unittest discover -s tests -v`. Live Creo and Visio are not required for these tests.

## Desktop GUI (v5.2 launcher)
Run `python report_gui.py` after installing requirements. Tkinter is included with standard Windows Python. Load or save a shared configuration, edit dedicated tabs, and select a workflow on Run. Advanced JSON preserves additional settings; dedicated tabs take precedence. Categories and harness rules are edited as JSON. Output override is XLSX for mass report, VSDX for Visio, JSON for harness. The launcher uses a temporary config in the selected configuration directory (which must be writable), preserving relative paths, and runs subprocesses from that directory. The harness workbook update is optional; back up the workbook first. Cancellation may leave partial output or external applications open. GUI and live Creo/Visio were not tested on Windows; command construction and syntax were checked offline.

## v5.3 Visio selection
Drawing matches take priority over redlist matches, but either selects the occurrence. Use `visio.high_value_substrings` for broad literal substrings such as `1381`; whitespace is stripped and case ignored. The tree JSON includes `selection_priority` and all matching reasons. Keep `drawing_match_mode` set to `prefix_boundary` to reject false drawing prefixes. Use `--discover-drawings` to refresh the saved drawing inventory; otherwise the report snapshot is used when available.


## v5.4 — Categories, revision, filename cleanup

- The former top-level mass breakdown and Main Level Summary / Main Level Pie are
  removed. The `Summary` worksheet retains the total derived assembly mass and the
  top assembly revision. `Categories` lists category totals, including zero-mass
  configured categories and OTHER. `Categories Pie` is a native Excel chart sheet
  when `summary_pie` is true and the category masses are complete, finite,
  nonnegative, and sum to a positive value.
- Index matching remains anchored at the beginning and respects dot-delimited
  segments. For example, `0.2` matches `0.2.1`, not `0.20` or `0.1.0.2`.
  More specific index rules override broader ones. Index matches override filename
  matches. Without a direct match, a child inherits its parent's category.
  Uncategorized mass is never broken out by top-level model name.
- Both BOM worksheets have a text **Revision** column. The new example config places
  it immediately after Name. When using an older config, add "Revision" to
  `column_order` where desired; otherwise it is automatically appended.
  Revision values are taken from the first nonempty configured model parameter.
  Default priority is `PTC_WM_REVISION`, `REVISION`, `REV`.
  Set `"revision_parameters": ["YOUR_REVISION_PARAM", "PTC_WM_REVISION"]`
  in your own config, use the GUI's revision-parameter field, or repeat the
  `--revision-parameter` flag. An unavailable revision is blank (JSON null);
  a numbered Creo disk save suffix such as .prt.12 is not a Windchill revision.
  The parameter must be accessible to Creo / CREOSON in your environment.
- Complete angle-bracket annotations are removed from reported model names.
  For example, `13810552VLT-001<GENERIC>.PRT` becomes
  `13810552VLT-001.PRT`; multiple annotations are removed. The model extension
  and other characters are retained. Cleanup also applies to parent names,
  hierarchy paths, drawing/descriptor/category matching and Visio labels.
  The original model references are retained internally for live Creo calls
  and grouping; two distinct original model references are not forcibly merged
  merely because their cleaned report names are identical.
- The JSON sidecar retains its existing schema identifier with additive
  `revision`, `top_assembly_revision`, and `category_masses` fields. JSON
  category totals use `report_mass_unit`; unresolved category mass is null
  (shown as Inf in Excel). Standalone Visio consumes both older and new reports,
  displays revisions when available, and retains the index-link repair from
  v1.2.1. Harness reports also carry the revision where available.
- Extract the entire archive together: the three reporting scripts now import
  the small shared helper `model_names.py`. Do not replace only a single .py
  file without copying the helper. Keep your existing configuration or merge
  the new settings into it. To run the GUI, launch `python report_gui.py`.
- Regression tests: `python -m unittest discover -s tests -v`. Tests include
  category mass reconciliation, prefix priority, name cleanup, revision
  propagation, Excel chartsheet round trips, JSON/XLSX Visio ingestion and
  layout after inconsistent parent links. Live Creo / Windchill and Windows
  Visio COM were not tested in the offline environment.
