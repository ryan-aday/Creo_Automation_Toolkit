# Devin × Creo CAD Copilot GUI

A deployable Streamlit GUI that gives a ChatGPT-style front end to **Devin AI for CAD planning** and a **local Creopyson/CREOSON executor** for conservative Creo Parametric automation.

## What this release does

- Chat-style Devin session: create a session, continue the same session, refresh messages, and import the newest `CAD_PLAN_JSON` response.
- Creo inspection: load a `.PRT` or `.ASM` in Creo and extract dimensions, feature information, bounding box, and assembly BOM paths when supported.
- Assembly-aware prompting: the inspected assembly context is supplied to Devin so it can reason from real Creo names instead of inventing them.
- Human-reviewed JSON plan: the AI conversation itself is **never executed**.
- Live preflight: the GUI verifies every requested dimension name exists in the target model before changing it.
- Allowlisted execution: edits existing named dimensions, regenerates, verifies values, and saves the working copy.
- Drawing support: creates a drawing from an existing Creo drawing template and can add general and projected views.
- Audit download: records important GUI actions during the current Streamlit session.

## Important architecture boundary

Devin is remote. CREOSON normally listens on the local Creo workstation. Therefore:

1. **Planner-only deployment:** the Streamlit GUI may run on another machine/cloud and can chat with Devin, edit plans, and load saved context JSON.
2. **Local Creo deployment:** run Streamlit on the Windows workstation (or trusted LAN host) that can reach CREOSON. This is the mode that can inspect and modify Creo.

Do **not** expose CREOSON directly to the public internet.

## Installation on the Creo workstation

1. Start Creo Parametric and CREOSON/J-Link.
2. Install Python, then from this folder:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

3. Copy `.env.example` to `.env` and populate the Devin values. A Devin service-user API key normally begins with `cog_`; the organization ID normally begins with `org-`.
4. Run:

```powershell
streamlit run app.py
```

or double-click `run_gui.bat`.

## Recommended user workflow

1. Create a disposable/working copy of the target Creo part or assembly.
2. In **Creo Context**, enter the actual `.PRT`/`.ASM` name and click **Inspect in Creo**.
3. In **Chat**, request the design change in normal language. Include intent such as dimensions, datum usage, assembly relationship, and drawing requirements.
4. Refresh the conversation as Devin works. When it returns a fenced `CAD_PLAN_JSON`, click **Import latest CAD plan**.
5. Review/edit JSON in **Plan** and validate the schema.
6. In **Execute**, run **Live preflight**.
7. Check the explicit authorization box, then click **Execute in Creo**.
8. Inspect regeneration, geometry, drawing annotations, tolerances/GD&T, and manufacturing intent manually before release.

## Current capability boundary

Creopyson 0.7.8 exposes useful model/dimension and drawing operations, but this GUI intentionally does **not** attempt arbitrary new native feature creation. New sketches, protrusions/cuts, rounds, datum construction, assembly placement constraints, GD&T authoring, and complete drawing detailing should be implemented as a separate, tested Creo-side adapter using J-Link/Creo Toolkit (or a curated library of prepared parametric templates).

A safe future architecture is:

`Prompt -> Devin plan -> validated feature DSL -> allowlisted J-Link/Toolkit adapter -> Creo -> verification -> human approval`

The important point is that Devin should emit a constrained declarative plan, not arbitrary code that is automatically executed against a live CAD session.

## Devin API endpoints used

- `POST /v3/organizations/{org_id}/sessions`
- `POST /v3/organizations/{org_id}/sessions/{devin_id}/messages`
- `GET /v3/organizations/{org_id}/sessions/{devin_id}/messages`

## Security notes

- Never commit `.env` or API keys.
- Run against working copies, not released/master CAD files.
- CREOSON should stay on localhost or a trusted engineering network.
- Avoid sending confidential model metadata to Devin unless your organization authorizes it.
- The executor accepts only the defined JSON schema and only calls allowlisted Creopyson methods.
- This is engineering automation software; it does not replace design verification, checking, or release controls.
