# 行為依據：進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知

- 基準版本：`1893847`

每條 `Rule` 從哪裡來。有決策紀錄的不用再問；只有測試或程式佐證、可疑，而且會影響使用者的，才問使用者。

測試名稱所在的檔案見 `test-mapping.md`。

## 後端

| Rule | 誰決定的 | 哪個測試或程式證實 |
|---|---|---|
| 每位通知對象都必須收到進度通知 | #136、#168：每位通知對象各一則 | `test_three_failed_reads_in_a_row_queue_one_unavailable_message_per_recipient` |
| 同一種進度通知已經收過時，不能再發 | #136：每種在一次追蹤只發一次 | `test_each_reminder_is_sent_once_and_a_later_rise_does_not_re_arm_it`、`test_each_of_them_is_sent_once_and_a_later_read_sends_the_next` |
| 恢復讀取後再次連續讀不到時，不能再通知無法取得進度 | #168：每筆追蹤只發一次 | **只有程式**：`src/next_is_you/reminder_decision.py` 的 `StoredReminders.has` |
| 同時符合好幾種而只發最接近看診的一則時，沒有發出的那幾種之後也不能補發 | #136：只發最接近看診的一則，其他的算已發過 | `test_only_the_most_urgent_is_sent_and_the_others_count_as_sent` |
| 收到 8 則進度通知的通知對象，不能再收到進度通知 | #136 (2026-11-21)：上限 8 則 | `test_a_recipient_at_the_cap_of_8_gets_no_reminder_and_is_reported` |
| 其他通知對象收到 8 則時，還沒收滿的通知對象仍必須收到進度通知 | #136：上限是每位通知對象各自計算 | `test_each_recipient_is_capped_independently` |
| 沒有發出的那幾種進度通知，不能算進 8 則 | #136、`GLOSSARY.md` | `test_skipped_reminders_and_organizer_notices_do_not_count_toward_the_cap` |
| 還沒向 LINE 送出就取消的進度通知，不能算進 8 則 | #294、`GLOSSARY.md` | `test_only_a_requested_cancelled_message_counts_toward_the_cap` |
| 向 LINE 送出過才取消的進度通知，必須算進 8 則 | #294、`GLOSSARY.md` | `test_only_a_requested_cancelled_message_counts_toward_the_cap` |
| 還沒送出的進度通知和最新的進度不符時，不能再送出 | #294 | `test_a_queued_message_the_next_read_contradicts_is_cancelled`、`test_a_queued_unavailable_message_is_not_sent_once_the_page_is_back` |
| LINE 沒有回覆是否收到的進度通知和最新的進度不符時，不能再重送 | #294 | `test_a_cancelled_retry_is_not_retried_counts_and_raises_no_reason` |
| 還沒送出或 LINE 沒有回覆時，已經符合更接近看診的進度通知，必須只發更接近看診的那一則 | #294 | `test_a_queued_message_gives_way_to_a_more_urgent_one`、`test_an_unsent_earlier_reminder_is_cancelled_for_a_more_urgent_one` |
| 改發更接近看診的進度通知之後，前面的人數沒有變多時，不能再發被取代的那一則 | **沒有找到決策**，只有測試佐證 | `test_a_superseded_message_is_not_queued_again_by_the_next_read` |
| 還沒向 LINE 送出的進度通知仍符合時，必須用最新的進度寫出內容 | #294 | `test_a_message_never_requested_takes_the_latest_figures`、`test_a_queued_passed_message_takes_the_text_the_page_supports` |
| LINE 沒有回覆是否收到的進度通知仍符合時，必須用原本的內容重送 | #294 | `test_a_message_already_requested_keeps_its_text` |
| 沒有讀到這位病人的進度時，不能取消還沒送出的進度通知 | #294 | `test_a_failed_refused_or_missing_read_cancels_nothing`、`test_a_page_that_lists_no_numbers_cancels_only_what_it_answers` |
| 還沒向 LINE 送出就取消的進度通知，再次符合時必須發出 | #294 | `test_an_unavailable_message_cancelled_before_any_request_is_sent_later` |
| 向 LINE 送出過才取消的進度通知，再次符合時不能再發 | #294 | `test_an_unavailable_message_cancelled_after_a_request_is_not_sent_again` |

## 只問可疑的

沒有要問的行為。和決策逐條比對過，現在的行為都符合。

## 看過但不寫進這份的行為

| 行為 | 為什麼 | 歸到哪裡 |
|---|---|---|
| 通知對象達到 8 則時，請設定者處理 | 是給設定者看的事項 | 處理需要處理的事項 |
| 給設定者的通知不算進 8 則 | 是另一種通知 | 給設定者的 LINE 通知 |
| 沒有回覆的通知隔多久重送、最多送幾次 | 是傳送的規則，這裡只看要不要再送、送什麼內容 | 傳送與重試 LINE 通知 |
| 追蹤卡片上的則數不計入取消與沒有發出的通知 | 是追蹤卡片的內容 | 查看追蹤清單 |
| 退回草稿再開始後，哪些通知可以再發 | 是退回草稿的結果 | 門診確認看不成時退回草稿 |
| 追蹤結束時取消還沒送出的通知 | 是結束追蹤的結果 | 自動結束追蹤 |
| 檢查中途斷線後重跑、同一分鐘被觸發兩次 | 是每次檢查的規則 | 每分鐘的檢查 |
