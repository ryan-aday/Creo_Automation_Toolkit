# Creo Surface Tolerance Feasibility — staged starter v0.1.0

A **working, deliberately narrow** Python starter that connects color-coded Creo/STEP surfaces to analytic geometry and conservative mechanical tolerance checks. It supports **Creopyson/CREOSON** for live-model metadata and STEP export/import, **Open Cascade (OCP)** for exact B-rep surfaces/face colors, and an optional **Streamlit** interface.

> **Safety / engineering status:** prototype screening only. NOT a qualified GD&T engine, production release decision, seal design approval, or proof of machinability. A color is a *semantic hint*, not an automatically transferred tolerance or a guarantee that two faces mate. Validate each generated face pairing in Creo.

## Included geometry and what was actually verified

The `examples/` directory contains **two color-preserving, multi-component STEP assemblies** generated programmatically from CadQuery and OCP:

| STEP | Features | Nominal geometry |
|---|---|---|
| `example_face_gland_assembly.step` | Annular-groove housing (blue floor, two green cylinders) and positioned mating lid (purple lower face) | Floor z = 7.35 mm; housing top/lid bottom z = 10 mm; groove radii 14 and 18.7 mm; **depth 2.65 mm**, **width 4.70 mm** |
| `example_radial_clearance_and_wall.step` | Shaft orange OD, sleeve orange bore, separate tube with two red cylindrical wall limits | Shaft radius 10 mm, sleeve bore radius 10.2 mm (**0.20 mm radial clearance**); red tube radii 20 and 21.5 mm (**1.50 mm wall**) |

They are **importable into Creo Parametric** and can be saved there as Creo-managed imported-feature models. They are **not** genuine `.PRT/.ASM` files with native Creo extrusion/assembly feature histories. The Creo/CREOSON bridge has not been run on a live Creo workstation in this environment.

The automated test suite verifies STEP **color retention after export/import**, translated assembly occurrence positioning, gland width/height extraction, nominal radial clearances, wall thickness, interval arithmetic, O-ring squeeze/fill, and B-rep Boolean collision distinction. See `docs/VALIDATION.md` and `tests/`.

## Setup on Windows (same workstation as Creo)

1. Install a supported Python and create a dedicated environment. Tested in this package-building environment with Python 3.13 + preinstalled CadQuery/OCP; additional machine/Creo compatibility must be checked locally.

   ```powershell
   py -3.13 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install --upgrade pip
   python -m pip install -e ".[all]"
   ```

   If CadQuery wheels are unavailable for your Python release, use a compatible Python release (commonly 3.11/3.12) or a conda-forge environment with CadQuery/OCP.

2. For independent (offline) testing, no Creo installation is required:

   ```powershell
   python -m tolstack.cli generate-demo --out examples
   python -m tolstack.cli analyze --step examples/example_face_gland_assembly.step --config examples/example_tolerances.json --out examples/gland_report.json
   python -m tolstack.cli analyze --step examples/example_radial_clearance_and_wall.step --config examples/example_tolerances.json --out examples/clearance_wall_report.json
   pytest -q
   ```

3. Run the optional UI:

   ```powershell
   streamlit run streamlit_app.py
   ```

   Upload a STEP file and matching tolerance JSON. The UI shows categorized findings and a per-face property table, with downloadable JSON. A navigable solid 3D viewport is **not implemented yet**. The interface includes a nominal component-pair contact/interference table.

## Creo workflows

**Bring the example design into Creo:** Open the bundled STEP assembly directly in Creo using its normal File > Open/Import workflow, or install and run CREOSON and use:

```powershell
python -m tolstack.cli creo-import-demo --step examples/example_face_gland_assembly.step --model-name TOLERANCE_DEMO
```

This will create imported geometry in the live session. Check that face appearances survive, then save from Creo if desired. CREOSON must be running and connected to Creo.

**Analyze an actual Creo assembly:** apply actual surface appearances to faces (not temporary selection highlighting) and export a color-preserving AP214/AP242 STEP with face styles. If CREOSON is installed/configured:

```powershell
python -m tolstack.cli creo-export --out exported --filename current_assembly.step
python -m tolstack.cli analyze --step exported/current_assembly.step --config examples/example_tolerances.json --out exported/assessment.json
```

`creo-export` requests native model dimensions (`dimension_list_detail`) and surface ID/bounding information (`geometry_get_surfaces`) in a companion `_creo_metadata.json`; these **are not mapped to STEP face IDs** yet. The tolerance JSON is manual and must correspond to the actual geometric features. This prototype strictly assumes **millimeter analysis units**; it rejects `units` values other than `mm`. The CREOSON export requires a configured Creo STEP export profile that *retains surface colors*; this varies by installation. Use the local output paths visible to both Creo and Python.

If the STEP reimport returns only `uncolored`/`unknown_color`, correct the export profile/appearance mapping. Never silently assume the active Creo selection highlight is exportable face color.

## Color semantics

| Role | RGB 0..1 | Expected face |
|---|---|---|
| `gland_floor` (blue) | `(0.23, 0.48, 0.87)` | Axial gland floor, planar |
| `gland_wall` (green) | `(0.25, 0.65, 0.43)` | Exactly two coaxial cylindrical groove sidewalls |
| `mating_seal` (purple) | `(0.63, 0.42, 0.85)` | Opposing planar lid face on different part |
| `clearance` (orange) | `(0.90, 0.64, 0.23)` | Coaxial shaft OD and sleeve ID on different parts |
| `critical_wall` (red) | `(0.86, 0.32, 0.32)` | Coaxial inner and outer walls within one part |
| `datum` (grey-blue) | `(0.55, 0.60, 0.68)` | Reserved for future datum module |
| `neutral` (light grey) | `(0.73, 0.76, 0.78)` | Non-critical faces |

The default face-matching tolerance is a Euclidean distance of 0.045 in normalized RGB. Modify `src/tolstack/colors.py` when using your own Creo standard appearances. The recognized labels and exact values are also in the JSON report (`color_roles`, `faces`).

## Mathematical models

### 1) Worst-case linear stacks

For a nominal base value `b` and signed dimension terms `a_i x_i`:

`Y = b + sum(a_i * x_i)`

The interval engine chooses the correct lower/upper contribution for each signed coefficient (rather than simply adding all plus tolerances). An optional RSS estimate assumes *independent centered normal* contributors with each supplied tolerance representing 3σ. **RSS is not a substitute for process capability, correlations, or GD&T.**

### 2) Static rectangular face O-ring groove

For O-ring cross-sectional diameter `d`, effective installed gland height `H`, and groove width `G`:

- Squeeze: `S [%] = 100 * (1 - H/d)`.
- Worst minimum squeeze: `100 * (1 - Hmax/dmin)`.
- Worst maximum squeeze: `100 * (1 - Hmin/dmax)`.
- Approximate 2D cross-sectional fill: `F [%] = 100*pi*d**2/(4*G*H)`.
- Worst maximum fill: `100*pi*dmax**2/(4*Gmin*Hmin)`.

This simplified calculation assumes the seal centerline sits at the effective groove centerline, the cross section remains circular before installation, negligible stretch, zero swelling, no gland corner radii, and no thermal effects. The design-check thresholds in the example config (15–30% squeeze, max 85% fill) are **illustrative, configurable screening limits** rather than universal Parker requirements.

The height `Hnom` is extracted as the plane-to-plane distance between the *blue floor* and *purple mating plane*, not simply the housing floor-to-top dimension if assembly closure deviates. Extra height terms can be added with their signed coefficients. The calculation propagates worst-case limits; it does not create GD&T associations automatically.

### 3) Radial clearance / wall and nominal collisions

A paired pair of orange coaxial cylinders measures `(large radius - small radius)` and applies user-supplied bore/shaft radial tolerance limits. Two red cylinders in one part provide a nominal radial wall thickness and a simplified manufacturing tolerance envelope. These only address **coaxial axis-aligned cylindrical surfaces** and do **not** include eccentricity, runout, non-circularity, local overcut, machining stock, and other GD&T.

OCP also computes `BRepExtrema_DistShapeShape` nominal minimum separation and `BRepAlgoAPI_Common` Boolean intersection volume for each component pair in a STEP assembly. `contact` is distinguished from a positive-volume `interference`. To protect large models, the initial implementation refuses more than **200 solid pairs**. Collision analysis checks the **nominal imported geometry**, not all tolerance extremes.

## File layout

```text
src/tolstack/
    __init__.py          Version
    colors.py            Role/palette classification
    examples.py          Generate 2 color-tagged STEP assembly fixtures
    geometry.py          XDE STEP color/face extraction, gland & cylinder pairing, nominal B-rep collisions
    intervals.py         Interval arithmetic and RSS
    seals.py             Static face seal squeeze/fill calculations
    engine.py            Rule-based tolerance workflow + JSON report
    creo.py              Optional Creopyson live export/import and metadata capture
    cli.py               generate-demo / analyze / creo-export / creo-import-demo
streamlit_app.py         Optional inspection UI
examples/                Two reference STEP assemblies, tolerance JSON, verified reports
pytest tests/            Geometry and numerical regression tests
```

## Staged roadmap

- **Stage 1 (in this release):** Recognize preserved surface colors, analytical face geometry, axial annular face-seal glands, radial cylinder pairs; report worst-case squeeze/fill and wall/clearance; evaluate nominal B-rep solid intersections; connect optional Creo metadata.
- **Stage 2:** Face selection and stable face signature mapping across STEP and native Creo regeneration; select chains for actual source dimensions/plus-minus tolerances; allow users to confirm inferred mating features; feature/assembly hierarchy filters; parallel/normal face offsets for non-axial geometry.
- **Stage 3:** GD&T datum reference frames and material conditions, toleranced 3D surface envelopes, local material-removal/overcut checks, eccentricity and offset seals, true radial gland cross sections; configurable O-ring catalogs/material thermal models.
- **Stage 4:** Statistical/Monte Carlo assembly variation with correlation, tolerance allocation/optimization, persistent manufacturing acceptance rules, visual 3D inspection and technical reports.

## Primary references

- Creopyson functions and usage: https://creopyson.readthedocs.io/en/latest/creopyson.html
- OCP / Open CASCADE XDE STEP reader: https://github.com/Open-Cascade-SAS/OCCT/blob/master/src/DataExchange/TKDESTEP/STEPCAFControl/STEPCAFControl_Reader.hxx
- Parker O-Ring Handbook ORD 5700: https://www.parker.com/content/dam/Parker-com/Literature/O-Ring-Division-Literature/ORD-5700.pdf

