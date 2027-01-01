# 行為依據：自動結束追蹤：門診一小時沒有變化

- 基準版本：`0a0adc9`

每條 `Rule` 從哪裡來。有決策紀錄的不用再問；只有測試或程式佐證、可疑，而且會影響使用者的，才問使用者。

`clinic_memory.py`、`reminder_decision.py`、`persistence.py` 在 `src/next_is_you/`。測試名稱所在的檔案見 `test-mapping.md`。

## 後端

| Rule | 誰決定的 | 哪個測試或程式證實 |
|---|---|---|
| 開始叫號後，院方頁面滿 60 分鐘沒有變化時，必須結束追蹤 | #138 (服務負責人 2026-11-21)、#507 | `test_60_minutes_with_no_change_ends_the_visit_and_stops_the_reads` |
| 院方頁面沒有變化還不滿 60 分鐘時，不能結束追蹤 | #138、#507 | `test_60_minutes_with_no_change_ends_the_visit_and_stops_the_reads` |
| 院方頁面有任何一項變化時，必須重新計算 60 分鐘 | #138、#507 | `test_a_change_in_one_thing_alone_restarts_the_count` |
| 這一診還沒開始叫號時，不能因為頁面沒有變化而結束追蹤 | #138 | `test_a_clinic_that_has_not_called_is_never_ended` |
| 頁面上的號碼可能是上一診留下的時，不能因為頁面沒有變化而結束追蹤 | #138 | `test_a_page_frozen_from_an_earlier_session_never_ends_the_visit` |
| 讀不到院方頁面的期間，不能因為超過 60 分鐘而結束追蹤 | #138 (服務負責人 2026-11-25) | `test_unreadable_reads_never_end_the_visit_and_an_unchanged_page_does` |
| 恢復讀取後，頁面和 60 分鐘以前相同時，必須結束追蹤 | #138 (服務負責人 2026-11-25) | `test_unreadable_reads_never_end_the_visit_and_an_unchanged_page_does` |
| 恢復讀取後，距離上一次變化還不滿 60 分鐘時，不能結束追蹤 | #138 (服務負責人 2026-11-25) | `test_an_unchanged_page_after_a_short_outage_still_waits_out_the_hour` |
| 讀不到的期間頁面變過時，必須從讀到變化開始重新計算 60 分鐘 | #138 (服務負責人 2026-11-25) | `test_a_page_that_changed_during_an_outage_restarts_the_count` |
| 系統失去讀過的門診資料後，再看到叫號前不能結束追蹤 | #507 | `test_lost_clinic_memory_needs_a_new_call_and_then_a_new_hour` |
| 系統失去讀過的門診資料後，必須從再看到叫號開始重新計算 60 分鐘 | #507 | `test_lost_clinic_memory_needs_a_new_call_and_then_a_new_hour` |
| 因門診沒有變化而結束時，不能再向 LINE 送出任何通知 | #138 (服務負責人 2026-11-25) | `test_the_end_cancels_every_unsettled_reminder_and_sends_none` |
| 看診號碼同時也離開了候診名單時，必須以離開名單為結束原因 | #507 | `test_a_number_gone_on_the_same_read_ends_with_number_left_list` |
| 判斷門診沒有變化後，不能再向醫院讀取這個門診 | #138 | `test_60_minutes_with_no_change_ends_the_visit_and_stops_the_reads`、`test_a_quiet_clinic_is_not_read_again_and_answers_start_as_ended` |
| 結束的資料沒有存成功時，之後的檢查必須結束追蹤 | **沒有找到決策** | `test_a_reader_that_already_decided_still_ends_the_visit` |
