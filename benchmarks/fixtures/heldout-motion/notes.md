# Separately authored synthetic motion cases

A separate Codex test-engineer agent constructed these inputs from the public motion contract and the modeled outcome definitions in `idea.md`. The case author did not inspect the motion implementation, run the predictor, or tune inputs against outputs. No real site, device, or industry expert supplied these cases.

The unit is the metre. Fixtures represent rigid loads on one level with known footprints, stable source evidence references and the stated coverage. References locate records in the case input file. Each scored claim is the modeled outcome category. Sampling parameters are 0.25 m and 15 degrees. For the independent planar calculations, conservatively inflate the equipment by 0.10 m on each side for stated clearance and uncertainty. That bounds the full rectangle by 1.40 m × 0.90 m with a rotation radius under 0.84 m. For a blocked case, the fixed destination centre lies inside a floor-to-1.6-m solid, or there is an explicit whole-domain height constraint with a 0.35-m violation. No finite grid tolerance can make either fixed constraint pass.

## Answer rationale

Keep this section and the answer key separate from the predictor until predictions are written.

| Case | Independent basis |
| --- | --- |
| M01 | A straight segment would fit the given polygons, but the manifest explicitly lacks complete collision coverage. The outcome remains inconclusive. |
| M02 | The floor is a 9 m × 4 m rectangle under an isometry with basis vectors (0.6, 0.8) and (−0.8, 0.6). Translate at constant heading along the local line y = 2 from x = 2 to x = 7. The inflated envelope stays within y = 1.55–2.45 and x = 1.30–7.70. The side island starts at y = 3.3. |
| M03 | The fixed target centre (6.5, 2.5) is strictly inside the occupied rectangle [6.1, 7.1] × [1.7, 3.4]. The solid occupies the load's height range, so every trajectory ending at this pose violates collision clearance. |
| M04 | In the L-shaped hall, translate east from (1.5, 1.5) to (5.5, 1.5), rotate there through 90 degrees, then translate north to (5.5, 5.5). Every point of this centreline has at least 1.5 m of wall clearance, exceeding the radius bound. The straight start-to-target segment leaves the traversable floor at the inside bend. |
| M05 | The 2.4 m equipment height exceeds the independently specified 2.05 m limit throughout the domain. |

This suite measures five synthetic geometric decisions at stated poses. It does not measure trajectory quality, runtime, chart accuracy, capture accuracy, model-only performance or general industrial safety.
