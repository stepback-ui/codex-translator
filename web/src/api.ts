import type {
  ApiErrorPayload,
  HealthResult,
  Language,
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

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(url, init);
  } catch {
    throw new ApiError("无法连接服务，请确认后端已经启动。", "network_error");
  }
  if (!response.ok) {
    let payload: ApiErrorPayload = {};
    try {
      payload = (await response.json()) as ApiErrorPayload;
    } catch {
      // Fall through to a generic status message.
    }
    throw new ApiError(
      payload.error?.message ?? `请求失败（HTTP ${response.status}）。`,
      payload.error?.code ?? "request_failed",
      response.status,
    );
  }
  return (await response.json()) as T;
}

export function translateText(payload: TranslateRequest): Promise<TranslateResult> {
  return request<TranslateResult>("/api/v1/translate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function fetchWord(term: string): Promise<WordDetail> {
  return request<WordDetail>(`/api/v1/words/${encodeURIComponent(term)}`);
}

export function fetchSuggestions(query: string, language: Language): Promise<Suggestion[]> {
  const params = new URLSearchParams({ q: query, lang: language });
  return request<Suggestion[]>(`/api/v1/suggestions?${params}`);
}

export function fetchHealth(): Promise<HealthResult> {
  return request<HealthResult>("/api/v1/health");
}

