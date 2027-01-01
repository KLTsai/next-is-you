# 行為依據：放回被移除的設定者

- 基準版本：`6b66a41`

每條 `Rule` 從哪裡來。有決策紀錄的不用再問；只有測試或程式佐證、可疑，而且會影響使用者的，才問使用者。

`organizer_recipient.py`、`recipient_lifecycle.py` 在 `src/next_is_you/`，`worker.py` 在 `src/`，`main.ts`、`own-record.ts` 在 `frontend/src/`。測試名稱所在的檔案見 `test-mapping.md`。

## 後端

| Rule | 誰決定的 | 哪個測試或程式證實 |
|---|---|---|
| 服務負責人必須看得到每一位可以放回的設定者 | #488 (服務負責人 2026-12-23) | `test_the_captain_puts_back_themselves_and_another_organizer` |
| 沒有設定者被移出時，可以放回的清單必須是空的 | #488 | `test_organizer_reads_eligible_roster_and_creates_draft_with_auth_and_csrf`、`test_local_http_acceptance_journey` |
| 不是服務負責人的設定者不能看到可以放回的設定者 | #488 | `test_the_captain_puts_back_themselves_and_another_organizer` |
| 已經不在設定者名單上的人，不能列為可以放回 | **沒有找到決策** | **只有程式**：`organizer_recipient.py` 的 `withdrawn_organizer_list` |
| 被移除的家人不能列為可以放回 | #257 (只保留移出的設定者) | `test_withdrawing_a_family_member_keeps_no_trace_of_their_line_id` |
| 可以放回的清單不能帶任何人的 LINE ID | #488 | `test_the_captain_puts_back_themselves_and_another_organizer` |
| 服務負責人必須能放回自己 | #488 | `test_the_captain_puts_back_themselves_and_another_organizer` |
| 服務負責人必須能放回其他設定者 | #488 | `test_the_captain_puts_back_themselves_and_another_organizer` |
| 只有服務負責人能放回移出的設定者 | #488、`GLOSSARY.md` 的通知名單 | `test_an_organizer_who_is_not_the_captain_cannot_put_anyone_back` |
| 放回一位設定者時，其他移出的設定者必須維持移出 | **沒有找到決策** | **只有程式**：`organizer_recipient.py` 的 `put_back` |
| 放回後，設定者重新登入前不能回到通知名單 | #488 | `test_the_captain_puts_back_themselves_and_another_organizer` |
| 放回的設定者以官方帳號好友的身分重新登入後，必須回到通知名單 | #488 | `test_the_captain_puts_back_themselves_and_another_organizer` |
| 放回的設定者不能自動回到移出前的追蹤 | **沒有找到決策** | **只有程式**：移除時 `migrations/` 連帶刪除追蹤的通知對象，`recipient_lifecycle.py` 的 `put_back_organizer` 只刪移出紀錄 |
| 放回不在可以放回清單上的對象，必須回覆完成 | #488 (已經放回的視為完成)；從來沒有被移出的對象**沒有找到決策** | `test_the_captain_puts_back_themselves_and_another_organizer`；從來沒有被移出的對象**只有程式**：`organizer_recipient.py` 的 `put_back` |
| LINE 通知暫停發送中，放回必須照常生效 | **沒有找到決策** | **只有程式**：`recipient_lifecycle.py` 的 `put_back_organizer` 不經過發送閘門 |
| 放回沒有完成時，必須仍列為可以放回 | **沒有找到決策** | **只有程式**：`recipient_lifecycle.py` 的 `put_back_organizer` 是單一寫入 |
| 放回設定者時，服務紀錄不能寫出任何人的 LINE ID | #488 | `test_the_captain_puts_back_themselves_and_another_organizer` |

## 前端

| Rule | 誰決定的 | 哪個測試或程式證實 |
|---|---|---|
| 服務負責人必須在通知名單上看得到每一位已移出的設定者 | #488 | **只有程式**：`own-record.ts` 的 `withdrawnOrganizerRows` |
| 不是服務負責人的設定者不能看到已移出的設定者 | #488 | `test_an_organizer_off_the_list_who_is_not_the_captain_is_given_no_action`；其他設定者的列**只有程式**：`worker.py` 只把可以放回的清單給服務負責人 |
| 不是服務負責人的設定者不能拿到加回按鈕 | #488 | `test_an_organizer_off_the_list_who_is_not_the_captain_is_given_no_action` |
| 服務負責人自己已移出時，移出的提示必須能直接加回 | #488 | `test_the_captain_puts_themselves_back_with_pending_and_failure_shown` |
| 按下加回時不能再詢問 | **沒有找到決策** | **只有程式**：`main.ts` 的加回點擊處理沒有詢問步驟 |
| 放回處理中，必須顯示正在加回 | #488 | `test_the_captain_puts_themselves_back_with_pending_and_failure_shown` |
| 放回處理中，不能再按同一位的加回 | #488 (處理中的結果) | `test_the_captain_puts_themselves_back_with_pending_and_failure_shown` (提示裡的按鈕)；已移出列**只有程式**：`own-record.ts` 的 `putBackButton` |
| 放回完成後，必須告訴設定者下次登入後生效 | #488 (下次登入才建立紀錄)；這句文字**沒有找到決策** | `test_the_captain_puts_themselves_back_with_pending_and_failure_shown` |
| 放回完成後，這位設定者不能再列為已移出 | #488 | `test_the_captain_puts_themselves_back_with_pending_and_failure_shown`；另一位設定者**只有程式**：`main.ts` 放回後重新讀取 |
| 放回後，設定者重新登入前不能列在可以移除的通知名單上 | #488 | **只有程式**：`main.ts` 放回後重新讀取，名單只列服務給的通知對象 |
| 對象已經放回時，必須同樣顯示加回完成 | #488 (已經放回的視為完成) | **只有程式**：`main.ts` 的加回點擊處理 |
| 放回失敗時，必須提示沒有完成 | #488 (要看得到失敗的結果) | `test_the_captain_puts_themselves_back_with_pending_and_failure_shown`；連不到服務**只有程式**：`organizer-errors.js` 的 `errorText` |
| 放回失敗時，必須仍列為已移出 | **沒有找到決策** | **只有程式**：`main.ts` 的加回點擊處理失敗後重新讀取 |
| 放回失敗後，必須可以再按加回 | #488 (失敗的結果) | `test_the_captain_puts_themselves_back_with_pending_and_failure_shown` |

「只有程式」的目前結果，另外用 repo 外的臨時腳本執行確認過 (後端用測試替身，前端用真的瀏覽器開本機服務，桌機與手機兩種畫面)。那些腳本不是測試，也沒有留在 repo。

## 只問可疑的

每題回答「保留」「不是我要的」或「這是 bug」。

| 目前的行為 | 為什麼可疑 | 建議 | 使用者的決定 |
|---|---|---|---|
| 放回失敗且沒有說明代碼時，畫面說「操作未完成，請重新載入後再試。」，但頁面已重新讀取，直接再按就可以 | 叫設定者做不需要的事。和「從通知名單移除」的同一句 | 這是 bug，`Rule` 只寫要提示、仍列為已移出、可以再按，不寫文字，記進地圖 | 這是 bug (2026-12-30) |

## 看過但不寫進這份的行為

| 行為 | 為什麼 | 歸到哪裡 |
|---|---|---|
| 沒有登入、不是設定者、CSRF 不符、身分服務不可用時被拒絕 | 其他操作也一樣 | 操作權限與被拒絕時的說明 |
| 這個環境沒有設定服務負責人時，沒有人能放回，回覆「沒有設定服務負責人」 | 每個服務負責人限定的操作都一樣 | 操作權限與被拒絕時的說明 |
| 移出提示的文字，以及其他設定者讀到「要加回請聯絡服務負責人」 | 是自己紀錄的提示 | 設定者自己也收通知 |
| 放回後、重新登入前，頁面說「查不到你的好友狀態」 | 是自己紀錄的提示。#488 已決定這段期間顯示這一句 | 設定者自己也收通知 |
| 放回後重新登入時不是好友或查不到好友狀態，仍收不到通知 | 好友狀態的規則，和放回無關 | 設定者自己也收通知 |
| 移出的設定者重新登入不會回到通知名單 | 是移除的結果 | 從通知名單移除 |
| 發送中移出、還沒刪除舊紀錄時放回，要等送出有結果才會建立新紀錄 | 經由產品的移除要先等送出有結果才完成，走不到這個狀態 | 不寫 |
| 追蹤中追蹤沒有任何通知對象 | 是移除的結果，#244 已經決定要改 | 地圖的「疑似 bug 與已知問題」 |
| 被移出的設定者用邀請連結回到名單後，服務負責人仍看到他「已移出」 | 和已經判定的 bug 同一個原因 | 地圖的「疑似 bug 與已知問題」 |
| 放回時表單裡打到一半的內容保留 | 是背景更新畫面的行為 | 自動更新追蹤清單 |
