# PASSAGE

PASSAGE helps a construction planner answer a practical question: **if a delivery or a task slips, what can no longer happen as planned?** It reads the building model, schedule and supplier records together. A planner can see the affected work, open the source behind a finding and compare changes before deciding what to do.

Live site: https://passage.mathewjoseph.xyz/

Demo film (4 min 40 s, English captions): https://github.com/Devadathan69/passage/blob/ea0bd69/demo/passage-demo.mp4

## Project Atlas: will the cabinet still fit?

In this synthetic project, a supplier moves the expected delivery of a UPS cabinet from 12 to 19 December. A partition is scheduled to close on 14 December. It narrows the opening from 1.6 m to 0.9 m; the cabinet needs 1.4 m, including clearance.

![Atlas floor plan after the partition closes. The cabinet is on the near side and the site state reads “blocked in model.”](screenshots/atlas/04-route-blocked.png)

The planner can compare bringing the delivery forward with postponing the partition. The first option projects a finish on 18 December; the second, on 24 December. Neither changes the project schedule automatically.

## S1 Eindhoven: what follows the slab work?

This example uses the structural model and schedule from Sixty5 in Eindhoven. Select a third-floor slab to see which storey contains it and where the openings came from in the original IFC file.

![S1 third-floor slab highlighted in the 3D model. The inspector identifies IFC element 22174, its storey and its openings.](screenshots/s1/04-slab-and-openings.png)

In the original schedule, façade setting-out starts 16 hours after the slab work finishes. In a **simulated 64-hour delay**, that gap is used up and setting-out shifts by 48 hours. The delay is an experiment, not a record of what happened on site.

![S1 temporal finding showing the recorded start, the later start allowed by the prerequisite and links to the supporting records.](screenshots/s1/07-delay-finding.png)

Full gallery, printable walkthrough and source credits: https://github.com/Devadathan69/passage/tree/b00fe6a/screenshots

## Run locally

From the repository root, with Docker Compose v2 installed:

```bash
cp .env.example .env
docker compose up --build -d --wait
```

On PowerShell, use `Copy-Item .env.example .env` for the first line. Open http://localhost:3000 and choose **Open Atlas twin** to explore the example. No model API key is needed.

To import a project, submit the Atlas email or run the API, worker and MCP client separately, see `docs/local-development.md`.

## Contributors

- **Mathew Joseph** built the data ingestion and storage services, API and MCP integrations, background jobs and deployment. He also implemented the Lean checks for saved analysis and recovery results.
- **Devadathan M R** built the 3D planning workspace, IFC model integration and Atlas example, including the checks for equipment access, task dependencies, schedule impact and recovery options.
