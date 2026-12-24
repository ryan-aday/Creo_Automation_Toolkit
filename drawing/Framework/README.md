# Creo Engineering Review Framework v0.2

Local, single-user proof of concept for an AI-assisted drawing review, chatbot, tolerance-chain analysis, and reduced-dimension drawing proposal system. It accepts one primary exported Creo drawing PDF (multi-sheet), indexed governing documentation, optional native PRT/ASM/DRW metadata, engineer-reviewed annotation associations, and user-defined tolerance chains.

**Not a release authority, not an ASME compliance certification, and not a live Creo drawing editor.** The synthetic demo contains no actual ASME text, proprietary CAD geometry, or API key. Offline extraction, policy checks, tolerance math and proposal review require no key. GPT calls require a valid API key, supported model, and explicit authorization each request.

## Start here — Windows PowerShell, Python 3.12+

Extract the ZIP and open PowerShell in its folder:

    py -3.12 -m venv .venv
    .\.venv\Scripts\Activate.ps1
    python -m pip install -r requirements.txt
    python -m unittest -v
    python make_demo.py demo_case
    python app.py demo_case/case.json

Open http://127.0.0.1:8765 in a browser. If activation is blocked, use .\.venv\Scripts\python.exe instead of python. On Linux/macOS use python3 -m venv .venv and source .venv/bin/activate. Use a new directory for each generated demo. The app binds to loopback only, without enterprise authentication or concurrency control. Restart the app after changing a case source, policy or mapping.

The demo includes one drawing PDF, one fictional guideline PDF, four synthetic native snapshot records, one tolerance chain, and three mapped annotations: one eligible reference-only proposal, one protected size dimension, and one reference annotation linked to a stack contributor. No actual native Creo files are included.

### Enable API access

Set the environment variable locally before launching the server. Do not send your key in chat, embed it in JSON or client-side code, or commit it to source control.

    $secure = Read-Host "OpenAI API key" -AsSecureString
    $env:OPENAI_API_KEY = [System.Net.NetworkCredential]::new("", $secure).Password
    Remove-Variable secure
    $env:OPENAI_MODEL = "gpt-6.2-sol"
    python app.py demo_case/case.json

Use an API-project-accessible model supporting visual inputs and strict structured outputs. GPT-6.2 Sol is the configurable default example. API billing is separate from ChatGPT subscription. The HTTPS client accesses the fixed official Responses endpoint with a Pydantic JSON schema. It checks completion/refusal and validates the existence of returned evidence IDs. The key remains server-side. No API call occurs on launch or during deterministic review.

The client sets store:false, which is not a guarantee of zero retention. See https://developers.openai.com/api/docs/guides/your-data. Obtain authorization for processing of drawings, CAD metadata, tolerance requirements and standards excerpts. Keep the local index and output files protected. Do not use this prototype for confidential/export-controlled or otherwise restricted data without organizational approval. Recent chat history stays in the browser session, and the user can explicitly download review JSON. No public hosting.

## Application interface

- Drawing evidence: sheet preview, associated CAD models, governing source fingerprints and extraction warnings.
- Analysis & chat: local metadata observations, API review modes, selected pages (one to four per request), optional visual data, explicit consent. Findings are recommendations, not independently verified violations.
- Tolerance stacks: nominal, asymmetric worst-case limits, optional directional RSS screening, requirement comparison and contributor table.
- Reduced drawing: eligible and blocked candidates with reasons; choose eligible mapped annotations, enter reviewer, export marked PDF, native action manifest and optional isolated-text-only draft preview.
- Review JSON download: local findings and latest API review.

## Make a real case

Copy the five JSON templates into a new directory, e.g. my_case/. Copy your exported drawing PDF there as drawing.pdf. All paths in case.json must be relative and contained in the case directory. Optionally remove cad_metadata, annotation_mapping or stackups keys if the inputs are unavailable. The default templates disable reduction and assume drawing-only authority. One primary multi-sheet PDF per case, multiple associated native model records; review other associated PDFs in separate cases.

### 1. Index governing documents

Use only licensed documents you are authorized to extract, index and process. Confirm the license before sharing excerpts with an AI service. ASME official publication: https://www.asme.org/codes-standards/find-codes-standards/y14-5-dimensioning-tolerancing.

    python standards_index.py --db my_case/standards.sqlite index "my_case/ASME_Y14.5-2018.pdf" --title "ASME Y14.5" --edition "2018" --source-id y145-2018
    python standards_index.py --db my_case/standards.sqlite index "my_case/company_reduced_dimension_guideline.pdf" --title "Company reduced-dimension guideline" --edition "APPROVED REVISION" --source-id company-rdd
    python standards_index.py --db my_case/standards.sqlite list
    python standards_index.py --db my_case/standards.sqlite search "reference dimension reduced drawing" --source-id company-rdd

Use the actual filename and edition. The existing index uses SQLite FTS5 keyword retrieval, 220-word page-local chunks, 35-word overlap. OCR requires installed Tesseract language data, use --ocr auto or always; case.json also sets drawing OCR. Native text is preferable for small annotations and GD&T custom fonts. Verify figures, tables, exceptions, printed page numbers and clause boundaries in the source. Retrieval is not fully semantic RAG and does not retrieve figure images from standards. No absence of hits establishes compliance.

Populate policy.json sources with exact source IDs and SHA-256 values from list. For example, the following is a JSON fragment; replace placeholders with actual values:

    "sources": [
      {"source_id":"y145-2018","sha256":"COPY_REAL_SHA256","authority_type":"external_standard","scope":"GD&T"},
      {"source_id":"company-rdd","sha256":"COPY_REAL_SHA256","authority_type":"internal_guideline","scope":"Reduced-dimension practices"}
    ]

The code rejects missing or changed pinned sources. Source labels are user-supplied and do not independently establish precedence. Escalate conflicts instead of assuming a company guideline overrides mandatory requirements. Citation chunks (e.g. company-rdd:p5:c2) identify text segments and PDF file pages, not verified clause numbers.

### 2. Capture associated Creo models

Install the optional native connector:

    python -m pip install -r requirements-creo.txt

Start your normal CREOSON + Creo Parametric setup. Retrieve the exact drawing and all associated parts/assemblies at their intended revisions. On the same machine:

    python capture_creo.py --models TOP.DRW TOP.ASM HOUSING.PRT INSERT.PRT --files "C:\work\HOUSING.PRT.4" "C:\work\INSERT.PRT.8" "C:\work\TOP.ASM.2" "C:\work\TOP.DRW.5" --out my_case/cad.json

Paths are illustrative. The read-only adapter calls dimension_list, parameter_list, and feature_list for explicitly named loaded PRT/ASM models; it records capture errors. It also requests dimension and parameter lists on loaded DRW. No model opening, regeneration, modifications or save. The supplied disk file hashes do NOT prove that the native session contains the same revision. Confirm revision alignment and model associations independently, including Windchill/workspace state. Capture associated parts explicitly. Creo/CREOSON capabilities vary by version. Native extraction of PMI, drawing annotation IDs, attachment geometry and automatic PDF-to-CAD mapping requires extension through J-Link/TOOLKIT; the reviewed manual mapping below is a conservative bridge.

### 3. Review annotation associations

Inspect review_output/digest_<hash>/page_001.json after launching the case or running:

    python cli.py my_case/case.json

Populate mapping.json with actual native identifiers and reviewed evidence. The generated demo mapping.json is a full example.

| Field | Meaning |
|---|---|
| drawing_sha256 / reviewed_by | Drawing fingerprint and actual reviewer |
| span_id / native_id / feature_id | PDF span, actual Creo annotation ID and associated feature |
| model / model_sha256 | Session model name, verified file fingerprint |
| role / rule_id | Reviewer-classified role and specific governing rule |
| association_verified, model_coverage_verified, revision_verified | Explicit engineer/native adapter verification |
| associative, regenerates | Verified native drawing conditions |
| critical, inspection_required, functional_requirement, stackup_contributor, overridden | True or unknown blocks eligibility |

The five TRUE_FIELDS must be true; all five FALSE_FIELDS must be false. The engine checks for duplicate mappings, native IDs, model errors, mismatched fingerprints, protected roles, governing policy and inclusion in a tolerance chain. Native association and coverage are user attestations here, not independently verified PMI. Supported candidate roles: reference, duplicate_information, model_defined_noncritical. Feature sizes, basic dimensions, GD&T, datums, critical/inspection/notes/unknown are protected. Default reduction is disabled.

### 4. Configure reduced-dimension drawing rules

Only after the relevant guideline and transfer of manufacturing/inspection authority to the reviewed model have been approved should eligible roles be enabled. Set authority to model_authoritative, reduction_enabled to true, and add an approved role-specific rule to reduction_rules, e.g.:

    {"id":"COMPANY-RULE-EXAMPLE","approved_by":"Actual reviewer","citation_id":"company-rdd:p5:c2","clause":"Verified clause","allow_roles":["reference"]}

This is a placeholder, not an ASME prescription. A reduced dimension drawing does not automatically mean the model is authoritative. In drawing-only cases omissions remain blocked.

Select eligible candidates, enter the reviewer, and export a **review markup PDF** plus a **native action manifest**. The manifest contains PROPOSE_ERASE_DISPLAY_ONLY proposals, not executable CAD mutations. It never deletes model geometry, dimensions or PMI. Optional visual draft preview suppresses isolated native text only, retains leader/dimension graphics and is marked NOT FOR MANUFACTURE. OCR-derived and overlapping spans are blocked from draft suppression. Even a text-only preview must be compared with the original. Real clean DRW generation requires installed native drawing annotation API integration, regeneration, ModelCHECK, inspection validation and an authorized release workflow. This prototype deliberately does not alter Creo files.

### 5. Include tolerance chains and associated parts

The generated demo stackups.json is a complete schema example. A chain is a user-defined scalar response (e.g. clearance), with a unique ID per contributor, optional part and feature references, nominal value, signed lower/upper deviations, coefficient, common units, optional critical status, optional requirement interval, and explicit independence/equal-coverage assumption.

Nominal:

    Y_nom = offset + sum(c_i * x_i)

Each term's adverse lower and upper deviations are min(c_i * lower_dev, c_i * upper_dev) and max(c_i * lower_dev, c_i * upper_dev), respectively. Worst-case bounds are the signed sums added to the nominal.

When assume_independent_equal_coverage is explicitly true, directional RSS screening uses sqrt(sum(signed_lower_dev_i^2)) and sqrt(sum(signed_upper_dev_i^2)) separately. This is a tolerance-width screening estimate, not a confidence interval, guaranteed bound or production yield. Otherwise RSS is withheld. Repeat/dependent contributors must be modeled explicitly, not counted as independent. Mixed units are rejected. Angular/nonlinear interface effects, correlations, true 3D GD&T zone feasibility, datum mobility and MMC/LMC are not solved.

Demo: housing width 4.000 +/- .010 in minus insert width 2.500 +/- .005 in. Nominal clearance 1.500 in; worst case [1.485, 1.515] in; RSS screening [1.48881966, 1.51118034] in. The example required interval [1.480,1.520] is met in this scalar model only.

Matching associated part/feature IDs in included chains block mapped dimensions from reduction eligibility even when the stackup_contributor flag is wrongly set false. Consistent feature identities matter. This version does not automatically discover tolerance chains or trace unmodeled feature dependencies. Verify all chains and requirements.

### 6. CLI mode

    python cli.py my_case/case.json
    python cli.py my_case/case.json --ask "Identify possible tolerancing concerns" --pages 1 --authorize-api --images

Without --ask, no API is called. Only use explicit authorization when permitted. CLI JSON may be redirected to a report. Restart UI after input changes.

## File map and verification

- pdf_common.py, drawing_digest.py, standards_index.py: original PDF extraction and keyword index.
- capture_creo.py: optional read-only native model capture.
- stackups.py: signed linear worst-case/RSS calculations.
- governance.py: pinned sources, local metadata observations, conservative reduction gate.
- review_case.py: case inputs, retrieval, report and review PDF/manifest export.
- gpt_review.py: Responses endpoint, structured output, evidence ID existence checks. At most four selected pages, 18 source excerpts, 700 span records and bounded CAD/tolerance excerpts per API call. This is partial coverage; citations are not proof of semantic correctness.
- app.py and ui.html: local FastAPI interface; cli.py: command line.
- templates/: default disabled templates. make_demo.py: synthetic case.
- test_starter.py, test_framework.py: repeatable tests.

Tested with Python 3.12.16, PyMuPDF 1.26.6, FastAPI 0.141.1, httpx 0.28.1, Pydantic 2.13.4. Ten automated tests passed using synthetic content, mocked GPT transport and fake Creo client. No live paid GPT API call or actual Creo session was tested. This is not production qualification.

Next: test on actual authorized drawings and native Creo version; implement stable native annotation IDs and PMI extraction; add clause/figure retrieval, embeddings, verified deterministic GD&T checks; nonlinear/3D tolerance and covariance modeling; native erase-display-only operations with regeneration/release validation; access controls and immutable review audit logging.

References:
- https://developers.openai.com/api/docs/quickstart
- https://developers.openai.com/api/docs/guides/structured-outputs
- https://developers.openai.com/api/docs/guides/images-vision
- https://developers.openai.com/api/docs/guides/your-data
- https://creopyson.readthedocs.io/en/latest/creopyson.html
- https://pymupdf.readthedocs.io/en/latest/classes/page/index.html
- https://sqlite.org/fts5.html
