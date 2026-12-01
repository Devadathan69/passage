import type { ZodType } from "zod";
import type { ErrorResponse, HealthResponse, Project, ProjectList } from "./generated";
import { errorSchema, healthSchema, projectListSchema, projectSchema } from "./schemas";

const baseUrl = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000").replace(/\/+$/, "");

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly body?: ErrorResponse,
  ) {
    super(body?.message ?? `The API returned HTTP ${status}.`);
    this.name = "ApiError";
  }
}

async function get<T>(path: string, schema: ZodType<T>, signal?: AbortSignal): Promise<T> {
  const timeout = AbortSignal.timeout(8_000);
  const response = await fetch(`${baseUrl}${path}`, {
    signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
    headers: { Accept: "application/json" },
    cache: "no-store",
  });
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const parsed = errorSchema.safeParse(body);
    throw new ApiError(response.status, parsed.success ? parsed.data : undefined);
  }
  return schema.parse(body);
}

export const api = {
  health: (signal?: AbortSignal): Promise<HealthResponse> => get("/healthz", healthSchema, signal),
  readiness: (signal?: AbortSignal): Promise<HealthResponse> => get("/readyz", healthSchema, signal),
  projects: (offset: number, signal?: AbortSignal): Promise<ProjectList> =>
    get(`/api/v1/projects?offset=${offset}`, projectListSchema, signal),
  project: (id: string, signal?: AbortSignal): Promise<Project> =>
    get(`/api/v1/projects/${encodeURIComponent(id)}`, projectSchema, signal),
};
