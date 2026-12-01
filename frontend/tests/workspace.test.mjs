import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  meshSchema,
  readReplay,
  replaySchema,
  sameWorld,
} from "../features/viewer/data.ts";
import { decodeMeshes } from "../features/viewer/artifact-meshes.ts";

const replay = JSON.parse(
  readFileSync(new URL("../public/atlas/workspace.json", import.meta.url)),
);

test("bundled replay validates and resolves each finding to its version and evidence", () => {
  const data = replaySchema.parse(replay);
  const [original, revised] = data.worlds;
  assert.equal(original.analysis.impact.status, "FEASIBLE_IN_MODEL");
  assert.equal(revised.analysis.impact.status, "INFEASIBLE_IN_MODEL");
  assert(
    revised.analysis.finding_records.some((f) => f.category === "SPATIAL"),
  );
  for (const w of data.worlds) {
    for (const e of w.snapshot.evidence)
      assert(Object.hasOwn(data.source_text, e.artifact_id));
    assert(w.frames.every((f) => sameWorld(f.motion, w.snapshot)));
  }
  const changed = structuredClone(replay);
  changed.worlds[1].frames[0].motion.world_version = 0;
  assert.equal(replaySchema.safeParse(changed).success, false);
});
test("GLB reader rejects incorrect or truncated buffers", () => {
  assert.throws(() => decodeMeshes(new ArrayBuffer(20)));
  assert.throws(() => decodeMeshes(new ArrayBuffer(100)));
});

test("a local replay validates source bytes and rejects a changed source", async () => {
  await readReplay(replay);
  const changed = structuredClone(replay);
  changed.source_text[Object.keys(changed.source_text)[0]] += "changed";
  await assert.rejects(readReplay(changed), /checksum/);
});

test("shared triangle fixture agrees with the viewer on vertex indices", () => {
  const golden = JSON.parse(
    readFileSync(
      new URL(
        "../../backend/tests/fixtures/contracts-v1.json",
        import.meta.url,
      ),
    ),
  );
  assert(meshSchema.safeParse(golden.TriangleMesh).success);
  assert.equal(
    meshSchema.safeParse({
      ...golden.TriangleMesh,
      triangles: [[0, 1, golden.TriangleMesh.vertices_m.length]],
    }).success,
    false,
  );
});
