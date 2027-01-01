# 行為依據：自動結束追蹤：看診號碼離開候診名單

- 基準版本：`0a0adc9`

每條 `Rule` 從哪裡來。有決策紀錄的不用再問；只有測試或程式佐證、可疑，而且會影響使用者的，才問使用者。

`reminder_decision.py`、`visit_lifecycle.py`、`persistence.py` 在 `src/next_is_you/`。測試名稱所在的檔案見 `test-mapping.md`。

## 後端

| Rule | 誰決定的 | 哪個測試或程式證實 |
|---|---|---|
| 看診號碼列出過，之後連續 2 次讀到的名單都沒有它時，必須結束追蹤 | #169；名單空了的情況**沒有找到決策**，依據是 #138 的觀察 (門診看到最後名單會清空) | `test_two_reads_without_the_number_send_one_message_and_end_the_visit`、`test_a_skipped_read_of_this_session_can_end_the_visit`；名單空了**只有程式**：`reminder_decision.py` 的 `_listed_absent_reads` |
| 只有 1 次讀到的名單沒有看診號碼時，不能結束追蹤 | #169 | `test_one_absent_read_does_not_end_the_visit` |
| 看診號碼又出現在名單上時，必須重新計算沒有列出的次數 | #169 (連續 2 次) | `test_one_absent_read_does_not_end_the_visit` |
| 名單沒有看診號碼，但目前燈號或預計叫號是它時，不能算成沒有列出 | **沒有找到決策** | **只有程式**：`reminder_decision.py` 的 `_listed_absent_reads` |
| 沒有讀到這一診的名單時，不能算成沒有列出 | #169 (服務負責人 2026-11-22)、`docs/END-REASONS.md` | `test_a_read_that_proves_nothing_never_counts_as_absent`、`test_one_fetch_handed_out_twice_is_one_read`；讀不到與還不到讀取時間**只有程式**：`reminder_decision.py` 的 `decide_reminders` |
| 中間沒有讀到這一診的名單時，不能重新計算沒有列出的次數 | **沒有找到決策** | **只有程式**：`reminder_decision.py` 的 `_listed_absent_reads` |
| 這一診還沒開始叫號時，不能因為名單沒有看診號碼而結束追蹤 | `docs/END-REASONS.md` | `test_a_read_that_proves_nothing_never_counts_as_absent`、`test_a_check_in_order_clinic_whose_position_never_moved_sends_nothing` |
| 從來沒有列出過的看診號碼，不能當成離開名單 | #169 (和從來沒有看到的文字分開) | `test_a_number_never_listed_is_not_reported_as_gone` |
| 報到過的看診號碼離開名單時，必須通知到診間確認 | #169 | `test_two_reads_without_the_number_send_one_message_and_end_the_visit` |
| 沒有報到過的看診號碼離開名單時，必須通知向櫃台確認 | #169 | `test_two_reads_without_the_number_send_one_message_and_end_the_visit` |
| 已經收到快輪到了的通知對象，不能再收到離開名單的通知 | #169 | `test_a_checked_in_number_already_told_almost_turn_ends_silently` |
| 其他通知對象收到過快輪到了時，沒收到的人仍必須收到離開名單的通知 | `docs/END-REASONS.md` (每位通知對象分開判斷) | **只有程式**：`reminder_decision.py` 的 `_left_list` |
| LINE 沒有回覆是否收到快輪到了時，仍必須發離開名單的通知 | `docs/END-REASONS.md` (LINE 沒有收下才發) | `test_ending_cancels_every_other_unsettled_reminder_with_the_end_reason` |
| 因離開名單而結束時，不能再送出其他還沒有結果的進度通知 | #169 (服務負責人 2026-11-25) | `test_ending_cancels_every_other_unsettled_reminder_with_the_end_reason` |
| 追蹤結束後，LINE 沒有回覆是否收到的離開名單通知必須再送一次 | #169 (服務負責人 2026-11-25) | `test_the_final_message_is_retried_with_its_key_after_the_visit_ended` |
| LINE 已經收下的離開名單通知，不能再發 | #169 (只發一次) | `test_a_number_once_shown_checked_in_is_never_told_to_check_in` |
| 到了看診日的 23:59，不能再送出離開名單的通知 | #169 (服務負責人 2026-11-25) | `test_an_owed_final_message_is_given_up_at_the_cutoff` |
