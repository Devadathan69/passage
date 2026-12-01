import { z } from "zod";

const schemaVersion = z.literal("1.0");
const worldVersion = z.number().int().nonnegative();

export const healthSchema = z.object({
  schema_version: schemaVersion,
  status: z.enum(["ok", "ready"]),
});

export const projectSchema = z.object({
  schema_version: schemaVersion,
  project_id: z.uuid(),
  world_version: worldVersion,
  name: z.string().trim().min(1),
  timezone: z.string().min(1),
  model_unit: z.literal("m"),
  origin: z.tuple([z.number(), z.number(), z.number()]),
  synthetic: z.boolean(),
  created_at: z.iso.datetime({ offset: true }),
});

export const projectListSchema = z.object({
  schema_version: schemaVersion,
  projects: z.array(projectSchema),
  next_offset: z.number().int().nonnegative().nullable(),
});

export const errorSchema = z.object({
  schema_version: schemaVersion,
  status: z.literal("ERROR"),
  code: z.enum([
    "NOT_IMPLEMENTED", "NOT_FOUND", "VALIDATION_ERROR", "CONFLICT", "UNAUTHORIZED",
    "FORBIDDEN", "UNAVAILABLE", "INTERNAL_ERROR", "HTTP_ERROR",
  ]),
  message: z.string(),
  request_id: z.string().nullable().optional(),
  operation: z.string().nullable().optional(),
  project_id: z.uuid().nullable().optional(),
  world_version: worldVersion.nullable().optional(),
  details: z.array(z.object({
    path: z.array(z.union([z.string(), z.number().int()])),
    code: z.string(),
  })),
});
