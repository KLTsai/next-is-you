# Rule 1 - 領域用詞照 `GLOSSARY.md` [Must]

- 適用產出物：`specs/` 底下的所有文件
- 中文名稱必須用詞條裡「Shown to users as」寫的名稱
- 不可使用詞條的「_Avoid_」列出的詞

## Good Example
- `GLOSSARY.md` 的 Recipient 詞條寫著 Shown to users as 通知對象，規格就用「通知對象」

```text
GLOSSARY.md 的 Recipient 詞條：
On a visit, the recipients chosen for it are shown to users as 通知對象.
_Avoid_: Member, subscriber, audience, 成員

規格：設定者必須可以從一筆叫號追蹤移除一位通知對象
```

## Bad Example
- 「成員」是 Recipient 詞條列在 _Avoid_ 的詞，讀的人分不出它和「通知對象」是不是同一種人

```text
GLOSSARY.md 的 Recipient 詞條：
On a visit, the recipients chosen for it are shown to users as 通知對象.
_Avoid_: Member, subscriber, audience, 成員

規格：設定者必須可以從一筆叫號追蹤移除一位成員
```


# Rule 2 - 測試只替換外部的東西，這個專案自己的程式用真的 [Must]

- 適用產出物：`dsl.md`、原始碼與測試
- 依下表決定用真的或假的：

  | 對象 | 用真的或假的 |
  |---|---|
  | LINE、醫院網站 | 必須用假的，自動測試不可連到真的 |
  | 資料庫 D1、Durable Object 的儲存空間、時鐘、亂數 | 真的、假的都可以 |
  | 這個專案自己的程式 | 必須用真的 |

- 前端測試要模擬斷線、伺服器錯誤或還沒回覆時，可以攔截後端的回應，這是唯一的例外

## Good Example
- 提醒的判斷與發送都是真的程式，只有最後送出的對象換成假的 LINE；判斷寫錯時，測試會失敗

| 測試「輪到媽媽前要發提醒」用到的東西 | 用真的或假的 |
|---|---|
| 判斷要不要提醒的 `reminder_decision.py` | 真的 |
| 執行排程的 `scheduler.py` | 真的 |
| 接收訊息的 LINE | 假的 |

## Bad Example
- 判斷提醒的程式被換成固定回答「要提醒」，真正的判斷寫錯了，測試還是通過

| 測試「輪到媽媽前要發提醒」用到的東西 | 用真的或假的 |
|---|---|
| 判斷要不要提醒的 `reminder_decision.py` | 假的，固定回答「要提醒」 |
| 執行排程的 `scheduler.py` | 真的 |
| 接收訊息的 LINE | 假的 |


# Rule 3 - 測試要讀醫院頁面時，用真實擷取的頁面 [Must]

- 適用產出物：`dsl.md`、原始碼與測試
- 頁面取自 `tests/fixtures/hospitals/`；不可手寫頁面，也不可修改擷取到的內容，`docs/adr/0006-real-hospital-captures-are-test-fixtures.md` 允許替換的 token 除外
- 沒有擷取到的情況，直接給程式「讀取結果」，例如目前燈號與看診號碼的狀態，不另外編一份頁面

## Good Example
- 讀頁面的測試用擷取到的頁面；沒有擷取到的「暫停看診」改成直接給讀取結果

| 要測的情況 | 測試資料 |
|---|---|
| 讀出神經部 5 診的目前燈號 | `detail_neur05_passed_2026-11-25_1500.html`，在 `tests/fixtures/hospitals/ntuh_captures/` |
| 醫師暫停看診 20 分鐘 | 讀取結果：目前燈號 12 號，20 分鐘沒有變 |

## Bad Example
- 「暫停看診」的頁面是自己寫的，和醫院真正的頁面不同時，測試仍然會通過

| 要測的情況 | 測試資料 |
|---|---|
| 讀出神經部 5 診的目前燈號 | `detail_neur05_passed_2026-11-25_1500.html`，在 `tests/fixtures/hospitals/ntuh_captures/` |
| 醫師暫停看診 20 分鐘 | 自己寫的 HTML，燈號填 12 號 |
