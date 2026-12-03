import type { ZodType } from "zod";
import type {
  ErrorResponse,
  HealthResponse,
  Project,
  ProjectList,
} from "./generated";
import {
  errorSchema,
  healthSchema,
  projectListSchema,
  projectSchema,
} from "./schemas";

const baseUrl = (
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000"
).replace(/\/+$/, "");

export function apiUrl(path: string) {
  return `${baseUrl}${path}`;
}

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly body?: ErrorResponse,
  ) {
    super(body?.message ?? `The API returned HTTP ${status}.`);
    this.name = "ApiError";
  }
}

export async function request<T>(
  path: string,
  schema: ZodType<T>,
  signal?: AbortSignal,
  init: RequestInit = {},
  timeoutMs: number | null = 8_000,
): Promise<T> {
  const timeout = timeoutMs === null ? undefined : AbortSignal.timeout(timeoutMs);
  const response = await fetch(apiUrl(path), {
    ...init,
    signal: signal && timeout ? AbortSignal.any([signal, timeout]) : signal ?? timeout,
    headers: { Accept: "application/json", ...init.headers },
    cache: "no-store",
  });
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const parsed = errorSchema.safeParse(body);
    throw new ApiError(
      response.status,
      parsed.success ? parsed.data : undefined,
    );
  }
  return schema.parse(body);
}

const get = request;

export async function artifactBytes(
  project: string,
  id: string,
  signal?: AbortSignal,
) {
  const timeout = AbortSignal.timeout(20000);
  const response = await fetch(
    baseUrl +
      "/api/v1/projects/" +
      encodeURIComponent(project) +
      "/artifacts/" +
      encodeURIComponent(id),
    {
      cache: "no-store",
      signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
    },
  );
  if (!response.ok) throw new ApiError(response.status);
  const reader = response.body?.getReader();
  if (!reader) throw new Error("The artifact has no readable body.");
  const chunks: Uint8Array<ArrayBuffer>[] = [];
  let length = 0;
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      length += value.byteLength;
      if (length > 32 * 1024 * 1024) {
        await reader.cancel();
        throw new Error("Artifact exceeds the viewer limit.");
      }
      chunks.push(new Uint8Array(value));
    }
  } finally {
    reader.releaseLock();
  }
  return new Blob(chunks).arrayBuffer();
}

export const api = {
  health: (signal?: AbortSignal): Promise<HealthResponse> =>
    get("/healthz", healthSchema, signal),
  readiness: (signal?: AbortSignal): Promise<HealthResponse> =>
    get("/readyz", healthSchema, signal),
  projects: (offset: number, signal?: AbortSignal): Promise<ProjectList> =>
    get(`/api/v1/projects?offset=${offset}`, projectListSchema, signal),
  project: (id: string, signal?: AbortSignal): Promise<Project> =>
    get(`/api/v1/projects/${encodeURIComponent(id)}`, projectSchema, signal),
};
