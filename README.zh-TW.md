# Next is you

> 盯著醫院看診進度頁，在號碼快到時發一則 LINE 提醒給你。

[English](README.md) · [繁體中文](README.zh-TW.md)

## 這是什麼

去台灣各家大醫院看診，光是等自己的號碼被叫到，常常就要耗上好幾個小時。家中一位成員在候診區守著進度，其他人則待在別處，希望能剛好趕到。看診號碼燈牌有自己的節奏，想真正知道何時該出門，誠實的辦法只有一條：自己手動一直重新整理進度頁。這個痛點最先在台大醫院眼科出現，但只要是會公告看診進度頁的大醫院，情境都差不多。

Next is you 就是替你做這件事的小工具。擁有者在瀏覽器開啟固定網址，把當天的門診資訊建成草稿（醫院、科別、診間、醫師、時段），按下 Start。接著一個 Cloudflare Worker 會依排程讀取公開的看診進度頁，比對該門診的那張卡片，當目前叫號接近時，發一則 LINE 訊息給擁有者所邀請的收件人。

這是給一個家庭與他們所邀請的人使用的工具，不是公開服務。在擁有者本人透過 Issue #22 的手機實測明確授權真實發送之前，所有環境下的提醒都處於保留狀態。

如果你是第一次看到這個 repository，想知道能不能自己架一份：可以，這是支援的路徑。前置條件與範圍請跳到[想自架的其他家庭](#想自架的其他家庭)，本地設定流程請接著看[開發者](#開發者)。

## 現況

以下是今日誠實的現況。權威來源是 GitHub 上的 issue tracker。以上任何一項都不代表已經有一則真實的病患提醒被送出。

**已完成**

- [x] 私人 HTTPS 服務已部署、提醒保留中，僅為保留態 bootstrap - [#18](https://github.com/KLTsai/next-is-you/issues/18)
- [x] 看診比對改用科別 + 醫師 + 診間作為身分，並以來源本身的首筆/轉空白讀取結果界定監看範圍，取代原本寫死的時段時鐘窗 - [#34](https://github.com/KLTsai/next-is-you/issues/34)
- [x] 連動式提醒建立 UI：選好醫院、科別與日期後，依即時門診名單帶出醫師/診間下拉選單（時段自動推算），沒有名單可用時會退回手動輸入並附上送出前驗證 - [#47](https://github.com/KLTsai/next-is-you/issues/47)。合成醫院的退回路徑已在瀏覽器中驗證：「只公布目前號碼」這一半（[#104](https://github.com/KLTsai/next-is-you/issues/104)），以及「不支援的醫院」狀態與門診表讀取失敗後退回手動輸入（[#116](https://github.com/KLTsai/next-is-you/issues/116)）。表單邏輯已有前端單元測試（[#115](https://github.com/KLTsai/next-is-you/issues/115)）。已知落差：診間組合檢查只在有名單可用時才會跑（手動輸入模式下送出前仍會檢查看診日期是否已過，但診間檢查交由後端 Start 驗證，這是刻意的設計）。
- [x] 送出前擋掉三類設定錯誤，進入監看前就擋下：看診日期已過、所選醫師當日沒看診、科別/醫師/診間組合與院方公告對不上。14 天內的未來日期以 NTUH 的全科排班表預先驗證；超過 14 天的草稿先保留，院方公布該日門診表後由每日 sweep 自動補驗 - [#58](https://github.com/KLTsai/next-is-you/issues/58)
- [x] 可替換的醫院 adapter 後端邊界（`HospitalReader` 介面、醫院註冊表、能力描述）與新增醫院的文件指南（[docs/ADDING-A-HOSPITAL.md](docs/ADDING-A-HOSPITAL.md)） - [#45](https://github.com/KLTsai/next-is-you/issues/45)。介面、註冊表、指南、各醫院 reader 內的門診表規則與診間比對、只公布目前號碼的醫院的 Start 流程，以及不指名任何醫院的設定頁與資料庫已經完成，並有測試掃描前端原始碼，確認沒有任何已註冊醫院的 id 或顯示名稱。註冊表 contract test 也已就位。此 issue 已關閉，所有驗收項目皆已附證據勾選。證據只有 fixture 與本機自動化測試；NTUH 的實機行為仍歸 [#20](https://github.com/KLTsai/next-is-you/issues/20)。

**進行中**

- [ ] 讓 Staging、再讓 Production 上線：[docs/PRE-LIVE-CHECKLIST.md](docs/PRE-LIVE-CHECKLIST.md) 中的各項關卡 - [#129](https://github.com/KLTsai/next-is-you/issues/129)
- [ ] 擁有者本人手機實測（首次真實提醒）。同時承接已關閉的 [#19](https://github.com/KLTsai/next-is-you/issues/19)（用自己的 LINE 帳號走完整流程）與 [#20](https://github.com/KLTsai/next-is-you/issues/20)（第一次真實讀取並與診間比對）所留下的實機驗證，並取代 [#21](https://github.com/KLTsai/next-is-you/issues/21) - [#22](https://github.com/KLTsai/next-is-you/issues/22)

**未來方向**（規劃中，尚未承諾）

- [ ] 支援台大總院區眼科之外的其他醫院與科別。結構面的盤點（科別、醫師、診間、URL 格式）可用瀏覽或檢索方式自動化；但每新增一間醫院，仍需現場親自驗證一次，比對公開頁面上的目前叫號與診間實體燈號是否一致，並由人工確認含糊的欄位語意，以及該醫院對相關術語的使用方式。
- [ ] 以主流業界 web framework（例如 React、Vue、Svelte 或同等級框架）重新設計前端 UI/UX。目前前端照現況提供使用，尚未選定框架。
- [ ] 版本庫治理加固：CodeQL 掃描、分支保護、issue/PR 範本、CODEOWNERS，以及 SECURITY.md。這項工作尚未開始；設計仍待思考完整，目前沒有日期或實作承諾。這與部署流程是兩件事，部署流程已經就位（包含固定版本的 actions 與 Dependabot 更新），見 [docs/CI-CD.md](docs/CI-CD.md)。

此現況區段是本文件中唯一描述「今日可用」與「仍在建置」差異的地方；任何仍受未結 issue 把關的功能，不會在本文件其他段落被誇張宣稱。

## 運作方式

```mermaid
flowchart TD
    A[Owner's browser] --> B[Create draft:<br/>hospital, room,<br/>doctor, session]
    B --> C[Worker stores<br/>reminder in D1]
    C --> D[One-minute<br/>cron tick]
    D --> E[NTUH reader<br/>fetches public<br/>queue page]
    E --> F[Match clinic row]
    F --> G{Send-gate<br/>held}
    G -->|when authorized| H[LINE message<br/>when called number<br/>is close]
```

Reader 只會保留它實際比對到的欄位（診間、醫師、clinic type、目前叫號）給擁有者草稿指定的那一間門診，不會留存原始 response body。Send-gate 是依環境獨立的保留開關：在 Issue #22 實測明確翻轉它之前，除了發送中斷時給 captain 的那一則警示之外，任何環境都不會真的發出 LINE 訊息，這是刻意的設計。

### 通知規則

以下是在 [Issue #22 實測](https://github.com/KLTsai/next-is-you/issues/22)授權真實啟用後，設計上採行的規則。今日服務不會真的讀取醫院叫號頁，也不會真的發送 LINE 提醒；以下規則描述的是啟用後的預期行為。權威細節請見 [docs/NTUH-READER.md](docs/NTUH-READER.md) 與 [docs/HTTPS-SERVICE.md](docs/HTTPS-SERVICE.md)。

- **抓取節奏。** 每分鐘的排程 tick 只是給 reader 一次讀取的機會；每一間門診最多每 2 分鐘讀取一次（NTUH reader 指南的節奏）。觀測在 2 分鐘內視為夠新。暫時性失敗依 1、2、4 分鐘重試；伺服器回傳的 `Retry-After` 會遵守，上限 10 分鐘。
- **僅在看診當天讀取。** 讀取規則見 [docs/NTUH-READER.md](docs/NTUH-READER.md)。名單上沒有的門診不會發進度提醒。診間叫號後，詳細頁 60 分鐘沒有任何變化即視為看診結束，不發訊息（見 [docs/END-REASONS.md](docs/END-REASONS.md)）。看診日台北時間 23:59 之後，這筆追蹤即結束，不再通知。
- **已報到的提醒（[#136](https://github.com/KLTsai/next-is-you/issues/136)）。** 「前面的人」是名單上號碼比擁有者小、狀態為已報到或看診中的號碼。已報到的號碼會收到：(c) 診間開始叫號後第一次讀到已報到時、(d) 前面剩 8 人以下時、(e) 前面剩 5 人以下，或號碼列在預計叫號時。目前叫號本身不觸發任何提醒；沒有列出號碼的頁面不發訊息（不會當成前面 0 人）；叫號後頁面空白、或已報到的號碼正在看診時，也不發訊息。
- **未報到的提醒（[#166](https://github.com/KLTsai/next-is-you/issues/166)）。** 在依號碼看診的門診，未報到或初診的號碼：(a) 本節已叫最大號比它小 1 到 10 號時提醒一次；(b) 已叫最大號超過它時再提醒一次；若一次讀取就跳過該號碼，只送 (b)。上一次讀到未報到或初診、這次讀到看診中，會送一則「看診中」訊息，以 (b) 記錄，所以每位收件人兩者最多收到一則；先前沒有讀到過，或已經報到過，則不發。叫號也可能落在兩次讀取之間（[#487](https://github.com/KLTsai/next-is-you/issues/487)）：頁面把未報到或初診的號碼標為本節已叫最大號，但燈號是別的號碼或空白、預計叫號也沒有它時，會告訴家人一次「可能已經叫過，或正要叫到」。這則同樣以 (b) 記錄，三者最多收到一則，也不會改變已叫最大號。
- **依報到順序看診的門診。** 尚未報到時收到一次「請盡早到診間報到」，訊息不帶號碼。只要某次讀取顯示過已報到或看診中，之後就不會再發這則（[#454](https://github.com/KLTsai/next-is-you/issues/454)）。
- **號碼從名單消失（[#169](https://github.com/KLTsai/next-is-you/issues/169)）。** 原本列在名單上的號碼連續兩次讀取都不在名單上時，追蹤結束，尚未收到「快輪到了」的收件人會收到最後一則訊息（時機與內容見 [docs/END-REASONS.md](docs/END-REASONS.md)）。
- **每種提醒只發一次，先發最急的。** 每位收件人在第一次跨過門檻時收到該提醒，號碼之後再變動也不會重發。例外是因院方確認不符、看診退回草稿而取消的提醒：草稿修正並重新開始後，同一種提醒會為修正後的診間重新發送。同一次讀取有多則到期時，只送最急的一則，其餘視為已送。每則訊息以門診開頭並註明看診號碼，但依報到順序門診的「請盡早到診間報到」不帶號碼。只有讀取結果有已叫最大號時才會寫出它；依報到順序門診的已報到提醒改寫目前的報到順序。
- **單次看診上限。** 每位收件人每一次看診最多 8 則提醒（`REMINDER_CAP = 8`）；略過的提醒、以及從未向 LINE 送出就取消的提醒不計入。
- **去重與 retry identity。** 每則提醒在向 LINE 送出前，就以固定的 retry identity 持久化，同一事件不會被接受兩次，服務重啟後也不變。
- **LINE 傳送問題（[#137](https://github.com/KLTsai/next-is-you/issues/137)）。** LINE 結果一直不明的訊息最多嘗試 5 次，每次約隔一分鐘；之後追蹤卡片會顯示「LINE 通知可能沒有送到」和收件人稱呼。設定者按「知道了」即可清除；追蹤結束時也會清除，但最後一則訊息的提示除外。LINE 每月訊息額度用完時不再重試，卡片顯示「本月 LINE 訊息額度已用完」，直到之後有訊息送達，或台北時間換月。這兩種提示都不會以 LINE 訊息發送。
- **給設定者的 LINE 通知（[#527](https://github.com/KLTsai/next-is-you/issues/527)）。** 追蹤卡片出現需要處理的原因（不含上面兩種傳送問題），或進行中追蹤的「來源狀態」顯示找不到此診、由代診醫師看診（[#544](https://github.com/KLTsai/next-is-you/issues/544)）時，每位收得到 LINE 的設定者各收到一則通知，不論是否在這筆追蹤的通知對象內；同一筆追蹤的同一原因只通知一次，也不計入 8 則上限。台北時間 22:00 到 07:30 之間發現的原因等到 07:30 才發，看診當天讀院方資料發現的除外。原因在發出前已消失或設定者已修正時取消。LINE 每月訊息額度用完或暫停發送期間不建立通知。為了不超過單次執行的查詢量，通知一次最多發 3 則（同時有家人訊息時合計 2 則），其餘下一次再發。
- **最後通知與 LINE 額度（[#528](https://github.com/KLTsai/next-is-you/issues/528)）。** 需要設定者處理的原因（停診、這天沒有此診、醫師改診、待選門診、找不到此診、有多個門診符合）還沒解決時，再發一則「還沒處理」通知：時間是前一天台北 20:00 或公告開診時間前 60 分鐘，取第一則發出時還沒到的較早者；第一則距離該時間不到 2 小時就不發，開診後也不發。同一原因最多這兩則。找不到此診或有多個門診符合最早在開診前 60 分鐘才會發現，所以只有第一則。建立通知前會讀 LINE 本月剩餘則數：不到 30 則或讀取失敗時，第一則只顯示在網頁，最後通知照發；剩 0 則時都不建立。最後通知不受夜間保留影響；若第一則還在夜間保留中而最後通知時間已到，就直接發最後通知，之後不再發第一則。
- **看診當天醫師換診間（[#545](https://github.com/KLTsai/next-is-you/issues/545)）。** 進行中的追蹤在看診當天、同一時段發現醫師改到另一個診間時（看診日門診表檢查或當天看診名單），追蹤退回草稿、尚未送出的提醒取消，每位收件人收到一次寫明新診間的訊息。看診名單要同時符合以下條件才算換診間：原診卡片消失、醫師全名只出現在同時段的另一張卡片、該卡片不是代診、名字不是職稱（總醫師、主治醫師、住院醫師）。這則訊息計入 8 則上限。看診當天按「開始」時，同樣條件下會告知新診間。

### 已知的限制

本服務是方便用的提醒工具，不是安全關鍵系統。診間現場的實體叫號燈才是權威依據。真的仰賴服務之前，請先讀過下面這些邊界。

- **同一時間只能追蹤一筆看診。** 有一筆追蹤正在監看（或停止中）時，對另一份草稿按 Start 會被拒絕，並附上進行中那一筆的連結。請先停止進行中的追蹤，再按一次 Start。這是為了讓每次排程 tick 維持在 Cloudflare 免費方案的 CPU 上限內；要同時追蹤多筆，得先把 tick 依看診拆開（ADR 0005）。
- **醫院網頁隨時可能改版。** NTUH 可以在不預告的情況下調整叫號頁的版面；在擁有者調整 reader 前，服務可能無法取得可用資料。服務不會特別辨識版面改動；該診次的公告開診時間已過、或診間已開始叫號時，連續三次讀取失敗會送出一般性的「讀不到進度通知」。
- **不適合用於緊急或安全關鍵的提醒。** 家中或電信網路中斷、Cloudflare 事故、Worker 停擺等情況全部都是靜默失敗，LINE 服務故障則只會顯示在設定者的網頁上。發送停止時，沒有另一條路可以示警。
- **已被叫過的號碼仍可能收到最後一則提醒。** 若某節門診比平常提早結束，服務可能還會為一個其實已經過號的號碼送出最後一則提醒。
- **無法針對不同收件人做個別調整。** 家庭中的每位收件人都會收到同樣的訊息。沒有個別時段視窗、沒有勿擾時間、也沒有收件人之間的優先順序。
- **診間實體叫號燈才是權威依據。** 醫院網頁的叫號值可能比診間現場慢數分鐘。請提早到達，以診間現場顯示為準；專案的 reader 文件已記錄 NTUH 自身說明實體叫號才是權威來源（見 [docs/NTUH-READER.md](docs/NTUH-READER.md)）。
- **提醒是「可以動身」的訊號，不代表號碼已經被叫到。** 這則提醒存在的目的，就是讓家人不必一直重刷網頁或盯著手機；它表示公告叫號已經靠近擁有者的號碼，是時候動身前往診間。抵達後，診間現場的叫號顯示會告訴你此刻叫到幾號，走進門診時自然地看一眼就好。

## 擁有者的日常使用

日常使用只需要瀏覽器。擁有者的穩定來源網址是一個固定的 `workers.dev` URL，於首次部署時私下記錄。若 Cloudflare 帳號的 `workers.dev` subdomain 變更，這個網址會跟著變，而這已經發生過一次；請以 `PROD_WORKER_URL` 這個 repository variable 為準重新加書籤，不要沿用更早的舊書籤。

1. 用任何瀏覽器開啟那個穩定網址。
2. 為當天的門診建立草稿。
3. 按下 **Start**。
4. 關掉瀏覽器。待授權啟用真實服務後，服務會依每分鐘排程繼續盯著進度頁。

如果擁有者也用同一個 LINE 帳號以家人身分加入過，不帶邀請連結再次使用 LINE 登入，就會回到設定者畫面。

目前按下 Start 不會啟動讀取真實醫院叫號進度，也不會發送真實 LINE 提醒；兩者都仍待 [Issue #22 手機實測](https://github.com/KLTsai/next-is-you/issues/22) 授權。上方流程描述的是授權啟用真實服務後的預期行為。

停止或保留：

- **停止一筆追蹤**：在 UI 中打開進行中的叫號追蹤，按下 **停止追蹤**，再按 **確定停止**。已在送出途中的通知可能會先完成，才確認停止。詳見 [HTTPS 服務文件的停止與復原段落](docs/HTTPS-SERVICE.md#stop-failure-recovery-and-rollback)。
- **暫停整個服務的發送**（當系統出現異常時）：captain 登入後，透過已授權的狀態 API 設定 LINE 通知暫停發送（send interruption）。對應的 console 片段在 [HTTPS 服務的停止與復原段落](docs/HTTPS-SERVICE.md#stop-failure-recovery-and-rollback)；暫停狀態會跨 Worker 重啟保留，且必須在任何還原或程式碼 rollback 之前先設定。
- **部署 rollback**：由 captain 以較早的版本號執行 **Promote**，程序見 [CI/CD 指南的 rollback 段落](docs/CI-CD.md#rollback)。Rollback 只還原程式碼。若 Promote 本身無法使用，再退回 [stop, failure recovery and rollback 段落](docs/HTTPS-SERVICE.md#stop-failure-recovery-and-rollback)中原生的 Wrangler 程序。兩者都只能 rollback 到與目前 schema 及已保留的 SQLite class 相容的版本；rollback 不會逆轉 D1 migration，本 README 刻意不重述完整命令。

首次部署（secrets、Login channel 註冊、resource 準備）屬於另一個擁有者設定流程，詳見 [docs/HTTPS-SERVICE.md](docs/HTTPS-SERVICE.md)。

## 想自架的其他家庭

自架是條真實可走的路，但有真實的前置條件，也有真實的範圍限制。

前置條件：

- 一個 Cloudflare 帳號，可用 Workers、D1 與 SQLite Durable Objects（保留態 bootstrap 以 Free 方案為目標；相關配額詳見 [HTTPS 服務文件中的 Free 方案配額表](docs/HTTPS-SERVICE.md#free-plan-and-origin-decision)）。
- 一個 LINE Developers 帳號，於同一個 provider 底下擁有一個 Login channel 與一個 Messaging channel；擁有者的 LINE subject（一個穩定識別碼，不是顯示名稱）必須私下提供。
- 你自己 fork 的這個 repository。

範圍限制：目前本專案唯一支援的醫院來源是台大醫院總院區眼科，可讀取所填當日的任一時段，比對官方公開看診進度頁上的門診卡片。正式環境仍待 Issue #22 手機實測授權後才會讀取。確切支援範圍與已知落差見 [docs/NTUH-READER.md](docs/NTUH-READER.md)。新增一間醫院屬於預期中的後續工作：結構面的盤點（科別、醫師、診間、URL 格式）可用瀏覽或檢索方式自動化，但每新增一間醫院，仍需現場親自驗證一次，比對公開頁面上的目前叫號與診間實體燈號是否一致，並由人工確認含糊的欄位語意，以及該醫院對相關術語的使用方式。

完整的擁有者設定流程（本地驗證、Wrangler login、建立 D1、apply migrations、部署、LINE callback 註冊、驗收），請依序照 [docs/HTTPS-SERVICE.md](docs/HTTPS-SERVICE.md) 執行。

## 開發者

一次安裝 locked 相依：

```sh
npm ci
uv sync --group dev --locked
```

`npm run lint` 也會對 `.github/workflows/` 執行 [actionlint](https://github.com/rhysd/actionlint)（`npm run lint:workflows`）。npm 與 uv 都不提供它，請依 [README.md 的安裝說明](README.md#for-developers) 安裝 CI 釘選版本的 actionlint 與 shellcheck。

本地入口：

- **完整本地服務 rehearsal：** 執行 `npm run dev:rehearsal`，開啟 <http://127.0.0.1:8787>。使用真實的本地 D1 與 SQLite Durable Object bindings、synthetic login、fake providers，不需要憑證。首次的 synthetic setup、建立草稿、Start/Stop、fake 發送、重複 tick 與重啟歷程，請依 [complete rehearsal guide](docs/LOCAL-REHEARSAL.md) 走過一遍。
- **輕量 shell smoke：** 執行 `npm run dev:local`，開啟 <http://127.0.0.1:8787>。只建置 UI 並在 loopback 上跑 Python ASGI app，沒有 Cloudflare bindings。使用空白範本時，`curl -i http://127.0.0.1:8787/auth/line` 回 `503`。不會驗證資料庫功能或提醒發送。

檢查（先執行一次 `uv run playwright install chromium` 安裝 Chromium）：

| 命令 | 執行內容 | 時機 |
| --- | --- | --- |
| `npm test` | 不含 `browser` 測試的 pytest，接著 `npm run test:ui` | 編輯時的快速迴圈 |
| `npm run test:all` | 完整 pytest，包含瀏覽器測試 | push 改動 UI 或 Worker 行為之前 |
| `npm run bdd` | `specs/truth/features/` 的 Example：後端用 behave，前端用 playwright-bdd | 改了 `.feature`、它的步驟，或它涵蓋的行為之後 |
| `npm run check` | 依序跑所有 CI gate：`lint`、`typecheck`、`test:ui`、`build`、`check:migrations`、`check:diff`、`test:all`、`bdd` | push 之前；這裡全綠代表 CI gate 應該也會全綠 |

每個 gate 也有自己的 script（`npm run lint`、`npm run typecheck` 等）。`tests/conftest.py` 會替每個驅動 Chromium 或啟動本地 Worker 的模組內所有測試加上 `browser` marker；`uv run pytest -m browser` 只跑這些。`check:diff` 對 `origin/main` 之後的 commit 執行 `scripts/check_ci_diff.sh`，並對未提交的修改執行 `git diff --check`。

這些是 fixture/mock 與本地自動化證據；不會連到真實醫院或 LINE、不會部署、也不證明手機端送達。請見 [CI workflow](.github/workflows/ci.yml)：每次 pull request push 或 push 到 `main` 都只有一次 run，內含七個具名 gate（格式與 lint、型別檢查、前端測試、build、migration 檢查、後端與瀏覽器測試、diff hygiene）以及每個 gate 結果的摘要；在 `main` 上，Release Please 在這些 gate 之後執行。推送 tag 不會觸發任何 run。[docs/CI-CD.md](docs/CI-CD.md#one-change-one-run) 有完整說明。

交付流程依 [docs/CI-CD.md](docs/CI-CD.md)：push 到 `main` 且全部 gate 通過後，staging 會自動部署；合併 release PR 會讓該 commit 成為帶有 `vX.Y.Z` tag 的版本；captain 以版本號執行 **Promote**，將它部署到 production 並發布其 Release。僅文件的 push 不會動到 staging，把 repository variable `STAGING_DEPLOY_PAUSED` 設為 `true` 可暫停自動部署 staging。只有 captain 會合併 release PR 與執行 Promote。

想知道交付現況，執行 `npm run status`（需要已登入的 `gh` 與 `uv`；唯讀）。它會印出 `main` 上的 commit 與其檢查是否通過、staging 目前顯示的 commit 與是否等於 `main`、production 的版本（最新一次成功的 Promote run 所部署的版本，所以 rollback 後也正確）、下一個提議版本與其 release PR 和變更數量、已打 tag 但尚未成為 Release 的版本，以及剛好一個下一步。若有任何事實讀不到，它會在 stderr 指名該事實並以非零狀態結束，不會印出看似完整的部分報告。規則寫在 `scripts/delivery_state.py`，是針對事實快照的純函式，由 `tests/test_delivery_state.py` 以錄製的快照在上面的 pytest gate 中測試。同一個模組也包含 promote guard：`uv run python scripts/delivery_state.py guard <version>` 會印出 `Accepted` 或一個拒絕原因與排除它的動作，Promote workflow 執行的正是這條命令。

相關文件：

- [完整 rehearsal 指南](docs/LOCAL-REHEARSAL.md)
- [NTUH reader 指南](docs/NTUH-READER.md)
- [Pre-live checklist](docs/PRE-LIVE-CHECKLIST.md)
- [本地手動 checklist](docs/NIY-020-LOCAL-MANUAL-CHECKLIST.md)
- [HTTPS 服務準備](docs/HTTPS-SERVICE.md)
- [CI、staging、Promote 與發布流程](docs/CI-CD.md)
- [已部署環境的 secrets 清冊](docs/SECRETS.md)
- [Research 索引](research/README.md)，包含 [NIY-021 findings summary](research/NIY-021-findings-summary.md)
- [Issue-tracker 慣例](docs/agents/issue-tracker.md)；歷史紀錄見[封存目錄](docs/archive/tickets/README.md)

目前的工作追蹤在 [GitHub Issues](https://github.com/KLTsai/next-is-you/issues)。

## Worktrees

每個 session（agent、終端機或 treehouse）都在自己的 git worktree 裡工作，不要用別的 session 正在用的 checkout。新的 worktree 只有被 git 追蹤的檔案：沒有 `node_modules/`、`.venv/` 與 `dist/`。執行任何檢查前先 bootstrap 一次：

```sh
npm ci && uv sync --group dev --locked && npm run build
```

開發用的 skill 不在這個 repo 裡。Agent 的 session 還要連結到主 checkout 的那一份：

```sh
ln -s "$(git worktree list --porcelain | sed -n '1s/^worktree //p')/.claude/skills" .claude/skills
```

- `package-lock.json` 或 `uv.lock` 有變動時，重跑 `npm ci` 或 `uv sync --group dev --locked`。
- `npm run dev:local`、`npm run dev:rehearsal` 與瀏覽器測試會自己建置 UI。改了 `frontend/` 之後若用其他方式提供 `dist/`（例如直接跑 `pywrangler dev` 或 Python app），要重跑 `npm run build`。
- 沒有 `node_modules/` 時，`npm run typecheck` 找不到 `tsc`，每個需要建置 UI 的瀏覽器測試會立刻以 "This worktree is not bootstrapped" 失敗。
- `pywrangler` 執行的是 `package.json` 鎖定版本的 `wrangler`。`node_modules/` 裡沒有它時，`npx` 會改下載最新版。
- 位在主 checkout 裡面的 worktree（例如 `.claude/worktrees/`）會默默用到主 checkout 的 `node_modules/`，不一定符合它自己的 lockfile；這種 worktree 也要 bootstrap。

## 範圍與非目標

Next is you 是一個私人家庭工具。它不會：

- 變成公開 SaaS 或支援多租戶 onboarding。
- 計算 ETA、預測下一號、或從鄰列推論叫號。
- 加入付費方案功能、依賴外部服務的 status badge、或行銷頁面。

在擁有者本人的手機實測（[Issue #22](https://github.com/KLTsai/next-is-you/issues/22)）明確授權真實提醒之前，所有環境下的提醒發送都處於保留狀態。

## 免責聲明與來源讀取

Next is you 不是任何醫院的官方服務，與任何醫院也沒有關係。它是私人、非營利的家庭工具，不收費，也不開放給大眾使用。它不保證讀到的內容正確或即時：一切以院方網頁與診間現場燈號為準，提醒也不代表號碼已經被叫到。

讀取醫院網頁時遵守以下規則：

- 只讀任何訪客都能開啟的頁面，頻率很低，而且只讀草稿指定的那一個診。
- 絕不繞過登入、驗證碼、同意按鈕、身分驗證或封鎖，並以真實身分連線，不偽裝用戶端。
- 不保存原始回應、不轉載任何內容，並附上院方官方網頁連結。
- 院方拒絕存取時就停止讀取該院；院方有官方開放資料時優先使用。

這些規則背後的來源調查在 [research/automated-access-taiwan-law.md](research/automated-access-taiwan-law.md) 與 [research/hospital-schedule-and-progress-survey.md](research/hospital-schedule-and-progress-survey.md)，兩者都不是法律意見。

## 隱私

Next is you 的設計是盡量少留東西：

- **會儲存什麼：** 邀請紀錄、同意紀錄，以及用於排程與去重複的 outbox events。不會留存任何原始醫院 response body；reader 只保留比對到的欄位（診間、醫師、clinic type、目前叫號）給擁有者草稿指定的那一間門診。
- **當天截止：** 看診日當天台北時間 23:59 之後，進行中的叫號追蹤會結束，不再送出任何通知。
- **active-data 清理：** 已結束的叫號追蹤不論[結束原因](docs/END-REASONS.md)，都在結束滿 48 小時後的第一次排程執行時清掉；drafts 則在台北 23:59 截止滿 48 小時後清掉。尚未開通的環境清理照常進行。LINE 通知暫停發送期間只清過期的 drafts，其餘資料等恢復發送後再清。
- **移除：** 由設定者直接從通知名單移除家人；本階段沒有收件人自助退出功能。家人被移除後，其紀錄即被刪除。
- **備份：** 備份保留期與 active-data 清理分開管理；相關部署儲存與備份 gate 詳見 [pre-live checklist](docs/PRE-LIVE-CHECKLIST.md)。

確切機制存在於儲存與生命週期文件中；本段只用平白話描述它們。擁有者的穩定來源是一個公開的 `workers.dev` URL，其靜態 shell 與 `/api/healthz` endpoint 對任何人都可觸及；organizer 資料與寫入操作則需要在 allowlist 中的 LINE session 與 CSRF。
