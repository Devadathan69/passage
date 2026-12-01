# Atlas field capture

Open [the printable board](print-board.html) and print both pages on A4 at 100%. Measure the frame at 200 × 200 mm. The synthetic model scale is 1:50. Cut out the 24 × 16 mm obstacle tag on page two. Keep the printed references and tagged obstacle flat and photograph them from above. Capture one original photo with the obstacle clear of the entrance and another with it crossing the entrance. Keep images and proposals in ignored local storage.

The dictionary is OpenCV `DICT_4X4_50`. Reference markers 0–3 each occupy 0.70 model metres. Marker 10 identifies the centre and horizontal orientation of the 1.2 × 0.8 m crate. Calibration uses all four corners of every reference marker and rejects excessive maximum pixel error when holding out each entire marker in turn. The default threshold is 2 px. The object must lie within the calibrated region. An undecodable, mismatched, oblique or incomplete capture can require recapture. Physical dimensions and residuals have only been tested on generated images so far.

With the intelligence environment active and `PYTHONPATH=backend`, run the following from the repository root. Supply the actual capture time with its offset.

```text
python -m benchmarks.capture --image var/clear.jpg --observed-at 2026-12-01T18:00:00+05:30 --output var/clear-proposal.json
```

Open **Site observations**, select the original photo, then choose its local proposal JSON to inspect the image overlay. The page verifies the original photo digest. A proposal remains in review until the platform records an explicit decision. The browser can also submit a selected photo to a live project when Mathew's artifact and observation services are connected.
