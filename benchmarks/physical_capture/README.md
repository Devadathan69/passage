# Tabletop capture measurements

Use the [Atlas calibration board](../../data/atlas/captures/README.md). Photograph the clear entrance and the same board after moving the tag into the entrance. Keep the original files. Record the frame width and height and measure each tag centre from the bottom-left corner of the printed frame, using a ruler and the axes printed on the board. Select the error tolerance before calibrating. Enter ruler uncertainty as a radial bound in millimetres. Two orthogonal offsets each bounded by 0.5 mm give a radial bound of about 0.71 mm. At 1:50, one millimetre on paper represents 0.05 model metres.

Copy this manifest into ignored local storage and replace the paths, timestamps and example measurements with observed values.

```json
{
  "printed_frame_mm": [200, 200],
  "ruler_uncertainty_mm": 0.5,
  "maximum_position_error_m": 0.15,
  "captures": [
    {
      "name": "baseline",
      "file": "clear.jpg",
      "observed_at": "2026-12-02T16:00:00+05:30",
      "measured_center_from_bottom_left_mm": [100, 140]
    },
    {
      "name": "changed",
      "file": "obstructed.jpg",
      "observed_at": "2026-12-02T16:05:00+05:30",
      "measured_center_from_bottom_left_mm": [150, 120]
    }
  ]
}
```

```bash
PYTHONPATH=backend python -m benchmarks.physical_capture.measure path/to/manifest.json \
  --output path/to/new-results.json
```

The report stores the photograph checksum and calibration proposal for each capture. Model-space position error measures distance from the ruler measurement. The proposal separately reports reprojection error in pixels. Invalid captures count against the overall result and are excluded from the position-error average. Add repeated captures of the same placement to measure repeatability. A field-accuracy or safety assessment needs its own validation.
