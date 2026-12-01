import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { errorSchema, healthSchema, projectListSchema, projectSchema } from "../lib/api/schemas.ts";

const golden = JSON.parse(readFileSync(
  new URL("../../backend/tests/fixtures/contracts-v1.json", import.meta.url),
  "utf8",
));
const schemas = {
  ErrorResponse: errorSchema,
  HealthResponse: healthSchema,
  Project: projectSchema,
  ProjectList: projectListSchema,
};

for (const [name, schema] of Object.entries(schemas)) {
  test(`frontend validates the shared ${name} fixture`, () => {
    assert.equal(schema.safeParse(golden[name]).success, true);
    assert.equal(schema.safeParse({ ...golden[name], schema_version: "2.0" }).success, false);
  });
}
