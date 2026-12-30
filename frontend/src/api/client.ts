export const API_BASE: string = import.meta.env.VITE_API_BASE ?? (import.meta.env.DEV ? "/api" : "https://commodity-forecaster-api.onrender.com");
export const REQUEST_TIMEOUT_MS = 90_000;   // the free hosting plan can take over a minute to wake up

/** A failed request, with a reason a visitor can read. */
export class ApiError extends Error {
  readonly status: number | null;
  constructor(message: string, status: number | null = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export const getJson = (path: string, signal?: AbortSignal) => request(path, signal);
export const postJson = (path: string, body: unknown, signal?: AbortSignal) =>
  request(path, signal, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });

async function request(path: string, signal?: AbortSignal, options: RequestInit = {}): Promise<unknown> {
  const timeout = AbortSignal.timeout(REQUEST_TIMEOUT_MS);
  try {
    const response = await fetch(API_BASE + path, { ...options, signal: signal ? AbortSignal.any([signal, timeout]) : timeout });
    if (!response.ok) throw new ApiError(`The API answered with error ${response.status}.`, response.status);
    return await response.json() as unknown;
  } catch (error) {
    if (error instanceof ApiError || signal?.aborted) throw error;
    if (timeout.aborted) throw new ApiError("The API took too long to answer.");
    if (error instanceof SyntaxError) throw new ApiError("The API sent an answer that could not be read.");
    // Browsers report an unreachable API and one that refuses web pages in the same way.
    throw new ApiError("The API could not be reached, or it does not allow requests from this page.");
  }
}

export const isObject = (value: unknown): value is Record<string, unknown> => typeof value === "object" && value !== null && !Array.isArray(value);
export const isPrice = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value) && value > 0;
