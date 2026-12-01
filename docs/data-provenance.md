# Data provenance

Project Atlas is an original, synthetic sample. The source records in `data/atlas/sources/` are team-authored fixtures. They contain fictional equipment, supplier and site information. The supplier uses reserved `.example` domains.

| Asset | Revision | Provenance and usage |
| --- | --- | --- |
| Planning notes | 1 | Authored fixture containing an example packaged equipment envelope, planned opening dimensions and schedule assumptions |
| Purchase order CSV | 1 | Authored fixture associating `PO-042-L3` with `ASSET-UPS-01` |
| Initial and revised ETA emails | 1 each | Authored RFC822 records representing two estimates. The revised record has an IST date without a precise time |
| `starter.json` | Schema 1.0 | Parsed source-linked inputs with deterministic UUIDs, original source bytes hashed, and incoming ETA recorded separately |
| Contract golden JSON | Schema 1.0 | Test-only examples for consumers, including incomplete outcomes and project metadata |
| Atlas IFC4 and binding map | 1 | Original synthetic fixture built by `data/atlas/ifc/author.py`. Geometry, explicit identity bindings, movement constraints and intervention windows are in `data/atlas/ifc/`. The fixture exporter computes SHA-256 for both original source files. |
| Calibration board and test captures | 1 | Team-defined 1:50 template using OpenCV dictionary 4x4/50. Tests generate known marker layouts in temporary files. Physical photos remain pending. |
| Atlas replay and analytic gate family | 1 | The exported web replay derives from the source fixture. Independent analytic reference formulas and developer-authored gate inputs live under `benchmarks/`. The challenge evaluation remains open. |

Record author or source URL, permissions or license, revision, changes, SHA-256 and appropriate locators when adding source assets. Preserve evidence revisions and original timestamps. The team will agree licensing and submission distribution before external use.
