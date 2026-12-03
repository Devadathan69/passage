# PASSAGE certificate verifier

With the pinned Lean 4.19.0 toolchain, run the following commands from this directory.

```bash
lake build
lake env lean Tests/Soundness.lean
.lake/build/bin/passage_verify < request.json
```

The executable consumes one UTF-8 JSON document on stdin and returns one JSON object. The wire request contains `kind`, `instance`, and `certificate`. The Python adapter validates the containing project-scoped envelope, evidence and digests before extracting these three fields. Standalone execution establishes a theorem about the supplied mathematical instance.

| Kind | Witness | Acceptance establishes |
| --- | --- | --- |
| schedule, recovery | One start and finish per activity ID | Feasibility of the assignment, including any encoded intervention points |
| infeasibility | Ordered list of activity IDs | No assignment satisfies the instance. A single ID suffices for contradictory bounds. A chain can propagate a lower bound past an upper bound. A closed path with positive total weight is contradictory. |
| dependency | At least two IDs in traversal order | Every hop exists in the normalized directed graph and imposes its finish-to-start bound |
| reachable | Origin and one path per reachable endpoint, including the origin | The reported endpoints are exactly the reflexive transitive closure of that origin |
| access | Movement ID and closure activity ID | Every modeled movement window closes by the modeled activity start, so every feasible schedule respects their order |

Times and durations use integral microseconds. Starts may precede the Unix epoch. Durations and lags are nonnegative. An activity finish equals its start plus duration. Access windows accept equality at either endpoint, including zero-duration point interventions. A null window list leaves access unrestricted. An empty list of windows admits no start. Fixed starts and finishes constrain both sides of the corresponding interval. PRECEDES edges point forward. REQUIRES edges point from dependent to prerequisite and are traversed in reverse. Other edge types cause rejection.

The checker may reject true claims when a supplied witness is insufficient. For parallel edges a path uses the strongest applicable lag when deriving its numerical bound. Bounds are sufficient to prove infeasibility in several common cases and need not discover every inconsistency. A finite set of supplied geometry windows is an input assumption. A verified hypothetical schedule still requires engineering review.

The soundness theorems check concrete schedules against a model indexed by activity ID, derive inequalities along certified paths by induction and exclude hypothetical satisfying assignments for accepted contradiction certificates. Reachability completeness uses induction over arbitrary reachable vertices and a checked closure condition. The parser, JSON-to-structure deserialization, source normalization, executable/compiler and runtime belong to the trusted computing base. The audit in `Tests/Soundness.lean` reports each theorem's kernel dependencies.

See [the project verification guide](../docs/formal-verification.md) for integration and reproduction.

The standalone Lean library also includes `clearanceChecker_sound`, a conservative static separation predicate for two closed axis-aligned integer rectangles. A strictly separating coordinate proves that every pair of points has a coordinate gap greater than the requested clearance. This research example is independent of the live route planner.
