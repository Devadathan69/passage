# Project Atlas starter inputs

All records describe a fictional data-center project. `starter.json` is a version 1.0 `AtlasFixture`. Its version 0 snapshot contains source-linked project metadata, canonical IDs, the packaged UPS, purchase order, initial arrival estimate, activity schedule and planned partition installation. The revised arrival estimate is an incoming record for a later ingestion event. Neither estimate establishes physical delivery.

| Source | Purpose |
| --- | --- |
| `sources/planning-notes.md` | Equipment envelope, placement context, planned opening change and schedule relationships |
| `sources/purchase-order.csv` | Fictional purchase line `PO-042-L3` linked to `ASSET-UPS-01` |
| `sources/supplier-eta-original.eml` | Arrival estimate of 12 December 2026 at 08:00 IST |
| `sources/supplier-eta-revised.eml` | Revised estimate for 19 December 2026 local time |

UUIDs in the fixture are deterministic. Use canonical tags and aliases to link human-readable references to them. The geometry model is a future asset in [ifc](ifc/README.md), and object-only observations will go in [captures](captures/README.md). Start the application with an empty database and create metadata via the API. Atlas import and durable world-event ingestion belong to M4–M6.
