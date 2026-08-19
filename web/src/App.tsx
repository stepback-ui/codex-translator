import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ApiError,
  fetchHealth,
  fetchSuggestions,
  fetchWord,
  heartbeatRuntime,
  releaseRuntime,
  translateText,
} from "./api";
import {
  addFavorite,
  addHistory,
  clearFavorites,
  clearHistory,
  getFavorites,
  getHistory,
  makeId,
  removeFavorite,
  removeHistory,
  type FavoriteItem,
  type HistoryItem,
} from "./storage";
import type {
  HealthResult,
  Language,
  SourceLanguage,
  Suggestion,
  TranslateResult,
  WordDetail,
} from "./types";

const languageNames: Record<SourceLanguage, string> = {
  auto: "自动检测",
  en: "英语",
  zh: "中文",
};

interface BeforeInstallPromptEvent extends Event {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed"; platform: string }>;
}

function detectedLanguage(value: string): Language {
  const chinese = (value.match(/[\u3400-\u9fff]/g) ?? []).length;
  const latin = (value.match(/[A-Za-z]/g) ?? []).length;
  return chinese >= Math.max(1, latin) ? "zh" : "en";
}

function formatTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "时间未知";
  return new Intl.DateTimeFormat("zh-CN", {
    month: "numeric",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

function Icon({ name }: { name: "swap" | "copy" | "trash" | "star" | "clock" | "search" | "desktop" }) {
  const paths = {
    swap: <path d="m7 7-4 4 4 4M3 11h14M17 3l4 4-4 4M21 7H7" />,
    copy: <><rect x="8" y="8" width="11" height="11" rx="2" /><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2" /></>,
    trash: <><path d="M4 7h16M10 11v6M14 11v6M6 7l1 14h10l1-14M9 7V4h6v3" /></>,
    star: <path d="m12 3 2.7 5.5 6.1.9-4.4 4.3 1 6.1-5.4-2.9-5.4 2.9 1-6.1-4.4-4.3 6.1-.9L12 3Z" />,
    clock: <><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></>,
    search: <><circle cx="11" cy="11" r="7" /><path d="m20 20-4-4" /></>,
    desktop: <><rect x="3" y="4" width="18" height="13" rx="2" /><path d="M8 21h8M12 17v4" /></>,
  };
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" className="icon">
      {paths[name]}
    </svg>
  );
}

interface WordPanelProps {
  detail: WordDetail;
  loading: boolean;
  favorite: boolean;
  onFavorite: () => void;
  onLookup: (word: string) => void;
}

function WordPanel({ detail, loading, favorite, onFavorite, onLookup }: WordPanelProps) {
  const frequencyTags = [
    detail.frequency.oxford3000 ? "Oxford 3000" : null,
    detail.frequency.collins ? `Collins ${detail.frequency.collins}★` : null,
    ...detail.frequency.examTags.map((tag) => tag.toUpperCase()),
  ].filter(Boolean) as string[];

  return (
    <section className={`word-card ${loading ? "is-loading" : ""}`} aria-labelledby="word-title">
      <header className="word-header">
        <div>
          <p className="eyebrow">词典增强</p>
          <div className="word-title-row">
            <h2 id="word-title">{detail.word}</h2>
            {detail.phonetic && <span className="phonetic">/{detail.phonetic}/</span>}
          </div>
          {detail.lemma !== detail.word && <p className="lemma">Lemma · {detail.lemma}</p>}
        </div>
        <button
          type="button"
          className={`icon-button star-button ${favorite ? "active" : ""}`}
          onClick={onFavorite}
          aria-label={favorite ? "取消收藏单词" : "收藏单词"}
          title={favorite ? "取消收藏" : "收藏单词"}
        >
          <Icon name="star" />
        </button>
      </header>

      {frequencyTags.length > 0 && (
        <div className="tag-row" aria-label="词频与考试标签">
          {frequencyTags.map((tag) => <span className="meta-tag" key={tag}>{tag}</span>)}
          {detail.frequency.bnc && <span className="meta-tag quiet">BNC #{detail.frequency.bnc}</span>}
        </div>
      )}

      <div className="meaning-list">
        {detail.meanings.map((meaning, index) => (
          <article className="meaning" key={`${meaning.partOfSpeech}-${index}`}>
            <span className="part-of-speech">{meaning.partOfSpeech || "释义"}</span>
            <p className="meaning-zh">{meaning.definitionZh || "暂无中文释义"}</p>
            {meaning.definitionEn && <p className="meaning-en">{meaning.definitionEn}</p>}
          </article>
        ))}
      </div>

      {detail.forms.length > 0 && (
        <section className="detail-section">
          <h3>词形变化</h3>
          <div className="form-grid">
            {detail.forms.map((form, index) => (
              <button
                type="button"
                className="form-chip"
                onClick={() => onLookup(form.value)}
                key={`${form.label}-${form.value}-${index}`}
              >
                <span>{form.label}</span>
                <strong>{form.value}</strong>
              </button>
            ))}
          </div>
        </section>
      )}

      {(detail.etymology || detail.roots.length > 0) && (
        <section className="detail-section">
          <h3>词根与词源</h3>
          {detail.etymology && <p className="etymology">{detail.etymology}</p>}
          <div className="root-grid">
            {detail.roots.map((root) => (
              <article className="root-card" key={root.morpheme}>
                <div>
                  <strong>{root.morpheme}</strong>
                  <span>{root.rootType}</span>
                </div>
                <p>{root.meaning}</p>
                {root.origin && <small>{root.origin}</small>}
              </article>
            ))}
          </div>
        </section>
      )}

      {detail.relations.length > 0 && (
        <section className="detail-section">
          <h3>词义关系</h3>
          <div className="relations-list">
            {detail.relations.map((group, index) => (
              <article className="relation-group" key={`${group.sense}-${index}`}>
                <div className="relation-heading">
                  <span>{group.partOfSpeech}</span>
                  <strong>{group.sense}</strong>
                </div>
                {([
                  ["近义词", group.synonyms],
                  ["反义词", group.antonyms],
                  ["派生词", group.derived],
                ] as const).map(([label, words]) => words.length > 0 && (
                  <div className="relation-row" key={label}>
                    <span>{label}</span>
                    <div>
                      {words.map((word) => (
                        <button type="button" onClick={() => onLookup(word)} key={word}>{word}</button>
                      ))}
                    </div>
                  </div>
                ))}
              </article>
            ))}
          </div>
        </section>
      )}

      <section className="detail-section">
        <h3>日常例句</h3>
        {detail.examples.length > 0 ? (
          <div className="example-list">
            {detail.examples.map((example, index) => (
              <blockquote key={`${example.en}-${index}`}>
                <p>{example.en}</p>
                <footer>{example.zh}</footer>
                <small>来源 · {example.sourceId}</small>
              </blockquote>
            ))}
          </div>
        ) : (
          <div className="empty-inline">暂无有可靠来源的例句，我们不会自动编造内容。</div>
        )}
      </section>

      <footer className="sources">
        <span>数据来源</span>
        {detail.sources.map((source) => (
          <a href={source.url} target="_blank" rel="noreferrer" key={source.id}>
            {source.name} · {source.license}
          </a>
        ))}
      </footer>
    </section>
  );
}

export default function App() {
  const widgetMode = new URLSearchParams(window.location.search).get("widget") === "1";
  const [input, setInput] = useState("");
  const [source, setSource] = useState<SourceLanguage>("auto");
  const [result, setResult] = useState<TranslateResult | null>(null);
  const [wordDetail, setWordDetail] = useState<WordDetail | null>(null);
  const [suggestions, setSuggestions] = useState<Suggestion[]>([]);
  const [suggestionsOpen, setSuggestionsOpen] = useState(false);
  const [health, setHealth] = useState<HealthResult | null>(null);
  const [healthState, setHealthState] = useState<"checking" | "connected" | "unavailable">("checking");
  const [error, setError] = useState("");
  const [dictionaryError, setDictionaryError] = useState("");
  const [loading, setLoading] = useState(false);
  const [wordLoading, setWordLoading] = useState(false);
  const [copied, setCopied] = useState(false);
  const [libraryTab, setLibraryTab] = useState<"history" | "favorites">("history");
  const [history, setHistory] = useState<HistoryItem[]>(() => getHistory());
  const [favorites, setFavorites] = useState<FavoriteItem[]>(() => getFavorites());
  const [installPrompt, setInstallPrompt] = useState<BeforeInstallPromptEvent | null>(null);
  const [installHint, setInstallHint] = useState("");
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const loadingRef = useRef(false);
  const translationRequestRef = useRef(0);
  const wordRequestRef = useRef(0);
  const runtimeClientRef = useRef<string | null>(null);
  if (!runtimeClientRef.current) {
    runtimeClientRef.current = typeof crypto.randomUUID === "function"
      ? crypto.randomUUID()
      : `client_${Date.now()}_${Math.random().toString(36).slice(2)}`;
  }

  const currentInputLanguage = detectedLanguage(input);
  const effectiveSource = source === "auto" ? currentInputLanguage : source;
  const target: Language = effectiveSource === "zh" ? "en" : "zh";
  const translationFavoriteId = result
    ? makeId("translation", `${input}\u0000${result.translatedText}\u0000${result.target}`)
    : "";
  const translationIsFavorite = favorites.some((item) => item.id === translationFavoriteId);
  const wordFavoriteId = wordDetail ? makeId("word", wordDetail.word) : "";
  const wordIsFavorite = favorites.some((item) => item.id === wordFavoriteId);

  useEffect(() => {
    const clientId = runtimeClientRef.current!;
    let released = false;
    const heartbeat = () => void heartbeatRuntime(clientId).catch(() => undefined);
    const release = () => {
      if (released) return;
      released = true;
      releaseRuntime(clientId);
    };

    heartbeat();
    const heartbeatId = window.setInterval(heartbeat, 5_000);
    window.addEventListener("pagehide", release);
    return () => {
      window.clearInterval(heartbeatId);
      window.removeEventListener("pagehide", release);
      release();
    };
  }, []);

  useEffect(() => {
    let disposed = false;
    const checkHealth = async () => {
      try {
        const result = await fetchHealth();
        if (disposed) return;
        setHealth(result);
        setHealthState("connected");
      } catch {
        if (disposed) return;
        setHealth(null);
        setHealthState("unavailable");
      }
    };

    void checkHealth();
    const retryId = window.setInterval(() => void checkHealth(), 15_000);
    return () => {
      disposed = true;
      window.clearInterval(retryId);
    };
  }, []);

  useEffect(() => {
    const originalTitle = document.title;
    if (widgetMode) document.title = "辞镜翻译小组件";
    document.documentElement.classList.toggle("widget-document", widgetMode);
    return () => {
      document.title = originalTitle;
      document.documentElement.classList.remove("widget-document");
    };
  }, [widgetMode]);

  useEffect(() => {
    const capturePrompt = (event: Event) => {
      event.preventDefault();
      setInstallPrompt(event as BeforeInstallPromptEvent);
    };
    const markInstalled = () => {
      setInstallPrompt(null);
      setInstallHint("小组件已添加，可从桌面或开始菜单打开。");
    };
    window.addEventListener("beforeinstallprompt", capturePrompt);
    window.addEventListener("appinstalled", markInstalled);
    return () => {
      window.removeEventListener("beforeinstallprompt", capturePrompt);
      window.removeEventListener("appinstalled", markInstalled);
    };
  }, []);

  useEffect(() => {
    if (widgetMode) {
      setSuggestions([]);
      return;
    }
    const value = input.trim();
    const searchable = value.length > 0 && value.length <= 80 && !/[.!?。！？\n]/.test(value);
    if (!searchable) {
      setSuggestions([]);
      return;
    }
    let active = true;
    const timer = window.setTimeout(() => {
      fetchSuggestions(value, detectedLanguage(value))
        .then((items) => active && setSuggestions(items))
        .catch(() => active && setSuggestions([]));
    }, 220);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [input, widgetMode]);

  const lookupWord = useCallback(async (word: string, preserveTranslation = false) => {
    if (!preserveTranslation) {
      translationRequestRef.current += 1;
      loadingRef.current = false;
      setLoading(false);
      setResult(null);
      setCopied(false);
    }
    const requestId = ++wordRequestRef.current;
    setWordLoading(true);
    setDictionaryError("");
    setSuggestionsOpen(false);
    setSuggestions([]);
    try {
      const detail = await fetchWord(word);
      if (requestId !== wordRequestRef.current) return;
      setWordDetail(detail);
      setInput(word);
    } catch (requestError) {
      if (requestId !== wordRequestRef.current) return;
      setWordDetail(null);
      setDictionaryError(
        requestError instanceof ApiError ? requestError.message : "词典查询失败。",
      );
    } finally {
      if (requestId === wordRequestRef.current) setWordLoading(false);
    }
  }, []);

  const handleTranslate = useCallback(async () => {
    if (loadingRef.current) return;
    setSuggestionsOpen(false);
    setSuggestions([]);
    const text = input.trim();
    if (!text) {
      setError("请输入需要翻译的内容。");
      textareaRef.current?.focus();
      return;
    }
    if (text.length > 5000) {
      setError("输入内容不能超过 5,000 个字符。");
      return;
    }
    const requestId = ++translationRequestRef.current;
    loadingRef.current = true;
    setLoading(true);
    setError("");
    setDictionaryError("");
    let translated: TranslateResult | null = null;
    try {
      translated = await translateText({ text, source, target });
    } catch (requestError) {
      if (requestId !== translationRequestRef.current) return;
      setResult(null);
      setError(requestError instanceof ApiError ? requestError.message : "翻译失败，请稍后重试。");
      if (/^[A-Za-z]+(?:[-'][A-Za-z]+)*$/.test(text)) {
        const fallbackWordRequestId = ++wordRequestRef.current;
        try {
          const detail = await fetchWord(text);
          if (
            requestId === translationRequestRef.current
            && fallbackWordRequestId === wordRequestRef.current
          ) setWordDetail(detail);
        } catch {
          if (
            requestId === translationRequestRef.current
            && fallbackWordRequestId === wordRequestRef.current
          ) setWordDetail(null);
        }
      }
    } finally {
      if (requestId === translationRequestRef.current) {
        loadingRef.current = false;
        setLoading(false);
      }
    }

    if (requestId !== translationRequestRef.current || translated === null) return;
    setResult(translated);
    if (widgetMode) {
      setWordDetail(null);
      return;
    }

    setHistory(addHistory({
      id: makeId("history", `${text}\u0000${target}`),
      text,
      translatedText: translated.translatedText,
      source,
      target,
      createdAt: new Date().toISOString(),
    }));
    if (!translated.dictionaryTerm) {
      setWordDetail(null);
      return;
    }

    const wordRequestId = ++wordRequestRef.current;
    setWordLoading(true);
    try {
      const detail = await fetchWord(translated.dictionaryTerm);
      if (
        requestId === translationRequestRef.current
        && wordRequestId === wordRequestRef.current
      ) setWordDetail(detail);
    } catch (requestError) {
      if (
        requestId === translationRequestRef.current
        && wordRequestId === wordRequestRef.current
      ) {
        const message = requestError instanceof ApiError ? requestError.message : "词典详情加载失败。";
        setWordDetail(null);
        setDictionaryError(`译文已生成，但${message}`);
      }
    } finally {
      if (wordRequestId === wordRequestRef.current) setWordLoading(false);
    }
  }, [input, source, target, widgetMode]);

  const handleInstallWidget = async () => {
    setInstallHint("");
    if (installPrompt) {
      await installPrompt.prompt();
      const choice = await installPrompt.userChoice;
      setInstallPrompt(null);
      setInstallHint(
        choice.outcome === "accepted"
          ? "正在安装小组件，完成后可从桌面或开始菜单打开。"
          : "已取消安装，你可以随时再次尝试。",
      );
      return;
    }

    const widgetUrl = new URL(window.location.href);
    widgetUrl.search = "?widget=1";
    const popup = window.open(
      widgetUrl.toString(),
      "cijing-translation-widget",
      "popup=yes,width=460,height=700,resizable=yes,scrollbars=yes",
    );
    setInstallHint(
      popup
        ? "已打开小组件预览。若浏览器未弹出安装提示，可从浏览器菜单选择“安装应用”。"
        : "浏览器阻止了小窗，请允许弹出窗口后重试。",
    );
  };

  const handleSourceChange = (next: SourceLanguage) => {
    translationRequestRef.current += 1;
    loadingRef.current = false;
    setLoading(false);
    setResult(null);
    setCopied(false);
    setError("");
    setSource(next);
  };

  const handleSwap = () => {
    if (!result) return;
    const previousInput = input;
    setInput(result.translatedText);
    setSource("auto");
    setResult({
      ...result,
      translatedText: previousInput,
      source: "auto",
      target: result.detectedSource,
      detectedSource: result.target,
      dictionaryTerm: null,
    });
    setWordDetail(null);
  };

  const clearInput = () => {
    translationRequestRef.current += 1;
    wordRequestRef.current += 1;
    loadingRef.current = false;
    setLoading(false);
    setWordLoading(false);
    setInput("");
    setResult(null);
    setWordDetail(null);
    setSuggestions([]);
    setError("");
    setDictionaryError("");
    setCopied(false);
    textareaRef.current?.focus();
  };

  const copyResult = async () => {
    if (!result) return;
    try {
      if (!navigator.clipboard?.writeText) throw new Error("Clipboard unavailable");
      await navigator.clipboard.writeText(result.translatedText);
      setError("");
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1400);
    } catch {
      setCopied(false);
      setError("无法复制译文，请手动选择并复制。浏览器可能未授予剪贴板权限。");
    }
  };

  const toggleTranslationFavorite = () => {
    if (!result) return;
    if (translationIsFavorite) {
      setFavorites(removeFavorite(translationFavoriteId));
      return;
    }
    setFavorites(addFavorite({
      id: translationFavoriteId,
      type: "translation",
      label: input,
      detail: result.translatedText,
      text: input,
      translatedText: result.translatedText,
      source,
      target: result.target,
      createdAt: new Date().toISOString(),
    }));
  };

  const toggleWordFavorite = () => {
    if (!wordDetail) return;
    if (wordIsFavorite) {
      setFavorites(removeFavorite(wordFavoriteId));
      return;
    }
    const summary = wordDetail.meanings[0]?.definitionZh ?? "已收藏词条";
    setFavorites(addFavorite({
      id: wordFavoriteId,
      type: "word",
      label: wordDetail.word,
      detail: summary,
      word: wordDetail.word,
      createdAt: new Date().toISOString(),
    }));
  };

  const openHistory = (item: HistoryItem) => {
    translationRequestRef.current += 1;
    wordRequestRef.current += 1;
    loadingRef.current = false;
    setLoading(false);
    setInput(item.text);
    setSource(item.source);
    setResult({
      translatedText: item.translatedText,
      detectedSource: item.source === "auto" ? detectedLanguage(item.text) : item.source,
      source: item.source,
      target: item.target,
      provider: "history",
      dictionaryTerm: null,
    });
    setError("");
    if (/^[A-Za-z]+(?:[-'][A-Za-z]+)*$/.test(item.text)) void lookupWord(item.text, true);
  };

  const openFavorite = (item: FavoriteItem) => {
    if (item.type === "word") {
      void lookupWord(item.word);
      return;
    }
    openHistory({
      id: item.id,
      text: item.text,
      translatedText: item.translatedText,
      source: item.source,
      target: item.target,
      createdAt: item.createdAt,
    });
  };

  const libraryItems = libraryTab === "history" ? history : favorites;
  const statusText = useMemo(() => {
    if (healthState === "checking") return "服务状态检测中";
    if (healthState === "unavailable" || !health) return "无法连接应用服务 · 将自动重试";
    if (!health.dictionaryReady) return "词典数据不可用";
    if (!health.translationConfigured) return "词典可用 · 翻译服务未配置";
    return health.translationReady ? `翻译服务 · ${health.provider}` : "翻译服务正在启动或暂不可用";
  }, [health, healthState]);
  const dictionaryStatusClass = healthState === "unavailable"
    ? "status-dot error"
    : health?.dictionaryReady ? "status-dot ready" : "status-dot";
  const translationStatusClass = healthState === "unavailable"
    ? "status-dot error"
    : health?.translationReady
      ? "status-dot ready"
      : health?.translationConfigured ? "status-dot starting" : "status-dot";

  return (
    <div className={`app-shell ${widgetMode ? "widget-mode" : ""}`}>
      {widgetMode ? (
        <header className="widget-header">
          <a href={window.location.pathname} target="_blank" rel="noreferrer" className="widget-brand" aria-label="在浏览器中打开辞镜完整网页">
            <span className="brand-mark">辞</span>
            <span><strong>辞镜</strong><small>翻译小组件</small></span>
          </a>
          <div className="widget-status" title={statusText}>
            <span className={translationStatusClass} />
            {healthState === "checking"
              ? "检测中"
              : healthState === "unavailable"
                ? "服务不可用"
                : health?.translationReady
                  ? "服务已连接"
                  : health?.translationConfigured ? "服务启动中" : "服务未配置"}
          </div>
        </header>
      ) : (
        <header className="site-header">
          <a href="#top" className="brand" aria-label="辞镜首页">
            <span className="brand-mark">辞</span>
            <span><strong>辞镜</strong><small>中英翻译器</small></span>
          </a>
          <div className="header-actions">
            <div className="header-status">
              <span className={dictionaryStatusClass} />
              {statusText}
            </div>
            <button type="button" className="widget-install-button" onClick={() => void handleInstallWidget()} aria-label="安装桌面翻译小组件">
              <Icon name="desktop" />
              <span>桌面小组件</span>
            </button>
          </div>
        </header>
      )}

      <main id="top">
        {!widgetMode && <div className="hero-layout">
          <section className="hero">
            <p className="eyebrow">TRANSLATE · UNDERSTAND · REMEMBER</p>
            <h1>不只翻译，也看见<br /><em>词语的来路。</em></h1>
            <p>中英句段互译，附带词形、词根、派生词与语义关系。</p>
          </section>

          <aside className="library-card hero-library" aria-label="历史与收藏">
            <div className="library-tabs">
              <button type="button" className={libraryTab === "history" ? "active" : ""} onClick={() => setLibraryTab("history")}>
                <Icon name="clock" />历史 <span>{history.length}</span>
              </button>
              <button type="button" className={libraryTab === "favorites" ? "active" : ""} onClick={() => setLibraryTab("favorites")}>
                <Icon name="star" />收藏 <span>{favorites.length}</span>
              </button>
            </div>
            <div className="library-heading">
              <p>仅保存在此浏览器</p>
              {libraryItems.length > 0 && (
                <button type="button" onClick={() => libraryTab === "history" ? setHistory(clearHistory()) : setFavorites(clearFavorites())}>全部清除</button>
              )}
            </div>
            {libraryItems.length === 0 ? (
              <div className="library-empty">
                <span>{libraryTab === "history" ? "⌁" : "☆"}</span>
                <p>{libraryTab === "history" ? "翻译后会在这里留下记录" : "还没有收藏内容"}</p>
              </div>
            ) : (
              <div className="library-list">
                {libraryTab === "history"
                  ? history.map((item) => (
                    <article key={item.id}>
                      <button type="button" className="library-item-main" onClick={() => openHistory(item)}>
                        <strong>{item.text}</strong><span>{item.translatedText}</span><small>{formatTime(item.createdAt)}</small>
                      </button>
                      <button type="button" className="remove-button" onClick={() => setHistory(removeHistory(item.id))} aria-label="删除历史"><Icon name="trash" /></button>
                    </article>
                  ))
                  : favorites.map((item) => (
                    <article key={item.id}>
                      <button type="button" className="library-item-main" onClick={() => openFavorite(item)}>
                        <strong>{item.label}</strong><span>{item.detail}</span><small>{item.type === "word" ? "单词" : "翻译"} · {formatTime(item.createdAt)}</small>
                      </button>
                      <button type="button" className="remove-button" onClick={() => setFavorites(removeFavorite(item.id))} aria-label="删除收藏"><Icon name="trash" /></button>
                    </article>
                  ))}
              </div>
            )}
          </aside>
        </div>}

        <section className={`translator-card ${widgetMode ? "widget-translator" : ""}`} aria-label="中英翻译">
          <div className="language-toolbar">
            <label>
              <span className="sr-only">源语言</span>
              <select value={source} onChange={(event) => handleSourceChange(event.target.value as SourceLanguage)}>
                <option value="auto">自动检测</option>
                <option value="en">英语</option>
                <option value="zh">中文</option>
              </select>
            </label>
            <button type="button" className="swap-button" onClick={handleSwap} disabled={!result} aria-label="使用译文反向翻译">
              <Icon name="swap" />
            </button>
            <div className="auto-target" aria-label={`目标语言自动检测，将译为${languageNames[target]}`}>
              <strong>自动检测</strong>
              <span>{input.trim() ? `将译为${languageNames[target]}` : "按输入自动选择"}</span>
            </div>
          </div>

          <div className="translator-grid">
            <div className="input-pane">
              <textarea
                ref={textareaRef}
                value={input}
                maxLength={5000}
                onChange={(event) => {
                  translationRequestRef.current += 1;
                  wordRequestRef.current += 1;
                  loadingRef.current = false;
                  setLoading(false);
                  setWordLoading(false);
                  setInput(event.target.value);
                  setResult(null);
                  setWordDetail(null);
                  setCopied(false);
                  setSuggestionsOpen(true);
                  setError("");
                  setDictionaryError("");
                }}
                onKeyDown={(event) => {
                  if (event.key === "Escape") {
                    setSuggestionsOpen(false);
                    return;
                  }
                  if (event.key !== "Enter" || event.nativeEvent.isComposing) return;
                  event.preventDefault();
                  if (event.ctrlKey || event.metaKey) {
                    const textarea = event.currentTarget;
                    const start = textarea.selectionStart;
                    const nextInput = `${input.slice(0, start)}\n${input.slice(textarea.selectionEnd)}`.slice(0, 5000);
                    translationRequestRef.current += 1;
                    wordRequestRef.current += 1;
                    loadingRef.current = false;
                    setLoading(false);
                    setWordLoading(false);
                    setInput(nextInput);
                    setResult(null);
                    setWordDetail(null);
                    setCopied(false);
                    setError("");
                    setDictionaryError("");
                    window.requestAnimationFrame(() => textarea.setSelectionRange(start + 1, start + 1));
                    return;
                  }
                  void handleTranslate();
                }}
                placeholder="输入要翻译的中文、英文或单词…"
                aria-label="要翻译的文本"
              />
              {!widgetMode && suggestionsOpen && suggestions.length > 0 && (
                <div className="suggestions" role="listbox" aria-label="词典建议">
                  {suggestions.map((suggestion) => (
                    <button type="button" role="option" onClick={() => void lookupWord(suggestion.term)} key={suggestion.term}>
                      <strong>{suggestion.term}</strong>
                      <span>{suggestion.translation?.split("\n")[0]}</span>
                    </button>
                  ))}
                </div>
              )}
              <div className="pane-actions">
                <button type="button" className="text-button" onClick={clearInput} disabled={!input}>清空</button>
                <span className={input.length >= 4800 ? "char-count warning" : "char-count"}>{input.length} / 5000</span>
              </div>
            </div>

            <div className="output-pane" aria-live="polite">
              {loading ? (
                <div className="loading-state"><span /><p>正在翻译…</p></div>
              ) : result ? (
                <>
                  <p className="translation-output">{result.translatedText}</p>
                  <div className="provider-label">{languageNames[result.detectedSource]} → {languageNames[result.target]} · {result.provider}</div>
                </>
              ) : (
                <div className="output-placeholder">
                  <span>译</span>
                  <p>译文会显示在这里</p>
                </div>
              )}
              <div className="pane-actions output-actions">
                <button type="button" className="icon-button" onClick={() => void copyResult()} disabled={!result} aria-label="复制译文">
                  <Icon name="copy" /><span>{copied ? "已复制" : "复制"}</span>
                </button>
                {!widgetMode && <button
                  type="button"
                  className={`icon-button ${translationIsFavorite ? "active" : ""}`}
                  onClick={toggleTranslationFavorite}
                  disabled={!result}
                  aria-label={translationIsFavorite ? "取消收藏译文" : "收藏译文"}
                >
                  <Icon name="star" /><span>收藏</span>
                </button>}
              </div>
            </div>
          </div>

          {(error || dictionaryError) && <div className="error-banner" role="alert">{error || dictionaryError}</div>}
          <div className="translate-footer">
            <span>Enter 翻译 · Ctrl / ⌘ + Enter 换行</span>
            <button type="button" className="primary-button" onClick={() => void handleTranslate()} disabled={loading || !input.trim()}>
              {loading ? "翻译中" : "开始翻译"}
            </button>
          </div>
        </section>

        {!widgetMode && <div className="content-grid">
          <div className="dictionary-column">
            {wordLoading && !wordDetail && <div className="skeleton-card">正在查询词典…</div>}
            {wordDetail ? (
              <WordPanel
                detail={wordDetail}
                loading={wordLoading}
                favorite={wordIsFavorite}
                onFavorite={toggleWordFavorite}
                onLookup={(word) => void lookupWord(word)}
              />
            ) : (
              <section className="dictionary-empty">
                <Icon name="search" />
                <h2>查一个词，看到更多</h2>
                <p>输入英文单词，或从中文候选中选择词条，即可查看构词与语义关系。</p>
                <div>
                  {["hello", "good", "went", "unhappy", "bank"].map((word) => (
                    <button type="button" onClick={() => void lookupWord(word)} key={word}>{word}</button>
                  ))}
                </div>
              </section>
            )}
          </div>

        </div>}
      </main>

      {!widgetMode && <footer className="site-footer">
        <span>辞镜 · 数据留在你的设备</span>
        <a href="/api/docs">API 文档</a>
        <a href="https://github.com/skywind3000/ECDICT" target="_blank" rel="noreferrer">开放数据说明</a>
      </footer>}
      {installHint && !widgetMode && <div className="install-feedback" role="status">{installHint}</div>}
    </div>
  );
}
