// Typed fetch wrapper for the Core API (ADR-020): problem details, one silent refresh on 401,
// Idempotency-Key on the endpoints that require it.

export type Problem = {
  type?: string;
  title: string;
  status: number;
  code: string;
  detail?: string;
  errors?: { field: string; code: string; message: string }[];
};

export class ApiError extends Error {
  readonly problem: Problem;
  constructor(problem: Problem) {
    super(problem.detail || problem.title);
    this.problem = problem;
  }
  get status() {
    return this.problem.status;
  }
  get code() {
    return this.problem.code;
  }
}

let currentLocale = "en";
export function setApiLocale(locale: string) {
  currentLocale = locale;
}

let refreshing: Promise<boolean> | null = null;
async function refreshSession(): Promise<boolean> {
  refreshing ??= fetch("/api/v1/auth/refresh", { method: "POST", credentials: "include" })
    .then((r) => r.ok)
    .catch(() => false)
    .finally(() => setTimeout(() => (refreshing = null), 0));
  return refreshing;
}

type Options = {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  query?: Record<string, string | number | boolean | undefined | null>;
  idempotent?: boolean;
};

export function newIdempotencyKey(): string {
  return crypto.randomUUID();
}

export async function api<T = unknown>(path: string, options: Options = {}, retried = false): Promise<T> {
  const url = new URL(`/api/v1${path}`, window.location.origin);
  for (const [key, value] of Object.entries(options.query ?? {})) {
    if (value !== undefined && value !== null && value !== "") url.searchParams.set(key, String(value));
  }
  const headers: Record<string, string> = { "Accept-Language": currentLocale, Accept: "application/json" };
  const form = typeof FormData !== "undefined" && options.body instanceof FormData;
  if (options.body !== undefined && !form) headers["Content-Type"] = "application/json";
  if (options.idempotent) headers["Idempotency-Key"] = idempotencyKeyFor(path, options.body);
  const response = await fetch(url, {
    method: options.method ?? "GET",
    credentials: "include",
    headers,
    body: options.body === undefined ? undefined : form ? (options.body as FormData) : JSON.stringify(options.body),
  });
  if (response.status === 401 && !retried && !path.startsWith("/auth/")) {
    if (await refreshSession()) return api<T>(path, options, true);
  }
  if (response.status === 204) return undefined as T;
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    if (options.idempotent) pendingKeys.delete(keyId(path, options.body));
    throw new ApiError(
      data && typeof data === "object" && "code" in data
        ? (data as Problem)
        : { title: response.statusText, status: response.status, code: "internal_error" },
    );
  }
  if (options.idempotent) pendingKeys.delete(keyId(path, options.body));
  return data as T;
}

// A retried click of the same action reuses its key until the server answers, so a double
// submission never creates two enrollments, quiz attempts or requests.
const pendingKeys = new Map<string, string>();
const keyId = (path: string, body: unknown) => `${path}|${JSON.stringify(body ?? null)}`;
function idempotencyKeyFor(path: string, body: unknown): string {
  const id = keyId(path, body);
  if (!pendingKeys.has(id)) pendingKeys.set(id, newIdempotencyKey());
  return pendingKeys.get(id)!;
}
