# 行為依據：進度通知規則：讀不到看診進度

- 基準版本：`8ec59d7`

每條 `Rule` 從哪裡來。有決策紀錄的不用再問；只有測試或程式佐證、可疑，而且會影響使用者的，才問使用者。

測試名稱所在的檔案見 `test-mapping.md`。

## 後端

| Rule | 誰決定的 | 哪個測試或程式證實 |
|---|---|---|
| 連續 3 次讀不到院方頁面時，必須通知目前無法取得進度 | #136、#168 | `test_third_unusable_read_owes_one_warning_to_those_not_yet_warned` |
| 連續讀不到院方頁面不到 3 次時，不能通知 | #136、#168 | `test_three_failed_reads_in_a_row_queue_one_unavailable_message_per_recipient` |
| 中間讀到一次院方頁面時，必須重新計算連續讀不到的次數 | #168：連續 3 次才算；舊的進度也算讀到，只有測試佐證 | `test_an_understood_page_without_a_number_ends_the_unusable_run`、`test_a_stale_read_ends_a_run_of_failed_reads` |
| 還不到讀取時間而沒有讀取時，不能改變連續讀不到的次數 | **沒有找到決策**，只有測試佐證 | `test_a_skipped_read_without_a_page_decides_nothing` |
| 院方名單上找不到此診，或有不只一個門診符合時，第一次就必須通知 | #168 | `test_a_card_not_found_or_matched_twice_warns_on_the_first_read` |
| 公告的開診時間前還沒開始叫號時，讀不到看診進度不能通知 | #168 | `test_an_unreadable_source_sends_nothing_before_the_published_start`、`test_an_unlisted_card_sends_nothing_before_the_session_start` |
| 開診時間前就讀不到，到了公告的開診時間仍讀不到時，必須通知 | #168 (2026-11-22) | `test_a_source_still_unreadable_at_the_published_start_warns_once_then` |
| 開診時間前已經開始叫號時，連續 3 次讀不到院方頁面必須通知 | #168 | `test_a_clinic_already_calling_opens_the_gate_before_the_published_start` |
| 通知無法取得進度之後，恢復讀取時必須繼續發其他進度通知 | #136、#168 | `test_a_usable_read_after_the_warning_resumes_reminders_without_a_recovery` |
| 恢復讀取本身不能通知 | #168、#130：不發恢復通知 | `test_a_usable_read_after_the_warning_resumes_reminders_without_a_recovery` |
| 已叫最大號超過看診號碼，而這個號碼從來沒有出現在院方頁面時，必須通知目前無法取得進度 | #168 | `test_a_number_called_past_that_never_appeared_warns_once`、`test_a_blank_page_after_the_calls_still_shows_a_number_never_seen` |
| 已叫最大號還沒超過看診號碼時，不能因為頁面沒有出現這個號碼就通知 | #168、#248：已叫最大號要有證明 | `test_a_number_not_yet_called_past_is_not_reported_as_never_seen` |
| 看診號碼在院方頁面出現過時，不能因為叫過後沒列出就通知 | #168 | `test_a_number_listed_once_is_never_reported_as_never_seen`、`test_a_number_the_page_names_outside_its_list_has_appeared`、`test_a_number_read_as_the_highest_called_has_appeared` |
| 頁面沒有列出任何看診號碼時，不能當成這個號碼沒有出現過 | #168 (2026-11-22)：沒有清單不能當成證據；清單是空的只有測試佐證 | `test_a_read_that_lists_no_numbers_is_no_evidence_of_never_seen` |
| 還沒開始叫號時，不能依頁面留著的已叫最大號通知 | #168、#248 | `test_a_highest_called_left_from_an_earlier_session_proves_nothing` |
| 依報到順序看診的診，不能因為已叫最大號超過看診號碼就通知無法取得進度 | #167：依報到順序看診的診只請家人盡早報到 | **只有程式**：`src/next_is_you/reminder_decision.py` 的 `_never_seen` |

## 只問可疑的

沒有要問的行為。和決策逐條比對過，現在的行為都符合。

## 看過但不寫進這份的行為

| 行為 | 為什麼 | 歸到哪裡 |
|---|---|---|
| 通知沒有說是哪一種原因 | 已經是地圖上的問題，由 #400 處理；`Rule` 只寫什麼時候通知 | `specs/legacy-map.md` 的問題清單 |
| 同一則不發第二次；每人最多 8 則；讀到進度後取消還沒送出的通知 | 每一種進度通知都一樣 | 進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知 |
| 哪些讀取結果算讀不到，以及存下來給設定者看的原因 | 是判定讀取結果的規則，這裡只用結果 | 判定這次讀到的進度能不能用 |
| 怎麼從院方名單認出門診、多久讀一次、開診前多久開始讀 | 是讀取的規則，這裡只用結果 | 讀取看診進度 |
| 被醫院拒絕後停止讀取 | 是暫停讀取的規則 | 暫停讀取醫院 |
| 開始追蹤時讀到或讀不到 | 是開始追蹤時的讀取 | 開始追蹤 |
| 醫師改到別的診間時的通知 | 不是讀不到，會退回草稿 | 看診當天核對門診與改診間通知 |
