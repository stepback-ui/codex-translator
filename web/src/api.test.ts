import { afterEach, describe, expect, it, vi } from "vitest";
import { fetchHealth, fetchWord, translateText } from "./api";

describe("API client resilience", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("sends a JSON translation request", async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ translatedText: "你好" }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    await translateText({ text: "hello", source: "en", target: "zh" });

    expect(fetchMock).toHaveBeenCalledOnce();
    const [url, init] = fetchMock.mock.calls[0] as unknown as [RequestInfo | URL, RequestInit | undefined];
    expect(url).toBe("/api/v1/translate");
    expect(init).toMatchObject({ method: "POST", headers: { "Content-Type": "application/json" } });
    expect(JSON.parse(String(init?.body))).toEqual({ text: "hello", source: "en", target: "zh" });
  });

  it("URL-encodes dictionary terms", async () => {
    const fetchMock = vi.fn(async () => new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    await fetchWord("rock/roll?");

    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/words/rock%2Froll%3F",
      expect.objectContaining({ signal: expect.any(AbortSignal) }),
    );
  });

  it("maps network failures to a friendly API error", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("offline"); }));

    await expect(fetchWord("hello")).rejects.toMatchObject({
      name: "ApiError",
      code: "network_error",
      status: 0,
    });
  });

  it("preserves structured server error details", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({
      error: { code: "provider_timeout", message: "翻译服务响应超时。" },
    }), { status: 504 })));

    await expect(fetchWord("hello")).rejects.toEqual(
      expect.objectContaining({ code: "provider_timeout", status: 504, message: "翻译服务响应超时。" }),
    );
  });

  it("falls back to the HTTP status for a non-JSON error", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("gateway down", { status: 502 })));

    await expect(fetchWord("hello")).rejects.toMatchObject({
      code: "request_failed",
      status: 502,
      message: "应用服务暂时不可用（HTTP 502），请确认后端已经启动。",
    });
  });

  it("times out a health check when the proxy never responds", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("fetch", vi.fn((_url: RequestInfo | URL, init?: RequestInit) => (
      new Promise<Response>((_resolve, reject) => {
        init?.signal?.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError")));
      })
    )));

    const assertion = expect(fetchHealth()).rejects.toMatchObject({
      code: "network_timeout",
      status: 0,
      message: "服务连接超时，请确认后端已经启动。",
    });
    await vi.advanceTimersByTimeAsync(5_000);
    await assertion;
  });
});
