import { expect, test } from "@playwright/test";

test.beforeEach(async ({ page }) => {
  await page.route("**/api/v1/health", (route) => route.fulfill({
    json: { status: "ok", dictionaryReady: true, translationConfigured: true, translationReady: true, provider: "stub" },
  }));
  await page.route("**/api/v1/runtime/**", (route) => route.fulfill({
    json: { activeClients: 1, everConnected: true },
  }));
  await page.route("**/api/v1/suggestions?**", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/v1/translate", (route) => route.fulfill({
    json: {
      translatedText: "你好",
      detectedSource: "en",
      source: "auto",
      target: "zh",
      provider: "stub",
      dictionaryTerm: null,
    },
  }));
});

test("translates, copies to history, and swaps languages", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("要翻译的文本").fill("hello");
  await page.getByRole("button", { name: "开始翻译" }).click();
  await expect(page.getByLabel("中英翻译").getByText("你好", { exact: true })).toBeVisible();
  await expect(page.getByLabel("历史与收藏").getByText("hello", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "使用译文反向翻译" }).click();
  await expect(page.getByLabel("要翻译的文本")).toHaveValue("你好");
});

test("keeps the full website while the widget route only exposes translation", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: /不只翻译/ })).toBeVisible();
  await expect(page.getByRole("button", { name: "安装桌面翻译小组件" })).toBeVisible();

  await page.goto("/?widget=1");
  await expect(page.getByText("翻译小组件")).toBeVisible();
  await expect(page.getByLabel("要翻译的文本")).toBeVisible();
  await expect(page.getByRole("heading", { name: /不只翻译/ })).toHaveCount(0);
  await expect(page.getByLabel("历史与收藏")).toHaveCount(0);
  await expect(page.getByText("查一个词，看到更多")).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true);
});

test("recovers from a translation service error without losing input", async ({ page }) => {
  await page.unroute("**/api/v1/translate");
  let attempts = 0;
  await page.route("**/api/v1/translate", (route) => {
    attempts += 1;
    return attempts === 1
      ? route.fulfill({ status: 503, json: { error: { code: "provider_unavailable", message: "翻译服务暂时不可用。" } } })
      : route.fulfill({ json: {
          translatedText: "你好",
          detectedSource: "en",
          source: "auto",
          target: "zh",
          provider: "stub",
          dictionaryTerm: null,
        } });
  });

  await page.goto("/");
  const input = page.getByLabel("要翻译的文本");
  await input.fill("hello");
  await page.getByRole("button", { name: "开始翻译" }).click();
  await expect(page.getByRole("alert")).toContainText("翻译服务暂时不可用");
  await expect(input).toHaveValue("hello");

  await page.getByRole("button", { name: "开始翻译" }).click();
  await expect(page.getByLabel("中英翻译").getByText("你好", { exact: true })).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
});
