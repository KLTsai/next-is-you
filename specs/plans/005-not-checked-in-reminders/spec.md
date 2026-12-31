# 行為依據：進度通知規則：還沒報到的家人

- 基準版本：`30e691f`

每條 `Rule` 從哪裡來。有決策紀錄的不用再問；只有測試或程式佐證、可疑，而且會影響使用者的，才問使用者。

測試名稱所在的檔案見 `test-mapping.md`。

## 後端

| Rule | 誰決定的 | 哪個測試或程式證實 |
|---|---|---|
| 還沒報到，已叫最大號離看診號碼 10 號以內時，必須通知先報到 | #136、#166 | `test_a_number_not_checked_in_is_told_it_will_be_called_soon` |
| 還沒報到，已叫最大號離看診號碼超過 10 號時，不能發進度通知 | #136、#166 | `test_check_in_soon_is_within_10_below_and_passed_is_past_the_number` |
| 還沒報到，已叫最大號超過看診號碼時，必須通知已經叫過 | #136、#166 | `test_a_number_the_clinic_has_called_past_is_told_to_check_in_now` |
| 通知過快叫到了，之後叫過了仍沒報到，必須再通知已經叫過 | #166 | `test_each_of_them_is_sent_once_and_a_later_read_sends_the_next` |
| 上一次讀到還沒報到，這次已經在看診時，必須通知診間正在叫 | #136 (2026-11-21)、#166 | `test_being_seen_on_a_number_last_read_as_not_checked_in_sends_one_message` |
| 第一次讀到就已經在看診時，不能通知診間正在叫 | #136 (2026-11-21)、#166 | `test_being_seen_sends_nothing_without_a_not_checked_in_read_before` |
| 報到過的看診號碼開始看診時，不能通知診間正在叫 | #136 (2026-11-21)、#166 | `test_being_seen_on_a_checked_in_number_sends_nothing` |
| 讀到還沒報到之後，中間有一次讀不到狀態，開始看診時仍必須通知診間正在叫 | #166：每次讀到的頁面有列出號碼才更新狀態 | `test_a_failed_read_keeps_the_status` |
| 上一次的頁面沒有列出這個看診號碼時，開始看診不能通知診間正在叫 | #166：上一次讀到的必須是還沒報到 | `test_a_read_that_lists_numbers_without_the_patients_forgets_the_status` |
| 開始叫號前讀到還沒報到，開始看診時也必須通知診間正在叫 | #166：開始叫號前讀到的狀態也要記 | `test_a_skipped_read_that_lists_the_number_records_its_status` |
| 還沒報到的看診號碼被標示成已叫最大號，但不能確定是否叫過時，必須通知可能已經叫過 | #487 | `test_a_number_labelled_highest_called_may_have_been_called` |
| 目前燈號變成空白後，標示的已叫最大號是還沒報到的看診號碼時，仍必須通知可能已經叫過 | #487：目前燈號是別的號碼或空白 | `test_a_blank_light_after_the_last_call_still_may_have_been_called` |
| 標示的已叫最大號是別的看診號碼時，不能通知可能已經叫過 | #487 | `test_the_may_have_been_called_message_needs_every_condition` |
| 看診號碼還列在預計叫號時，不能通知可能已經叫過 | #487 | `test_the_may_have_been_called_message_needs_every_condition` |
| 目前燈號就是這個看診號碼時，不能通知可能已經叫過 | #487 | `test_the_may_have_been_called_message_needs_every_condition` |
| 已報到的看診號碼，不能通知可能已經叫過 | #487 | `test_the_may_have_been_called_message_needs_every_condition` |
| 同時符合快叫到了與可能已經叫過時，只能通知可能已經叫過 | #487 | `test_may_have_been_called_is_more_urgent_than_check_in_soon` |
| 已經叫過、診間正在叫、可能已經叫過，只能通知其中一則 | #166、#487 | `test_after_the_passed_kind_the_label_and_a_later_call_send_nothing` |
| 不知道已叫最大號時，不能只依目前燈號通知還沒報到的家人 | #329：目前燈號不能單獨觸發；ADR 0003 | `test_no_highest_called_sends_neither` |
| 院方頁面沒有列出這個看診號碼時，不能通知已經叫過 | **沒有找到決策** | `test_a_number_the_page_does_not_list_gets_neither` |
| 院方頁面沒有列出任何看診號碼時，不能當成還沒報到 | #136 (2026-11-22) | `test_a_read_that_lists_no_numbers_gets_neither` |
| 門診開始叫號前，不能依上一診留下的已叫最大號通知 | #136、#487 | `test_a_page_frozen_from_an_earlier_session_sends_neither` |
| 目前燈號變成空白時，不能通知快叫到了或已經叫過 | #136 (2026-11-22)：空白時什麼都不發 | **只有程式**：`src/next_is_you/reminder_decision.py` 的 `_owed` |
| 依報到順序看診的診，還沒報到時，必須請家人盡早報到 | #136、#167 | `test_a_number_not_checked_in_is_told_once_the_clinic_calls_by_check_in_order` |
| 依報到順序看診的診，院方頁面沒有列出這個看診號碼時，也必須請家人盡早報到 | #167 | `test_the_check_in_order_reminder_is_sent_when_the_page_does_not_list_the_number` |
| 依報到順序看診的診，開始叫號前，就必須請家人盡早報到 | #136 (2026-11-22)、#167 | `test_the_check_in_order_reminder_may_come_before_the_clinic_calls` |
| 依報到順序看診的診，公告的開診時間前，不能請家人報到 | #167 | `test_nothing_is_sent_before_the_sessions_published_start` |
| 依報到順序看診的診，不能通知快叫到了或已經叫過 | #136、#167 | `test_a_check_in_order_clinic_never_sends_a_or_b` |
| 依報到順序看診的診，看診號碼報到過之後，不能再請家人報到 | #454 | `test_a_check_in_is_remembered_after_reads_that_leave_the_number_out` |

## 只問可疑的

沒有要問的行為。和決策逐條比對過，現在的行為都符合。

## 看過但不寫進這份的行為

| 行為 | 為什麼 | 歸到哪裡 |
|---|---|---|
| 還沒報到但已列在預計叫號，已叫最大號無法確認時收不到通知 | 已經是地圖上的問題，不寫成 `Rule` | `specs/legacy-map.md` 的問題清單 |
| 每種只發一次；每人最多 8 則；過時的進度通知取消或改寫 | 每一種進度通知都一樣 | 進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知 |
| 連續讀不到、號碼從來沒出現過 | 不是還沒報到的結果 | 進度通知規則：讀不到看診進度 |
| 還沒報到的看診號碼離開清單後通知並結束追蹤 | 是結束追蹤的原因 | 自動結束追蹤 |
| 開始追蹤時讀到的狀態也算數 | 是開始追蹤時的讀取 | 開始追蹤 |
| 哪個號碼能當成已叫最大號，上一診留下的號碼怎麼排除 | 是讀取與記憶的規則，這裡只用結果 | 讀取看診進度、記住已叫最大號與診間狀態 |
