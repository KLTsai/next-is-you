# 行為依據：從通知名單移除

- 基準版本：`864117d`

每條 `Rule` 從哪裡來。有決策紀錄的不用再問；只有測試或程式佐證、可疑，而且會影響使用者的，才問使用者。

`recipient_lifecycle.py`、`send_gate.py`、`worker.py` 在 `src/next_is_you/` 與 `src/`，`main.ts` 在 `frontend/src/`。測試名稱所在的檔案見 `test-mapping.md`。

## 後端

| Rule | 誰決定的 | 哪個測試或程式證實 |
|---|---|---|
| 移除後，這個通知對象必須從通知名單上消失 | #19 (2026-10-28) | `test_organizer_can_withdraw_recipient_from_roster_and_block_future_sends` |
| 設定者必須能把自己移出通知名單 | #257、#244 (服務負責人 2026-11-27) | `test_an_organizer_removing_themselves_stays_off_after_signing_in_again` |
| 設定者必須能把其他設定者移出通知名單 | #488、#244 (2026-12-23：誰能移除不變) | **只有程式**：`worker.py` 的移除路由不限定移除對象，`recipient_lifecycle.py` 的 `withdraw` |
| 移除後，必須從每一筆追蹤的通知對象中拿掉這個人 | `GLOSSARY.md` 的通知名單 | `test_an_action_goes_ahead_on_a_send_record_that_no_longer_matches` (追蹤中)、`test_withdrawal_disables_recipient_then_erases_after_inflight_send_settles`、`test_withdrawing_recipient_cascades_identity_linked_events` (已結束)；草稿與停止中**只有程式**：`migrations/` 的連帶刪除 |
| 草稿的唯一通知對象被移除後，草稿必須保留 | #244 (服務負責人 2026-11-26) | **只有程式**：`recipient_lifecycle.py` 的 `withdraw` 不改追蹤 |
| 移除後，不能再發 LINE 通知給這個人 | #19 | `test_withdrawal_wins_ordering_and_no_request_begins_after_close`、`test_a_removed_recipient_gets_no_reminder`；原本會重送的進度通知**只有程式**：發送紀錄隨人刪除 |
| 移除一個人後，其他通知對象必須照常收到進度通知 | `GLOSSARY.md` 的通知名單 | **只有程式**：`persistence.py` 依每位通知對象各自發送 |
| LINE 通知送出中移除時，必須等這次送出有結果才完成移除 | #19 (送出中重新加入的查證留言)、#244 (2026-12-02) | `test_withdrawal_waits_for_active_request_then_erases_identity_and_events` |
| 移除家人時必須刪除他的 LINE ID | #19、README「Removal」 | `test_withdrawing_a_family_member_keeps_no_trace_of_their_line_id` |
| 移出設定者時，服務紀錄不能出現任何人的 LINE ID | 使用者 (2026-12-31：設定者與家人被移出時都要守) | `test_the_captain_puts_back_themselves_and_another_organizer` |
| 移除家人時，服務紀錄不能出現任何人的 LINE ID | 使用者 (2026-12-31：設定者與家人被移出時都要守) | **只有程式**：`worker.py` 的移除路由與 `recipient_lifecycle.py` 的 `withdraw` 不寫紀錄 |
| 移除時必須刪除這個人的發送紀錄 | #19 | `test_withdrawing_recipient_cascades_identity_linked_events`、`test_withdrawal_waits_for_active_request_then_erases_identity_and_events` |
| 被移除的家人不能用原本的登入把自己加回通知名單 | #19 | `test_withdrawal_revokes_recipient_session_authority` |
| 移除和本人按確認加入同時發生時，移除必須生效 | #239 | `test_opt_in_landing_right_after_the_withdraw_update_cannot_undo_it` (走家人自行退出的入口，寫入和設定者移除是同一段) |
| 被移除的家人重新加入後，不能自動回到移除前的追蹤 | #19 (重新加入要新的邀請)；不回到追蹤這一點**沒有找到決策** | **只有程式**：追蹤的通知對象隨人刪除 |
| 被移出通知名單的設定者，不能因為重新登入而回到名單 | #257、#488 | `test_an_organizer_who_withdrew_stays_withdrawn_after_later_sign_ins`、`test_an_organizer_removing_themselves_stays_off_after_signing_in_again` |
| 移除不在通知名單上的對象，必須回覆完成 | #430 | `test_removing_someone_who_is_not_on_the_recipient_list_answers_done` |
| 移除不能讓還沒確認加入的受邀者無法加入 | #134 | `test_withdrawing_someone_else_leaves_an_invitee_on_the_consent_page`、`test_a_pending_invitee_cannot_be_withdrawn_and_is_erased_after_the_limit` |
| LINE 通知暫停發送中，移除必須照常生效 | **沒有找到決策** | **只有程式**：`send_gate.py` 的 `_send_record_write`。`test_an_action_goes_ahead_on_a_send_record_that_no_longer_matches` 驗的是紀錄對不上的情況，由「資料在系統外被改過」的 Example 接手；手動暫停只有程式 |
| 移除沒有完成時，不能改變通知名單 | #239 (停用與刪除是同一批寫入) | `test_withdrawal_that_fails_at_the_erase_leaves_the_recipient_untouched` |
| 移除沒有完成時，不能改變追蹤的通知對象 | #239 | **只有程式**：`recipient_lifecycle.py` 的 `withdraw` 是一批寫入 |

## 前端

| Rule | 誰決定的 | 哪個測試或程式證實 |
|---|---|---|
| 通知名單上的每一位都必須可以移除 | #19、#257 | `test_the_roster_shows_the_organizer_by_role_and_a_namesake_as_family`、`test_the_organizers_own_entry_leaves_the_list_also_when_it_is_already_gone` |
| 通知對象不是任何追蹤中追蹤的唯一通知對象時，按下移除不能再詢問 | #244 (照現在的做法) | **只有程式**：`main.ts` 的移除點擊處理沒有詢問步驟 |
| 移除處理中，必須顯示正在移除 | **沒有找到決策** | **只有程式**：`main.ts` 的 `membersPanel` |
| 移除處理中，不能再按同一位的移除 | **沒有找到決策** | **只有程式**：`main.ts` 的 `membersPanel` |
| 移除完成後，必須告訴設定者已從通知名單移除 | #430 | `test_removing_someone_from_the_recipient_list_takes_them_off_the_list` |
| 移除完成後，通知名單不能再列出這個人 | #430 | `test_removing_someone_from_the_recipient_list_takes_them_off_the_list`、`test_the_organizers_own_entry_leaves_the_list_also_when_it_is_already_gone` |
| 移除完成後，追蹤卡片不能再列出這個人 | `GLOSSARY.md` 的通知名單 | **只有程式**：`main.ts` 移除後重新讀取整頁資料 |
| 對象已經不在通知名單上時，必須同樣顯示移除完成 | #430 | `test_removing_someone_already_off_the_recipient_list_is_done` |
| 移除失敗時，必須提示沒有完成 | **沒有找到決策** | **只有程式**：`main.ts` 的 `reportFailure` |
| 移除失敗時，通知名單必須仍列出這個人 | **沒有找到決策** | **只有程式**：`main.ts` 的移除點擊處理失敗後重新讀取 |
| 移除失敗後，必須可以再按移除 | **沒有找到決策** | **只有程式**：`main.ts` 的移除點擊處理在失敗後解除處理中 |

「只有程式」的目前結果，另外用 repo 外的臨時腳本執行確認過 (後端用測試替身，前端用真的瀏覽器開本機服務)。那些腳本不是測試，也沒有留在 repo。

## 只問可疑的

每題回答「保留」「不是我要的」或「這是 bug」。

| 目前的行為 | 為什麼可疑 | 建議 | 使用者的決定 |
|---|---|---|---|
| 被移出的設定者用邀請連結確認加入後，以家人身分回到名單並收到進度通知，畫面仍說「你已移出通知名單，不會收到 LINE 通知。」 | 畫面說的和實際相反；`GLOSSARY.md` 寫只有服務負責人能把設定者加回 | 這是 bug，`Rule` 只寫重新登入不會加回，記進地圖 | 這是 bug (2026-12-30) |
| 移除失敗且沒有說明代碼時，畫面說「操作未完成，請重新載入後再試。」，但頁面已重新讀取，直接再按就可以 | 叫設定者做不需要的事 | 這是 bug，`Rule` 只寫要提示、名單仍列出、可以再按，不寫文字，記進地圖 | 這是 bug (2026-12-30) |

## 看過但不寫進這份的行為

| 行為 | 為什麼 | 歸到哪裡 |
|---|---|---|
| 設定者自己移出後，系統保留他的 LINE ID，之後登入才不會加回 | 保留下來的結果已由「重新登入不能回到名單」證明 | 不另寫成 `Rule` (README「Removal」) |
| 沒有登入、不是設定者、CSRF 不符、服務沒有發送閘門時被拒絕 | 其他操作也一樣 | 操作權限與被拒絕時的說明 |
| 建立或修正草稿時選不到已移除的人；這一頁還沒更新時仍可能送出已移除的人，會被拒絕 | 是草稿的檢查，不能收通知的人都一樣。修正草稿時說明的原因不對 | 建立草稿、修正草稿；原因不對的部分記在地圖的「疑似 bug 與已知問題」 |
| 沒有通知對象的草稿不能開始追蹤 | 是開始追蹤的檢查 | 開始追蹤 |
| 移除自己後的提示「你已移出通知名單…」 | `ownRecordNotice` 屬於另一列功能 | 設定者自己也收通知 |
| 服務負責人看到「已移出」的列與「加回通知名單」 | 是放回的操作 | 放回被移除的設定者 |
| 被移出的設定者不再收到給設定者的 LINE 通知 | 是那項通知的發送條件 | 給設定者的 LINE 通知 |
| 追蹤中追蹤的唯一通知對象被移除後，追蹤仍在進行 | #244 已經決定要改 | 地圖的「疑似 bug 與已知問題」 |
| 沒有通知對象的草稿卡片顯示「沒有選取通知對象」 | #244 會改掉這句 | #244 |
| 追蹤卡片上「至少保留一位通知對象，才能繼續追蹤。」 | 是單筆追蹤的移除 | 移除單筆追蹤的通知對象 |
| 家人自己呼叫 `/api/recipient/withdraw` 退出 | 沒有畫面，地圖決定刪除 | 家人自行退出 (不反推) |
| 移除後，「需要處理」的文字不再點名這個人 | 是需要處理事項的顯示 | 處理需要處理的事項 |
| 追蹤卡片的 LINE 通知傳送結果只算第一位通知對象 | 現有的顯示問題，和移除無關 | 地圖的「疑似 bug 與已知問題」(#489) |
| 通知名單的排列順序、誰會列在名單上、設定者的名稱怎麼顯示 | 是名單內容，不是移除 | 邀請家人、同意接收通知、設定者自己也收通知 |
| 移除時表單裡打到一半的內容保留 | 是背景更新畫面的行為 | 自動更新追蹤清單 |
