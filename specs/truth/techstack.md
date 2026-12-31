# Tech Stack: Next is you

「決策」欄寫 `docs/adr/` 的編號，沒有 ADR 的寫「既有系統」。套件的精確版本以 `uv.lock`、`package-lock.json` 為準。

## 架構概覽

- **形態**：Cloudflare Workers 上的網頁服務。主 Worker (`src/worker.py`) 同源提供 API、LINE Login 與靜態頁面；另一個讀取 Worker (`src/reader_worker.py`) 沒有公開路由，只負責分步讀取大型門診表（ADR 0008）
- **資料流**：Durable Object `SystemSendGate` 的 alarm 定時讀取醫院頁面、判斷要不要發進度通知，再經 LINE 官方帳號傳給家人；Cron 只補回遺失的 alarm（ADR 0005）。設定者在瀏覽器經主 Worker 讀寫 D1（既有系統）

## 前端

| 項目 | 技術 | 用途 | 決策 |
|------|------|------|------|
| 語言 | TypeScript（`typescript`）、附 `.d.ts` 的 JavaScript | 設定者頁面與家人同意頁的邏輯 | 既有系統 |
| 畫面 | 原生 DOM API、手寫 CSS，沒有前端框架與執行期 npm 依賴 | 畫面渲染、互動與樣式 | 既有系統 |
| 建置 | Vite（`vite`） | 把兩個頁面打包到 `dist/`，並提供開發伺服器 | 既有系統 |

## 後端

| 項目 | 技術 | 用途 | 決策 |
|------|------|------|------|
| 執行平台 | Cloudflare Workers（Python Workers、Pyodide） | 執行主 Worker 與讀取 Worker | 既有系統 |
| 語言 | Python 3.13 以上 | | 既有系統 |
| HTTP 層 | `fastapi`（限 0.142.0 之前的版本），經 `workers.asgi` 接上 Worker | 提供 API、登入路由與頁面 | 既有系統 |
| 發送閘門與排程 | Durable Object `SystemSendGate`、Durable Object alarm | 執行排程、逐則發送 LINE 訊息、控制 LINE 通知暫停發送 | 0005、0007 |
| 排程補救 | Cloudflare Cron Triggers（每 5 分鐘） | 補回遺失的 alarm | 0005 |
| 門診表讀取 | Durable Object `ClinicScheduleReader`，放在獨立的讀取 Worker | 每個科別頁面一個物件，分步讀取並保存門診表 | 0008 |
| 醫院清單 | 程式內的 `hospital_registry.py` | 決定支援哪些醫院與科別 | 0002 |
| 看診進度模型 | 自寫的醫院中立進度模型 | 每家醫院的讀取器回報相同結構，共用一套進度通知規則 | 0003 |
| HTML 解析 | 標準函式庫 `html.parser`、自寫的分段掃描 | 解析醫院頁面 | 既有系統 |
| 登入狀態與 CSRF | 標準函式庫 `hmac`、`hashlib`、`secrets` 與 `__Host-` cookie | 簽章登入 cookie、擋下跨站請求 | 既有系統 |
| 時區 | `tzdata`、標準函式庫 `zoneinfo` | 計算台北時間 | 既有系統 |
| JavaScript 互通 | `js`、`pyodide.ffi` | 對外 `fetch`、串流讀取與計時器 | 既有系統 |
| 本機伺服器 | `uvicorn`、`python-dotenv` | 沒有 Cloudflare 綁定時在本機啟動 | 既有系統 |

## 資料庫與儲存

| 項目 | 技術 | 用途 | 決策 |
|------|------|------|------|
| 資料庫 | Cloudflare D1（SQLite） | 存叫號追蹤、通知對象、邀請與發送紀錄 | 既有系統 |
| 資料存取 | 手寫 SQL，不用 ORM | | 既有系統 |
| 資料表版本 | `migrations/*.sql`、`wrangler d1 migrations` | 只往前套用資料表的改動 | 既有系統 |
| 閘門儲存 | Durable Object storage | 存 LINE 通知暫停發送、暫停讀取與當日讀取狀態 | 0007 |
| 門診表儲存 | Durable Object 的 SQLite | 存門診表頁面、掃描進度與複查次數 | 0008 |
| 靜態檔案 | Workers Static Assets | 提供 `dist/` 的前端檔案 | 既有系統 |
| 還原 | D1 Time Travel | 把 D1 還原到過去的時間點 | 既有系統 |

## 外部服務與整合

| 項目 | 技術 | 用途 | 決策 |
|------|------|------|------|
| 登入 | LINE Login v2.1（OAuth 2.0、OpenID Connect） | 設定者與受邀家人登入，並查詢是不是官方帳號好友 | 既有系統 |
| 發送訊息 | LINE Messaging API | 推播進度通知與其他 LINE 通知、查詢官方帳號與本月額度 | 既有系統 |
| 看診進度來源 | 臺大醫院網路掛號的公開網頁 | 讀取門診表、看診燈號與詳細頁 | 0003 |
| 醫院官方連結 | 新光醫院網路掛號 | 只提供連結，系統不讀取 | 0002 |

## 測試與品質

| 項目 | 技術 | 用途 | 決策 |
|------|------|------|------|
| 後端行為測試 | `behave` | 執行 `specs/truth/features/backend/` 的 `.feature` | 既有系統 |
| 前端行為測試 | `playwright-bdd`、`@playwright/test`（與 Python 的 `playwright` 相同版本） | 執行 `specs/truth/features/frontend/` 的 `.feature` | 既有系統 |
| 後端與整合測試 | `pytest`、`pytest-asyncio`、`httpx` | | 既有系統 |
| 測試分組 | `pytest-split` | CI 平均分組、平行執行 | 既有系統 |
| 瀏覽器測試 | `playwright`（Chromium） | 操作流程測試與 PR 截圖 | 既有系統 |
| 前端測試 | Node.js 內建 `node:test` | | 既有系統 |
| 本機完整服務 | `wrangler dev`（workerd、Miniflare） | 用真的 Worker、D1 與 Durable Object 執行測試與演練 | 既有系統 |
| 資料庫替身 | 標準函式庫 `sqlite3` | 測試時取代 D1 | 既有系統 |
| 醫院頁面樣本 | 臺大醫院公開頁面的實際擷取檔 | 重播讀取器的測試 | 0006 |
| 設定檔測試 | `pyyaml` | 測試時讀取 GitHub workflow | 既有系統 |
| Lint 與格式 | `ruff`、`actionlint`、`shellcheck` | 檢查 Python、GitHub workflow 與 shell 腳本 | 既有系統 |
| 型別檢查 | `pyright`、`tsc`、`@types/node` | | 既有系統 |

## 部署與維運

| 項目 | 技術 | 用途 | 決策 |
|------|------|------|------|
| Python 套件管理 | `uv` | | 既有系統 |
| 前端套件管理 | Node.js、`npm` | 安裝前端依賴，也是所有開發指令的入口 | 既有系統 |
| 部署工具 | `wrangler`、`workers-py`（提供 `pywrangler`）、`workers-runtime-sdk` | 部署 Worker、套用資料表改動、設定 secrets | 既有系統 |
| CI 與部署流程 | GitHub Actions | 執行檢查、部署 staging、手動部署 production、檢查用量 | 0001 |
| 環境 | staging 與 production 各有自己的主 Worker、讀取 Worker 與 D1 | `main` 通過檢查後部署 staging；production 由服務負責人指定版本部署 | 0001、0008 |
| 版本管理 | Release Please、Conventional Commits | 產生版本號與變更紀錄 | 0001 |
| 依賴更新 | Dependabot | 更新 GitHub Actions 的固定版本 | 既有系統 |
| 執行紀錄 | Workers Logs | 記錄排程、醫院讀取與錯誤 | 既有系統 |
| 用量監控 | Cloudflare GraphQL Analytics API | 每小時預估當日用量，超過門檻就讓檢查失敗 | 既有系統 |
