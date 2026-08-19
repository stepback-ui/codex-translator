import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";

describe("App", () => {
  beforeEach(() => {
    localStorage.clear();
    window.history.replaceState({}, "", "/");
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/health")) {
        return new Response(JSON.stringify({
          status: "ok",
          dictionaryReady: true,
          translationConfigured: false,
          translationReady: false,
          provider: "unconfigured",
        }), { status: 200 });
      }
      if (url.includes("/suggestions")) {
        const suggestions = url.includes("q=translat")
          ? [{ term: "translator", translation: "n. 译员" }]
          : [];
        return new Response(JSON.stringify(suggestions), { status: 200 });
      }
      if (url.includes("/translate")) {
        return new Response(JSON.stringify({
          translatedText: "v. 翻译",
          detectedSource: "en",
          source: "auto",
          target: "zh",
          provider: "dictionary",
          dictionaryTerm: null,
        }), { status: 200 });
      }
      return new Response(JSON.stringify({
        error: { code: "word_not_found", message: "没有找到该词条。" },
      }), { status: 404 });
    }));
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("renders translator-first controls and local library", async () => {
    render(<App />);
    expect(screen.getByRole("heading", { name: /不只翻译/ })).toBeInTheDocument();
    const input = screen.getByLabelText("要翻译的文本");
    expect(input).toHaveAttribute("maxlength", "5000");
    expect(screen.getByRole("button", { name: "开始翻译" })).toBeDisabled();
    expect(screen.getByLabelText(/目标语言自动检测，将译为中文/)).toBeInTheDocument();
    fireEvent.change(input, { target: { value: "你好" } });
    expect(screen.getByLabelText(/目标语言自动检测，将译为英语/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "开始翻译" })).toBeEnabled();
    expect(fireEvent.keyDown(input, { key: "Enter", ctrlKey: true })).toBe(false);
    expect(input).toHaveValue("你好\n");
    fireEvent.change(input, { target: { value: "你好" } });
    expect(fireEvent.keyDown(input, { key: "Enter" })).toBe(false);
    expect(screen.getByText("仅保存在此浏览器")).toBeInTheDocument();
    expect(await screen.findByText(/词典可用/)).toBeInTheDocument();
  });

  it("closes dictionary suggestions when translation starts", async () => {
    render(<App />);
    const input = screen.getByLabelText("要翻译的文本");

    fireEvent.change(input, { target: { value: "translat" } });
    expect(await screen.findByRole("listbox", { name: "词典建议" })).toBeInTheDocument();

    fireEvent.keyDown(input, { key: "Enter" });
    expect(screen.queryByRole("listbox", { name: "词典建议" })).not.toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("button", { name: "开始翻译" })).toBeEnabled());

    fireEvent.change(input, { target: { value: "translato" } });
    expect(await screen.findByRole("listbox", { name: "词典建议" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "开始翻译" }));
    expect(screen.queryByRole("listbox", { name: "词典建议" })).not.toBeInTheDocument();
  });

  it("offers the browser install flow for the desktop widget", async () => {
    render(<App />);
    const prompt = vi.fn(async () => undefined);
    const installEvent = new Event("beforeinstallprompt", { cancelable: true });
    Object.assign(installEvent, {
      prompt,
      userChoice: Promise.resolve({ outcome: "accepted", platform: "web" }),
    });

    window.dispatchEvent(installEvent);
    fireEvent.click(await screen.findByRole("button", { name: "安装桌面翻译小组件" }));

    await waitFor(() => expect(prompt).toHaveBeenCalledOnce());
    expect(await screen.findByRole("status")).toHaveTextContent("正在安装小组件");
  });

  it("renders a translation-only widget without changing the full website", async () => {
    window.history.replaceState({}, "", "/?widget=1");
    render(<App />);

    expect(screen.getByText("翻译小组件")).toBeInTheDocument();
    expect(screen.getByLabelText("要翻译的文本")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: /不只翻译/ })).not.toBeInTheDocument();
    expect(screen.queryByLabelText("历史与收藏")).not.toBeInTheDocument();
    expect(screen.queryByText("查一个词，看到更多")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "安装桌面翻译小组件" })).not.toBeInTheDocument();
  });

  it("shows an unavailable state instead of checking forever when health fails", async () => {
    vi.stubGlobal("fetch", vi.fn(async (request: RequestInfo | URL) => {
      if (String(request).includes("/health")) throw new TypeError("offline");
      return new Response("[]");
    }));
    render(<App />);

    expect(await screen.findByText("无法连接应用服务 · 将自动重试")).toBeInTheDocument();
    expect(screen.queryByText("服务状态检测中")).not.toBeInTheDocument();
  });

  it("shows a configured provider as starting until it is reachable", async () => {
    vi.stubGlobal("fetch", vi.fn(async (request: RequestInfo | URL) => {
      if (String(request).includes("/health")) return new Response(JSON.stringify({
        status: "degraded",
        dictionaryReady: true,
        translationConfigured: true,
        translationReady: false,
        provider: "libretranslate",
      }));
      return new Response(JSON.stringify({ activeClients: 1, everConnected: true }));
    }));
    render(<App />);

    expect(await screen.findByText("翻译服务正在启动或暂不可用")).toBeInTheDocument();
  });

  it("registers and releases a distinct runtime client", async () => {
    const fetchMock = vi.mocked(fetch);
    render(<App />);

    await waitFor(() => expect(
      fetchMock.mock.calls.some(([url]) => String(url).includes("/runtime/heartbeat")),
    ).toBe(true));
    window.dispatchEvent(new Event("pagehide"));
    await waitFor(() => expect(
      fetchMock.mock.calls.some(([url]) => String(url).includes("/runtime/release")),
    ).toBe(true));

    const heartbeatCall = fetchMock.mock.calls.find(([url]) => String(url).includes("/runtime/heartbeat"));
    const releaseCall = fetchMock.mock.calls.find(([url]) => String(url).includes("/runtime/release"));
    expect(JSON.parse(String(heartbeatCall?.[1]?.body)).clientId).toBe(
      JSON.parse(String(releaseCall?.[1]?.body)).clientId,
    );
  });

  it("prevents duplicate requests and ignores an obsolete in-flight result", async () => {
    let resolveTranslation!: (response: Response) => void;
    const pending = new Promise<Response>((resolve) => { resolveTranslation = resolve; });
    const fetchMock = vi.fn(async (request: RequestInfo | URL) => {
      const url = String(request);
      if (url.includes("/health")) return new Response(JSON.stringify({ status: "ok", dictionaryReady: true, translationConfigured: true, translationReady: true, provider: "stub" }));
      if (url.includes("/suggestions")) return new Response("[]");
      if (url.includes("/translate")) return pending;
      return new Response("{}", { status: 404 });
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<App />);

    const input = screen.getByLabelText("要翻译的文本");
    fireEvent.change(input, { target: { value: "hello" } });
    fireEvent.keyDown(input, { key: "Enter" });
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => expect(fetchMock.mock.calls.filter(([url]) => String(url).includes("/translate"))).toHaveLength(1));

    fireEvent.change(input, { target: { value: "new text" } });
    resolveTranslation(new Response(JSON.stringify({
      translatedText: "你好",
      detectedSource: "en",
      source: "auto",
      target: "zh",
      provider: "stub",
      dictionaryTerm: null,
    })));

    await waitFor(() => expect(screen.getByRole("button", { name: "开始翻译" })).toBeEnabled());
    expect(input).toHaveValue("new text");
    expect(screen.queryByText("你好", { exact: true })).not.toBeInTheDocument();
  });

  it("keeps a successful translation when dictionary enrichment fails", async () => {
    vi.stubGlobal("fetch", vi.fn(async (request: RequestInfo | URL) => {
      const url = String(request);
      if (url.includes("/health")) return new Response(JSON.stringify({ status: "ok", dictionaryReady: true, translationConfigured: true, translationReady: true, provider: "stub" }));
      if (url.includes("/suggestions")) return new Response("[]");
      if (url.includes("/translate")) return new Response(JSON.stringify({
        translatedText: "bank",
        detectedSource: "zh",
        source: "auto",
        target: "en",
        provider: "stub",
        dictionaryTerm: "bank",
      }));
      return new Response(JSON.stringify({ error: { code: "word_unavailable", message: "词典暂时不可用。" } }), { status: 503 });
    }));
    render(<App />);

    fireEvent.change(screen.getByLabelText("要翻译的文本"), { target: { value: "银行" } });
    fireEvent.click(screen.getByRole("button", { name: "开始翻译" }));

    expect(await screen.findByText("bank", { exact: true })).toBeInTheDocument();
    expect(await screen.findByRole("alert")).toHaveTextContent("译文已生成");
  });
});
