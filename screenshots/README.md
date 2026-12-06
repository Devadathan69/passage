# PASSAGE in use

These screenshots follow two investigations in the running application. The Atlas case starts with a supplier email; the S1 case starts with a structural model and a programme. Open an image to read the original screen at full size. `passage-walkthrough.pdf` contains the same views with captions.

## Atlas · Equipment access

Atlas is a synthetic construction project. The purchase order and supplier email refer to the same UPS cabinet. The question is whether it can still reach the plant room on the revised delivery date.

| | |
| --- | --- |
| ![The purchase order row](atlas/01-purchase-order.png) **1. Purchase order.** Line `PO-042-L3` identifies the cabinet as `ASSET-UPS-01`. | ![Original and revised delivery estimates](atlas/02-revised-delivery.png) **2. Revised delivery.** The supplier moves the estimate from 12 to 19 December, without giving an arrival time. |
| ![The checked route through the open partition](atlas/03-route-open.png) **3. Before closure.** The cabinet and its clearance fit through the 1.6 m opening. The dashed line shows the checked route. | ![The blocked route after the partition closes](atlas/04-route-blocked.png) **4. After closure.** On 14 December the partition leaves just 0.9 m. The cabinet can no longer pass. |
| ![IFC wall, opening and storey relationships](atlas/05-wall-and-opening.png) **5. Source geometry.** Select the wall to find its opening and storey in the IFC. | ![The access check and its sources](atlas/06-access-check.png) **6. Access check.** The widest remaining gap is 0.5 m short of the 1.4 m the cabinet needs. |
| ![The two ranked recovery options](atlas/07-recovery-options.png) **7. Recovery options.** Bringing delivery forward projects an 18 December finish; moving the partition work projects 24 December. | ![The certificate and its assumptions](atlas/08-recovery-certificate.png) **8. Verification.** The certificate records what the checker established for the proposed recovery and which assumptions it used. Neither option has been approved. |

## S1 · Third-floor slab and schedule

The IFC, schedule, drawings and photographs are excerpts from Sixty5 in Eindhoven. The schedule records a dependency between two activities; it does not assign the selected IFC slab to an activity. The delay and checkpoint below were added to test the schedule.

| | |
| --- | --- |
| ![Imported S1 site photograph and source list](s1/01-site-photo.png) **1. Site record.** The sources include a photograph from 3 June 2019 alongside the model, drawings and programme. | ![S1 structural IFC import and storey selection](s1/02-ifc-intake.png) **2. IFC intake.** The selected storey has 182 semantic entities, 181 relationships and 752 properties. |
| ![Third-floor structural model with the slab selected](s1/03-third-floor-model.png) **3. Structural model.** The slab keeps its original IFC identifier in the 3D view. | ![Selected slab, storey and openings in the model inspector](s1/04-slab-and-openings.png) **4. Slab details.** IFC element `#22174` links to the third storey and its modeled openings. |
| ![Schedule graph from slabs to setting-out](s1/05-schedule-dependency.png) **5. Source dependency.** Slab work (`12292`) precedes façade setting-out (`12322`) in the original programme. | ![Planned and projected activity dates](s1/06-projected-timeline.png) **6. Simulated delay.** A 64-hour shift uses up the 16-hour gap. The successor and test checkpoint move 48 hours. |
| ![Finding with the two start dates and their evidence](s1/07-delay-finding.png) **7. Finding.** The recorded setting-out start is 4 June; the shifted prerequisite allows a 6 June start. | ![Row seven of the normalized programme](s1/08-schedule-source.png) **8. Source row.** Open the finding’s evidence to read the original dependency in row 7 of the normalized programme. |

### Source credit

S1 / Sixty5, Strijp-S, Eindhoven: Stam en de Koning and the original project authors, via buildingSMART Community. Structural model and drawing: Adviesbureau Tielemans bv. Architectural drawing: bureauEAU. PASSAGE extracted a structural storey, normalized six programme activities and cropped drawings and site photographs. S1 material is used under CC BY 4.0.

Source: https://github.com/buildingsmart-community/Community-Sample-Test-Files/blob/main/IFC%202.3.0.1%20(IFC%202x3)/SDK%20-%20S1/README.md

License: https://creativecommons.org/licenses/by/4.0/
