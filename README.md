# 辞镜 · 中英翻译器

一个以通用中英翻译为主、单词深度解析为辅的响应式 Web 应用。它支持句段翻译、中文反向查词、词形与 Lemma、词根词缀、按词义分组的近义词/反义词/派生词，以及带来源的双语例句。

> **English summary:** Cijing is a privacy-conscious Chinese–English translator and learning dictionary built with FastAPI, React, TypeScript, and SQLite FTS5. It supports pluggable translation providers, reverse dictionary lookup, morphology, semantic relations, sourced examples, and an installable desktop widget.

## 快速开始

使用 Docker 启动内置 fixture 版本：

```bash
git clone https://github.com/stepback-ui/codex-translator.git
cd codex-translator
docker compose up --build
```

打开 <http://localhost:8000>。内置 fixture 可以直接查词；如需句段翻译，请复制 `.env.example` 为 `.env` 并按下文配置翻译服务。

## 已实现能力

- 自动检测中文或英文，在两个方向之间翻译最多 5,000 个字符。
- 可通过环境变量选择免密 MyMemory 公共 API 或 LibreTranslate 兼容服务；没有配置时仍能完整查词。
- SQLite FTS5 英文前缀搜索和中文释义反向索引。
- 单词详情包含音标、中英释义、词形、词根、语义关系、词频标签和可靠例句。
- 历史记录最多 50 条、收藏最多 200 条，仅保存在当前浏览器。
- 原始完整网页之外，可安装一个只保留翻译功能的桌面小组件。
- FastAPI OpenAPI 文档、统一错误结构、健康检查及响应式桌面/手机界面。
- 固定上游提交与 Git blob 校验的数据构建流程。

仓库自带 11 个词条的小型可信 fixture，足以立即体验和运行测试。完整词库不会提交到 Git，需要用数据初始化命令下载。

## 技术栈与项目结构

| 层级 | 技术 |
|---|---|
| Web | React 19、TypeScript、Vite、Vitest、Playwright |
| API | FastAPI、Pydantic、HTTPX、Uvicorn |
| 数据 | SQLite FTS5、ECDICT、Open English WordNet、OpenEtymology |
| 翻译 | LibreTranslate 兼容服务或 MyMemory 公共 API |

```text
server/   FastAPI 应用、词典仓储、翻译适配器与后端测试
web/      React 前端、PWA 小组件、组件测试与端到端测试
scripts/  固定来源并校验数据的初始化脚本
data/     数据源锁文件与可提交的最小 fixture
```

## 本地开发

要求 Python 3.12+、Node.js 22+ 和 pnpm 10+。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[test,data]"
python scripts/init_data.py --mode fixture

pnpm --dir web install
```

分别启动 API 和前端开发服务器：

```powershell
python -m uvicorn app.main:app --app-dir server --reload
pnpm --dir web dev
```

打开 <http://localhost:5173>。API 文档位于 <http://localhost:8000/api/docs>。

## 桌面翻译小组件

完整网页顶部保留“桌面小组件”入口。使用 Edge、Chrome 等支持可安装 Web 应用的桌面浏览器打开网页，点击该入口并确认安装后，桌面或开始菜单会新增“辞镜翻译”图标；从该图标启动时只显示语言选择、输入、译文和复制操作。原始网页仍可照常通过根地址访问，功能不会被替换。

若当前浏览器暂时没有提供安装事件，按钮会打开 `/?widget=1` 独立小窗作为预览，并提示从浏览器菜单选择“安装应用”。本地 `localhost` 可直接测试；部署到其他设备时需要使用 HTTPS，翻译后端也必须保持可访问。

### Windows 按需启动（推荐日常使用）

按需模式不会创建开机启动项、计划任务或 Windows 服务。点击入口时才在后台加载 FastAPI、词典和 LibreTranslate，关闭最后一个网页或小组件后会自动释放进程与模型内存。

首次配置时运行：

```powershell
.\scripts\install_on_demand.ps1
```

脚本会构建生产页面，并在桌面和开始菜单创建“辞镜翻译网页”与“辞镜翻译小组件”两个入口。同名旧快捷方式和 Chrome PWA 入口会先备份。以后重启电脑后直接点击任一入口即可；启动页会显示本地服务和中英模型的载入进度。

如需移除按需入口并恢复旧快捷方式：

```powershell
.\scripts\uninstall_on_demand.ps1
```

直接在浏览器输入 `localhost` 无法唤醒已停止的本地服务，日常使用请从受管快捷方式进入。

## 配置翻译服务

复制 `.env.example` 为 `.env`。推荐在本机运行 LibreTranslate：没有第三方每日额度，翻译文本也不会离开本机。Windows 没有 Docker 时，可进行一次性安装：

```powershell
python -m venv .venv-libretranslate
.\.venv-libretranslate\Scripts\python.exe -m pip install -r server\requirements-libretranslate.txt
```

按需快捷方式会自动启动该服务；仅在调试或不使用按需管理器时，才需要在独立终端手动启动：

```powershell
.\scripts\start_libretranslate.ps1
```

首次启动会把中英双向模型下载到 `data/libretranslate/`，以后会直接复用。对应配置为：

```dotenv
TRANSLATION_PROVIDER=libretranslate
LIBRETRANSLATE_URL=http://127.0.0.1:5000
LIBRETRANSLATE_API_KEY=
TRANSLATION_TIMEOUT_SECONDS=60
```

修改 `.env` 后需要重启 FastAPI。若不想运行本地模型，也可以回退到 MyMemory 公共 API：

```dotenv
TRANSLATION_PROVIDER=mymemory
MYMEMORY_URL=https://api.mymemory.translated.net
MYMEMORY_EMAIL=
TRANSLATION_TIMEOUT_SECONDS=60
```

MyMemory 单次请求最多 500 字节，应用会自动拆分较长文本。免密使用受公共额度限制，不适合敏感文本或高频生产流量。若使用其他 LibreTranslate 兼容端点，改为相应地址：

```dotenv
TRANSLATION_PROVIDER=libretranslate
LIBRETRANSLATE_URL=https://your-libretranslate.example
LIBRETRANSLATE_API_KEY=
TRANSLATION_TIMEOUT_SECONDS=60
```

本地启动时服务端会自动读取项目根目录的 `.env`。服务端只向所选端点发送用户点击“开始翻译”后的文本，不在日志中记录原文。若提供方为空，API 返回明确的 `provider_unavailable`，查词、历史和收藏不受影响。

## 完整词典数据

数据清单位于 `data/sources.lock.json`，固定了上游 Git 提交和每个文件的 Git blob SHA。运行：

```powershell
python scripts/init_data.py --mode full
```

它会执行以下流程：

1. 下载并校验 ECDICT，创建中英释义、词形、词根和中文反向索引。
2. 下载 Open English WordNet 2024，按词义合并近义、反义和派生关系。
3. 下载 OpenEtymology 公共 EPUB，仅提取明确标注的词源和双语例句；无法识别的内容会跳过，不会推断或编造。

下载缓存写入 `data/downloads/`，生成数据库写入 `data/runtime/dictionary.sqlite3`，两者均被 Git 忽略。再次运行会复用校验通过的文件。

## Docker

本机安装 Docker 后，可直接构建并启动 fixture 版本：

```bash
docker compose up --build
```

打开 <http://localhost:8000>。首次启动若数据卷中没有数据库，应用会自动从 fixture 创建。

若要在容器中构建完整词库：

```bash
docker compose --profile tools run --rm data-init
docker compose up --build
```

完整数据初始化需要联网并会下载较大的词典文件。

## API

### `POST /api/v1/translate`

```json
{
  "text": "银行",
  "source": "auto",
  "target": "en"
}
```

若译文是可识别的单个英文词，响应中的 `dictionaryTerm` 会关联到词典详情。

### `GET /api/v1/words/{term}`

支持直接查询词条或词形，例如 `/api/v1/words/went` 会返回 `go`，同时保留查询词提示。

### `GET /api/v1/suggestions?q=银行&lang=zh`

中文查询返回按精确匹配和词频排序的英文候选；`lang=en` 提供英文前缀建议。

### `GET /api/v1/health`

分别报告词典与翻译服务是否就绪。

## 测试

项目当前覆盖后端/API、前端组件与存储、生产构建以及 Chromium 桌面/移动端流程。完整的 50 项验证结果和已知限制见 [`TEST_REPORT.md`](TEST_REPORT.md)。

```powershell
python -m pytest
pnpm --dir web test
pnpm --dir web build
pnpm --dir web test:e2e
```

端到端测试会模拟翻译 API，因此不需要真实的 LibreTranslate 服务。

## 许可与隐私

应用代码采用 [MIT](LICENSE)。ECDICT、Open English WordNet、OpenEtymology 数据保持各自许可证；详细署名与 ShareAlike 边界见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

应用没有账号系统。查询历史和收藏保存在浏览器 `localStorage`，用户可分别清除。服务端不持久化查询文本，但翻译原文会发送到你在 `.env` 中选择的在线服务；敏感文本应使用自托管提供方。
