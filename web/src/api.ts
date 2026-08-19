import type {
  ApiErrorPayload,
  HealthResult,
  Language,
  RuntimeActivity,
  Suggestion,
  TranslateRequest,
  TranslateResult,
  WordDetail,
} from "./types";

export class ApiError extends Error {
  code: string;
  status: number;

  constructor(message: string, code = "request_failed", status = 0) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.status = status;
  }
}

const DEFAULT_REQUEST_TIMEOUT_MS = 15_000;
const TRANSLATION_REQUEST_TIMEOUT_MS = 65_000;
const HEALTH_REQUEST_TIMEOUT_MS = 5_000;

async function request<T>(
  url: string,
  init?: RequestInit,
  timeoutMs = DEFAULT_REQUEST_TIMEOUT_MS,
): Promise<T> {
  const controller = new AbortController();
  const timeoutId = globalThis.setTimeout(() => controller.abort(), timeoutMs);
  let response: Response;
  try {
    response = await fetch(url, { ...init, signal: controller.signal });
  } catch {
    if (controller.signal.aborted) {
      throw new ApiError("服务连接超时，请确认后端已经启动。", "network_timeout");
    }
    throw new ApiError("无法连接服务，请确认后端已经启动。", "network_error");
  } finally {
    globalThis.clearTimeout(timeoutId);
  }
  if (!response.ok) {
    let payload: ApiErrorPayload = {};
    try {
      payload = (await response.json()) as ApiErrorPayload;
    } catch {
      // Fall through to a generic status message.
    }
    const fallbackMessage = response.status >= 500
      ? `应用服务暂时不可用（HTTP ${response.status}），请确认后端已经启动。`
      : `请求失败（HTTP ${response.status}）。`;
    throw new ApiError(
      payload.error?.message ?? fallbackMessage,
      payload.error?.code ?? "request_failed",
      response.status,
    );
  }
  try {
    return (await response.json()) as T;
  } catch {
    throw new ApiError("应用服务返回了无法识别的响应。", "invalid_response", response.status);
  }
}

export function translateText(payload: TranslateRequest): Promise<TranslateResult> {
  return request<TranslateResult>("/api/v1/translate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  }, TRANSLATION_REQUEST_TIMEOUT_MS);
}

export function fetchWord(term: string): Promise<WordDetail> {
  return request<WordDetail>(`/api/v1/words/${encodeURIComponent(term)}`);
}

export function fetchSuggestions(query: string, language: Language): Promise<Suggestion[]> {
  const params = new URLSearchParams({ q: query, lang: language });
  return request<Suggestion[]>(`/api/v1/suggestions?${params}`);
}

export function fetchHealth(): Promise<HealthResult> {
  return request<HealthResult>("/api/v1/health", undefined, HEALTH_REQUEST_TIMEOUT_MS);
}

export function heartbeatRuntime(clientId: string): Promise<RuntimeActivity> {
  return request<RuntimeActivity>("/api/v1/runtime/heartbeat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ clientId }),
  }, HEALTH_REQUEST_TIMEOUT_MS);
}

export function releaseRuntime(clientId: string): void {
  const url = "/api/v1/runtime/release";
  const body = JSON.stringify({ clientId });
  try {
    if (typeof navigator.sendBeacon === "function") {
      const payload = new Blob([body], { type: "application/json" });
      if (navigator.sendBeacon(url, payload)) return;
    }
  } catch {
    // Fall back to a keepalive request when sendBeacon is unavailable or denied.
  }
  void fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body,
    keepalive: true,
  }).catch(() => undefined);
}
