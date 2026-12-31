# 行為依據：進度通知規則：已報到的家人

- 基準版本：`df96646`

每條 `Rule` 從哪裡來。有決策紀錄的不用再問；只有測試或程式佐證、可疑，而且會影響使用者的，才問使用者。

`reminder_decision.py` 在 `src/next_is_you/`。測試名稱所在的檔案見 `test-mapping.md`。

## 後端

| Rule | 誰決定的 | 哪個測試或程式證實 |
|---|---|---|
| 已報到而前面超過 8 人時，必須告知已報到與前面大約幾人 | #136、#329 | `test_a_checked_in_number_is_told_how_many_people_are_ahead` |
| 前面剩 8 人以下時，必須通知可以開始往診間走 | #136、#329 | `test_getting_close_comes_at_8_people_ahead_and_almost_turn_at_5` |
| 前面剩 5 人以下時，必須通知快輪到了 | #136、#329 | `test_getting_close_comes_at_8_people_ahead_and_almost_turn_at_5`、`test_each_reminder_is_sent_once_while_the_queue_moves_up_and_down` |
| 看診號碼列在預計叫號時，不論前面還有幾人，都必須通知快輪到了 | #136、#329 | `test_a_number_listed_in_expected_calls_is_almost_turn_whatever_is_ahead` |
| 前面的人數只能算號碼較小、已報到或看診中的看診號碼 | #136 | `test_people_ahead_are_the_checked_in_and_being_seen_numbers_below_the_patients` |
| 知道已叫最大號時，進度通知必須寫出已叫最大號 | #329 | `test_the_checked_in_text_names_the_highest_called_only_when_the_read_has_one`、`test_getting_close_names_the_highest_called_when_the_read_has_one`、`test_getting_close_comes_at_8_people_ahead_and_almost_turn_at_5` |
| 同時符合好幾種進度通知時，只能發最接近看診的一則 | #136、#329 | `test_checking_in_with_4_people_ahead_sends_only_the_last_reminder` |
| 還沒報到的看診號碼，不能收到已報到的進度通知 | #136 | `test_a_number_that_is_not_checked_in_gets_none_of_them` |
| 已經在看診的看診號碼，不能再收到已報到的進度通知 | #136、#249 | `test_a_number_being_seen_gets_none_of_the_checked_in_reminders` |
| 院方頁面沒有列出這個看診號碼時，不能發已報到的進度通知 | **沒有找到決策** | `test_a_number_the_page_does_not_list_gets_none_of_them` |
| 院方頁面沒有列出任何看診號碼時，不能當成前面沒有人 | #136 (2026-11-22) | `test_a_read_that_lists_no_numbers_sends_nothing_from_people_ahead` |
| 進度通知不能只依目前燈號決定 | #329 | `test_the_current_light_alone_never_triggers_a_reminder` |
| 門診開始叫號前，不能發已報到的進度通知 | #136 (2026-11-22) | `test_a_number_checked_in_before_the_clinic_calls_is_told_once_it_has` |
| 門診開始叫號後，必須依當時前面的人數通知叫號前就報到的看診號碼 | #136 (2026-11-22)、#165 | `test_a_number_checked_in_before_the_clinic_calls_is_told_once_it_has` |
| 開始叫號後目前燈號變成空白時，不能發已報到的進度通知 | #136 (2026-11-22)、#329 | `test_no_reminder_is_sent_while_the_page_is_blank_after_a_call` |
| 目前燈號恢復後，必須再依前面的人數通知 | #329 | `test_no_reminder_is_sent_while_the_page_is_blank_after_a_call` |
| 讀到的院方頁面不是最新的，仍必須依它通知 | `GLOSSARY.md` 的 Read verdict：較早讀到的頁面仍保留內容 | `test_a_stale_read_is_stored_stale_and_still_owes_the_checked_in_reminder` |
| 依報到順序看診的診，前面超過 8 人時，必須告知已報到與前面大約幾人 | #136、#167 | `test_people_ahead_are_the_patients_check_in_minus_the_clinics_position` |
| 依報到順序看診的診，前面剩 8 人以下時，必須通知可以開始往診間走 | #136、#167 | `test_getting_close_and_almost_turn_follow_the_people_ahead` |
| 依報到順序看診的診，前面剩 5 人以下時，必須通知快輪到了 | #136、#167 | `test_getting_close_and_almost_turn_follow_the_people_ahead`、`test_a_patient_ahead_of_the_clinic_is_not_told_a_negative_count` |
| 依報到順序看診的診，看診號碼列在預計叫號時，不論前面還有幾人，都必須通知快輪到了 | #136、#167 | `test_a_number_in_the_expected_calls_is_almost_turn_whatever_is_ahead` |
| 依報到順序看診的診，叫敬老號時，必須用診間最後顯示的報到順序計算前面的人數 | #136、#167 | `test_a_senior_read_counts_from_the_last_known_check_in_position` |
| 依報到順序看診的診，不知道診間看到報到順序幾號，也沒有列在預計叫號時，不能發已報到的進度通知 | 使用者 (2026-12-31：維持不發) | `test_a_senior_read_with_no_known_check_in_position_owes_nothing` |
| 依報到順序看診的診，還不能確定這一診已開始叫號時，不能發已報到的進度通知 | #167 | `test_a_check_in_order_clinic_whose_position_never_moved_sends_nothing` |
| 依報到順序看診的診，已經在看診的看診號碼，不能再收到已報到的進度通知 | #167、#249 | `test_a_number_being_seen_in_a_check_in_order_clinic_sends_none` |
| 依報到順序看診的診，公告的開診時間前，不能發已報到的進度通知 | #167：公告的開診時間前什麼都不發 | **只有程式**：`reminder_decision.py` 的 `_check_in_order_due`；測試只檢查還沒報到的看診號碼 |

全部 `Rule` 的目前結果，另外用 repo 外的臨時腳本執行確認過。那些腳本不是測試，也沒有留在 repo。

## 只問可疑的

每題回答「保留」「不是我要的」或「這是 bug」。

| 目前的行為 | 為什麼可疑 | 建議 | 使用者的決定 |
|---|---|---|---|
| 依報到順序看診的診，開始叫號後目前燈號變成空白時，仍會發「快輪到了，請回到診間門口等候」 | #136 (2026-11-22) 決定空白時已報到的進度通知都不發，並註明 #167 也適用 | 這是 bug，不寫成 `Rule`，記進地圖 | 這是 bug (2026-12-31) |
| 依報到順序看診的診，看診號碼已經列在預計叫號，但不知道診間看到報到順序幾號時，什麼通知都不發 | #136 決定列在預計叫號就要通知快輪到了，#167 寫明依報到順序看診的診也適用 | 這是 bug，不寫成 `Rule`，記進地圖 | 這是 bug (2026-12-31) |

## 看過但不寫進這份的行為

| 行為 | 為什麼 | 歸到哪裡 |
|---|---|---|
| 每種進度通知只發一次；沒有發出的種類也算已發過；每人最多 8 則 | 每一種進度通知都一樣 | 進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知 |
| 還沒送出的進度通知，依最新讀到的進度取消或改寫文字 | 每一種進度通知都一樣 | 進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知 |
| 還沒報到時請家人報到、已經叫過、診間正在叫、可能已經叫過 | 對象是還沒報到的看診號碼 | 進度通知規則：還沒報到的家人 |
| 連續讀不到、讀到別的診，以及號碼從來沒出現過時的通知 | 不是已報到的結果 | 進度通知規則：讀不到看診進度 |
| 已報到的看診號碼離開清單後通知並結束追蹤 | 是結束追蹤的原因 | 自動結束追蹤 |
| 哪個號碼能當成已叫最大號；上一診留下的號碼與報到順序不使用 | 是讀取與記憶的規則，這裡只用結果 | 記住已叫最大號與診間狀態、讀取看診進度 |
| 送出失敗後重送 | 每一種 LINE 通知都一樣 | 傳送與重試 LINE 通知 |
| 前面 5 人以下時，沒有發出的已報到通知文字是「前面約 0 人」 | 這則不會發出，使用者看不到 | 不寫 |
