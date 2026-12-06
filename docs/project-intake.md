# Onboard a project

Start the Compose stack and open **Project overview**. Create a project in its IANA timezone, such as `Asia/Kolkata`. For a demo, mark the project synthetic. Upload sources, assign the import role for each file, and queue the selected batch. The project jobs panel shows actual worker status and opens the saved world version and result when a job succeeds.

## Import a project dataset

Open **Datasets**, choose a project, and select **Import dataset**. Choose a folder to preserve its relative paths, or select individual files. The worker catalogs the sources and builds their model and dependency views. The **Sources**, **Digital twin**, and **Dependencies** tabs share the same selection and evidence links.

For a large folder, use the CLI with the API and worker running. The receipt lets you resume an interrupted transfer:

```bash
python scripts/import_dataset.py /path/to/project-folder \
  --name "S1 Project" --timezone Europe/Amsterdam --receipt var/s1-import.json
```

Use `--project PROJECT_UUID` for an existing project or `--api URL` to select a different authorized API. Uploads have no default per-file byte cap; set `PASSAGE_ARTIFACT_MAX_BYTES` to impose one. Unknown formats are preserved as original files. Available previews and geometry coverage depend on the source format. See `docs/data-provenance.md` for dataset formats and S1 provenance.

## Model and identity

PASSAGE inspects uncompressed IFC STEP files. Choose a storey, check the model candidates and read the limitations before import. PASSAGE uses exact, case-sensitive IFC GlobalIds within the project. A unique source tag or explicitly grounded alias can link a document to an active asset. Multiple matches or conflicting references wait for review. Asset names and model numbers alone cannot establish identity.

An IFC without verified collision coverage can still produce a 3D twin, semantic graph and evidence. Complete modeled planning coverage requires an operator declaration, recognized geometry roles, a supported floor and validated collision geometry. For automatic coverage the file must cover the selected single-storey collision domain. Previously curated projects can use their existing selected-floor bindings. The original IFC and derived GLB remain separate artifacts.

## Supported document sources

| Role | Format and required inputs |
| --- | --- |
| Schedule | CSV or XLSX. Require `activity_id,name,start`, plus `finish` or `duration_s`. Optional fields include `predecessors,asset_tag,ifc_global_id,fixed,milestone,lag_s,calendar,timezone`. Separate predecessors with semicolons. Only finish-to-start dependencies with nonnegative lag and the `CONTINUOUS_DAY` calendar are supported. Use ISO timestamps with offsets, or an unambiguous local ISO timestamp in the project timezone. |
| Purchase order | CSV or XLSX. Require `order_reference,line_reference,asset_tag,supplier,quantity`. Additional named columns include `ifc_global_id,model,part_number,expected_date,destination,package_length,package_width,package_height,package_unit,voltage,voltage_unit`. An expected date remains an estimate. |
| Equipment datasheet | UTF-8 text or PDF with selectable text and explicit labels. Use an exact `Asset tag:`, `IFC GlobalId:`, or unique `Purchase line:` and `Model:`. Supported labels include `Packaged dimensions (L x W x H): 2000 x 1200 x 2100 mm` and `Lateral clearance: 0.05 m`. A movement envelope needs stated clearance as well as packaged dimensions. A scanned PDF requires manual review. |
| Connectivity | CSV or XLSX with `source_tag,target_tag` and exact asset references. The direction follows the row. A connection alone does not establish a scheduling prerequisite. |
| Delivery update | RFC822 email, text, Markdown or selectable-text PDF with one explicit arrival estimate. The purchase line and referenced asset must agree. |
| Supporting evidence | Register an accepted file and attach its whole-artifact reference. |

Example schedule for a model with source tag `PUMP-07`.

```csv
activity_id,name,start,finish,predecessors,asset_tag,fixed
ACT-10,Receive pump,2026-12-12T08:00:00+05:30,2026-12-12T10:00:00+05:30,,PUMP-07,false
ACT-20,Move pump,2026-12-12T10:00:00+05:30,2026-12-12T12:00:00+05:30,ACT-10,PUMP-07,false
ACT-30,Install partition,2026-12-14T08:00:00+05:30,2026-12-14T12:00:00+05:30,,,true
```

Use the documented headers or export a table using those names. For XLSX, supply the worksheet name when the first worksheet is unsuitable. When a job waits for identity review, check the candidate IDs and download the original source. If the source is ambiguous, record the review reason, then upload a corrected source and queue the replacement from that job.

## Start reasoning

With a floor and schedule imported, open **Planning context**. Select the activity, equipment envelope and floor, enter start and target in model metres and radians, and attach the verified planning evidence. Planned change inputs specify an activity, affected modeled solid and effective timestamp. The worker commits confirmed planning inputs, advances the world version and recomputes analysis. Engineering actions require qualified approval.

**API.** Register the sources at `POST /api/v1/projects/{project_id}/artifacts` and preflight the IFC at `GET /api/v1/projects/{project_id}/artifacts/{artifact_id}/ifc-preflight`. Send selected artifact IDs, the expected world version, optional `options.storey_global_id`, and the `document_roles` map to `POST /api/v1/projects/{project_id}/imports`. The MCP `build_twin` tool accepts the same optional map. Find pending and completed jobs at `GET /api/v1/projects/{project_id}/jobs`.

## Compare committed versions

Open **Compare world versions** once the project has a saved world version. Changes link to evidence in the corresponding version. Candidate impacts follow only recorded, directed causal relationship types. Effects from geometry or observations without a typed link are absent from the path list. The worker still runs the full analysis on each new version.

## Repeat the browser check

In a disposable folder, download the pinned IFC and verify its SHA-256 as documented in [data provenance](data-provenance.md). Open the local stack in Chromium using Playwright CLI, then run the checked-in script from that disposable folder. It creates a synthetic project and writes an overview screenshot beside the IFC.

```bash
playwright-cli -s=passage-intake open http://127.0.0.1:3000
playwright-cli -s=passage-intake run-code --filename=/path/to/passage/scripts/browser_onboarding.js
playwright-cli -s=passage-intake close
```
