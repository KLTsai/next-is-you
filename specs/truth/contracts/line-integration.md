# Integration: LINE

**介面**：`LINE Login 與 Messaging API`
**官方文件**：https://developers.line.biz/en/docs/ (查證於 2026-12-30)

前三節與官方文件核對過。「我方目前的處理方式」只記錄程式現在的做法 (`845473a`)，不是官方文件的內容。

## 我方呼叫LINE

LINE Login 的呼叫只在使用者登入時各做一次；Messaging API 的呼叫由排程與發送閘門執行，標頭都帶 `Authorization: Bearer <LINE_CHANNEL_ACCESS_TOKEN>`。

| 用途 | 第三方 API | 我方帶的資料 | 第三方回傳 | 文件出處 |
|------|------------|--------------|------------|----------|
| 把瀏覽器導到 LINE 登入 | 授權頁：`GET https://access.line.me/oauth2/v2.1/authorize` | `response_type=code`、`client_id`、`redirect_uri`、`state`、`nonce`、`scope=openid profile`；設定者登入另帶 `bot_prompt=normal`，要換帳號時再帶 `prompt=login` | 導回我方的 `redirect_uri`，見下一節 | https://developers.line.biz/en/docs/line-login/integrate-line-login/ |
| 用授權碼換 token | Issue access token：`POST https://api.line.me/oauth2/v2.1/token` | 表單欄位 `grant_type=authorization_code`、`code`、`redirect_uri`、`client_id`、`client_secret` | 使用 `id_token` 與 `access_token`，都不保存 | https://developers.line.biz/en/reference/line-login/#issue-access-token |
| 確認登入者是誰 | Verify ID token：`POST https://api.line.me/oauth2/v2.1/verify` | 表單欄位 `id_token`、`client_id`、`nonce` | 使用 `sub` (LINE user ID) 與 `nonce` | https://developers.line.biz/en/reference/line-login/#verify-id-token |
| 確認登入者是不是官方帳號好友 | Get friendship status：`GET https://api.line.me/friendship/v1/status` | `Authorization: Bearer <使用者的 access_token>` | `friendFlag`：已加好友而且沒有封鎖才是 true | https://developers.line.biz/en/reference/line-login/#get-friendship-status |
| 確認 token 屬於這個環境的官方帳號 | Get bot info：`GET https://api.line.me/v2/bot/info` | 只有共用標頭 | `basicId`，必須等於 `LINE_BOT_BASIC_ID` | https://developers.line.biz/en/reference/messaging-api/#get-bot-info |
| 查本月可以發幾則 | Get the target limit for sending messages this month：`GET https://api.line.me/v2/bot/message/quota` | 只有共用標頭 | `type` 是 `limited` 時才有 `value`；`none` 代表沒有上限 | https://developers.line.biz/en/reference/messaging-api/#get-quota |
| 查本月已經發幾則 | Get number of messages sent this month：`GET https://api.line.me/v2/bot/message/quota/consumption` | 只有共用標頭 | `totalUsage`，是約略值 | https://developers.line.biz/en/reference/messaging-api/#get-consumption |
| 發送進度通知、設定者通知與服務負責人的警示 | Send push message：`POST https://api.line.me/v2/bot/message/push` | `Content-Type: application/json`、`X-Line-Retry-Key: <UUID>`；`{"to":"<LINE user ID>","messages":[{"type":"text","text":"<文字>"}]}`，一次一人、一則 | HTTP 狀態碼；429 時另外看錯誤訊息 | https://developers.line.biz/en/reference/messaging-api/#send-push-message |

## LINE呼叫我方

| 用途 | 觸發時機 | 第三方帶來的資料 | 來源驗證方式 | 文件出處 |
|------|----------|------------------|--------------|----------|
| 登入結果 | 使用者在 LINE 完成或取消登入後，瀏覽器被導回 `GET /auth/line/callback` | 成功時 `code` 與 `state`；失敗時 `error` 與 `state` | `state` 要和簽章 cookie `__Host-ny_oauth` 裡的相同，cookie 10 分鐘內有效；再向 LINE 驗證 ID token，並核對 `nonce` | https://developers.line.biz/en/docs/line-login/integrate-line-login/#receiving-the-authorization-code |

我方沒有接收 Messaging API 的 webhook，所以不會知道使用者加好友、封鎖或傳了訊息。好友狀態只在登入時更新。

## 整合限制

| 項目 | 限制 | 文件出處 |
|------|------|----------|
| 速率限制：Messaging API | 推播、查額度與查已用量都是每個 channel 每秒 2,000 次，超過回 429 | https://developers.line.biz/en/reference/messaging-api/#rate-limits |
| 速率限制：LINE Login | 官方不公開門檻，短時間大量請求會回 429 | https://developers.line.biz/en/reference/line-login/#rate-limits |
| 本月訊息額度 | 超過額度時推播回 429，錯誤訊息是 `You have reached your monthly limit.`，訊息不會送出 | https://developers.line.biz/en/docs/messaging-api/handling-http-429-errors/ |
| 逾時 | 官方文件未說明回應時間上限；逾時後訊息可能已經送出，要用同一個 retry key 重試 | https://developers.line.biz/en/docs/messaging-api/retrying-api-request/ |
| 重試 | LINE 不會自動重試。500 與逾時可以重試；2xx 與 409 不用；429 要先看錯誤訊息；其他 4xx 重試也不會變。官方建議重試間隔逐次加長 | https://developers.line.biz/en/docs/messaging-api/retrying-api-request/ |
| retry key | 有效期是第一次請求後 24 小時，重試時內容與接收的人不可改變；過了 24 小時會被當成新的請求而重複發送 | https://developers.line.biz/en/reference/messaging-api/#retry-api-request |
| 200 不代表送達 | 接收的人封鎖官方帳號、刪除 LINE 帳號或不是好友時，推播仍然回 200 | https://developers.line.biz/en/reference/messaging-api/#send-push-message |
| 訊息長度 | 一則文字訊息最多 5,000 字 | https://developers.line.biz/en/reference/messaging-api/#text-message |
| 授權碼 | 10 分鐘內有效，只能用一次 | https://developers.line.biz/en/docs/line-login/integrate-line-login/#receiving-the-authorization-code |
| 官方帳號連結 | LINE Login channel 要和官方帳號的 Messaging API channel 屬於同一個 provider，才能在登入時加好友、查好友狀態；一個 LINE Login channel 只能連一個官方帳號 | https://developers.line.biz/en/docs/line-login/link-a-bot/ |
| 測試環境 | 官方沒有提供壓力測試用的環境，也禁止對 LINE 做壓力測試；官方文件未說明其他測試環境 | https://developers.line.biz/en/docs/messaging-api/development-guidelines/ |

## 給後端端點的操作需求

| 操作 | 觸發 | 要做的事 | 要回應的內容 |
|------|------|----------|--------------|
| 開始登入 | 使用者按下登入，或家人開啟邀請連結 | 產生 `state` 與 `nonce`，寫進簽章 cookie；邀請無效時不導向 LINE | 302 導到 LINE 授權頁；邀請無效回 410，設定不完整回 503 |
| 接收登入結果 | LINE 把瀏覽器導回 | 核對 `state` 與 cookie，換 token、驗證 ID token、查好友狀態；設定者要在名單上，家人要是好友而且邀請可用 | 成功 303：家人到 `/recipient/consent`，設定者到 `/` 或 `/?panel=paused-service`。失敗回繁體中文錯誤頁：401 登入沒完成、403 不是設定者、409 還沒加好友、410 邀請不能用、503 無法確認 |

## 我方目前的處理方式

### 什麼時候會呼叫

- 進度通知、設定者通知與它們的查詢：`NIY_LIVE` 是 `"true"`、token 屬於 `LINE_BOT_BASIC_ID`，而且 LINE 通知沒有暫停發送。
- 服務負責人的警示：未開通的環境也會送，但 token 仍要核對通過。
- 本機測試模式用假的 LINE，不會真的呼叫。
- 只有在有新的設定者通知要建立時才查額度，一次排程最多查一次。剩 0 則時不建立新的設定者通知；少於 30 則或查不到時，只建立最後一次通知。進度通知不受這個檢查限制。

### 推播結果

| LINE 的回應 | 記為 | 後續 |
|---|---|---|
| 2xx | `accepted` | 清除因發送問題而掛的「需要處理」 |
| 409 | `accepted` | 之前用同一個 retry key 已經送過 |
| 429，而且內容含 `You have reached your monthly limit` | `failed` | 標記本月額度用完。本月不再建立新的設定者通知，直到有訊息送出；進度通知仍然會嘗試 |
| 429 的其他情況 | `failed` | 不重試，不讀 `Retry-After`，畫面沒有提示 |
| 3xx、其他 4xx | `failed` | 不重試，畫面沒有提示 |
| 5xx、連線錯誤 | `unknown` | 下一次排程用同一個 retry key 重試 |

- 同一則最多嘗試 5 次，第 5 次仍然不明就記為 `failed`，並標記「LINE 可能沒有送達」。
- 第一次請求後 24 小時，或看診日結束後，不再重試。
- 重試沒有逐次加長間隔，由下一次排程送出。
- 設定者的第一次通知在台北時間 22:00 到 07:30 之間暫緩。沒有進度通知要送時，一次排程最多送 3 則設定者通知；有進度通知時最多 `2 - 進度通知則數`。
- 服務負責人的警示只嘗試一次。
- 推播的文字沒有檢查長度。

### 逾時

| 呼叫 | 我方設定的上限 |
|---|---|
| 查額度與已用量 | 合計 10 秒 |
| 服務負責人的警示，含確認官方帳號 | 合計 10 秒 |
| 登入的各個呼叫、進度通知與設定者通知的推播、這條路徑上的確認官方帳號 | 沒有設定 |

### 登入與查詢失敗

| 呼叫 | 失敗時 |
|---|---|
| 換 token、驗證 ID token | 登入失敗，回 401 錯誤頁 |
| 查好友狀態 | 家人回 503；設定者照常登入，保留上次的結果 |
| 確認官方帳號 | 這次不推播，下次再問；帳號不符時不推播 |
| 查額度與已用量 | 當成剩餘則數未知 |
