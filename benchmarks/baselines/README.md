# Baselines

The [gate benchmark](analytic-gates.json) compares point-only A* with the swept-envelope planner. The [schedule comparison](atlas-schedule.json) runs the same CPM engine twice with identical dates and activities. Its second run admits the geometry-derived precedence as a conditional constraint. Reproduction commands and limitations appear in [evaluation](../../docs/evaluation.md). The document-only LLM comparison awaits an authorized model run with recorded inputs, prompt, model, latency and cost.
