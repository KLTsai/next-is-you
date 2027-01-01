# 行為依據：停止追蹤

- 基準版本：`442584a`

每條 `Rule` 從哪裡來。有決策紀錄的不用再問；只有測試或程式佐證、可疑，而且會影響使用者的，才問使用者。

`visit_lifecycle.py`、`send_gate.py`、`worker.py` 在 `src/next_is_you/` 與 `src/`，`main.ts`、`two-press.ts` 在 `frontend/src/`。測試名稱所在的檔案見 `test-mapping.md`。

## 後端

| Rule | 誰決定的 | 哪個測試或程式證實 |
|---|---|---|
| 沒有 LINE 通知正在傳送時，停止後追蹤必須立刻結束 | `docs/END-REASONS.md` 的 `organizer_stopped` | `test_stop_ends_a_running_visit_with_no_send_in_flight`、`test_a_stopped_visit_answers_stopped` |
| 有 LINE 通知正在傳送時，必須等傳送有結果才結束追蹤 | ADR 0009、`docs/END-REASONS.md` 的 `organizer_stopped` | `test_stop_transitions_to_stopping_during_active_request_and_blocks_later_sends`、`test_a_stop_during_a_send_answers_stopping`；傳送到一半中斷的是 `test_tick_fails_after_finishing_a_stop` |
| 停止追蹤後，不能再送出新的 LINE 通知 | #160 決定的文字「已停止追蹤，不會再發新的 LINE 通知。」 | `test_close_wins_ordering_and_no_request_begins_after_close`、`test_stop_under_an_interruption_ends_the_visit_for_good`；沒有得到確認而會重送的是 `test_ending_a_visit_cancels_its_pending_and_unknown_reminders` |
| 停止一筆追蹤，不能改變其他追蹤 | **沒有找到決策** | `test_another_visits_reminders_are_not_cancelled` (進度通知)；草稿**只有程式**：`visit_lifecycle.py` 的 `stop` 只改這一筆 |
| LINE 通知暫停發送中，必須仍能停止追蹤 | #160、#505 | `test_stop_under_an_interruption_ends_the_visit_for_good`、`test_a_stop_during_a_send_on_a_changed_send_record_answers_stopping` |
| 停止因為 LINE 通知暫停發送而沒有完成時，恢復發送後必須完成 | `docs/END-REASONS.md`：暫停發送中，排程不結束追蹤 | `test_stop_with_a_message_left_in_flight_ends_the_visit_after_resume`、`test_a_stop_during_a_send_on_a_changed_send_record_answers_stopping` |
| LINE 通知的傳送還沒有結果前再停止一次，追蹤必須維持停止中 | #45、#104：重複停止的結果不變 | `test_stop_transitions_to_stopping_during_active_request_and_blocks_later_sends`、`test_stop_again_with_the_send_still_in_flight_writes_nothing` |
| 已結束的追蹤再停止，不能改變原本的結束原因 | #45、#104：重複停止的結果不變；ADR 0009：結束後不能改 | `test_stop_of_a_day_over_visit_answers_ended_and_keeps_its_reason`、`test_a_repeated_stop_answers_ended_and_writes_nothing` |
| 草稿不能停止 | #265 | `test_a_draft_answers_409`、`test_stop_of_a_draft_is_refused_and_writes_nothing` |
| 已刪除的追蹤不能停止 | #265 | `test_an_unknown_visit_answers_404`、`test_stop_of_an_unknown_visit_answers_nothing` |
| 停止的資料只儲存到一半時，追蹤最後仍必須結束 | 使用者 (2026-12-29：保留) | `test_stop_fails_after_closing_the_visit`；又停止一次的是 `test_stop_again_on_a_stopping_visit_ends_it_once_the_send_settled` |

## 前端

| Rule | 誰決定的 | 哪個測試或程式證實 |
|---|---|---|
| 還沒按停止追蹤時，必須說明停止後無法恢復 | #139 | `test_a_running_visit_is_named_with_the_agreed_words_through_its_stop` |
| 停止追蹤前，必須先向設定者確認 | #252 | `test_one_press_on_stop_sends_nothing_and_cancel_goes_back` |
| 連按兩下停止追蹤，不能算是確認 | #241、#252 | `test_a_quick_double_press_on_stop_sends_nothing` |
| 還在詢問時直接按 Enter，不能停止追蹤 | **沒有找到決策** (`main.ts` 的註解：按住 Enter 時不能按到「確定停止」) | `test_one_press_on_stop_sends_nothing_and_cancel_goes_back` |
| 放棄停止後，追蹤必須繼續 | #252 | `test_one_press_on_stop_sends_nothing_and_cancel_goes_back` |
| 還在詢問時更新資料，必須繼續詢問 | #252 | `test_one_press_on_stop_sends_nothing_and_cancel_goes_back` |
| 還在詢問時追蹤就結束了，不能再確定停止 | #252 | `test_the_confirm_step_goes_when_the_visit_stops_running_meanwhile` |
| 停止後，必須顯示這筆追蹤真正的結束原因 | ADR 0009、`docs/END-REASONS.md` | `test_a_running_visit_is_named_with_the_agreed_words_through_its_stop`、`test_stop_on_a_visit_the_day_already_ended_names_the_day_over` |
| 停止還沒有結果前，必須顯示正在處理 | **沒有找到決策** | `test_a_confirmed_stop_sends_once_and_shows_that_it_is_pending` |
| 停止還沒有結果前，不能再次送出停止 | **沒有找到決策** | `test_a_pending_stop_request_says_so_and_ignores_repeat_presses` |
| 停止要等 LINE 通知傳送完時，必須顯示停止中 | #160 | `test_stopping_a_running_visit_follows_it_until_it_has_stopped` |
| 停止完成後，不必重新整理頁面就必須看到追蹤已結束 | #192 | `test_visit_that_finishes_stopping_is_shown_without_a_reload` |
| 停止失敗時，必須提示沒有完成 | 使用者 (2026-12-29：保留，文字之後再改) | `test_a_stop_that_fails_says_so_on_its_card_and_can_be_pressed_again` |
| 停止失敗後，必須能再停止一次 | 使用者 (2026-12-29：保留) | `test_a_stop_that_fails_says_so_on_its_card_and_can_be_pressed_again` |
| 要停止的追蹤已經刪除時，必須說明找不到這筆追蹤 | **沒有找到決策** | **只有程式**：`main.ts` 的停止處理，與 `refusal-texts.js` 的 `visit_not_found` |

「只有程式」的目前結果，另外用 repo 外的臨時腳本執行確認過。那些腳本不是測試，也沒有留在 repo。

## 只問可疑的

每題回答「保留」「不是我要的」或「這是 bug」。

| 目前的行為 | 為什麼可疑 | 建議 | 使用者的決定 |
|---|---|---|---|
| 停止只儲存到一半時，畫面說「操作未完成，請重新載入後再試。」，但追蹤會在下一次檢查時結束 | 畫面說的和之後的結果相反 | 保留後端行為，`Rule` 只寫追蹤最後會結束，文字之後再改，記進地圖 | 保留 (2026-12-29) |
| 停止失敗時，畫面叫人重新載入，其實可以直接再按一次 | 叫設定者做不需要的事 | 保留，`Rule` 只寫要提示、可以再停止，不寫文字，記進地圖 | 保留，文字之後再改 (2026-12-29) |

## 看過但不寫進這份的行為

| 行為 | 為什麼 | 歸到哪裡 |
|---|---|---|
| 沒有登入、不是設定者、CSRF 不符、服務沒有發送閘門時被拒絕；頁面還沒更新而被拒絕時的說明 | 其他操作也一樣 | 操作權限與被拒絕時的說明 |
| 停止後才能開始另一筆追蹤，停止中的還不行 | 是開始追蹤的檢查 | 開始追蹤 |
| 結束滿 48 小時後刪除，還在傳送的先不刪除 | 每一種結束原因都一樣 | 刪除過期資料 |
| 停止時還沒送出的進度通知，記下取消的原因與時間 | 是發送紀錄的內容 | 傳送與重試 LINE 通知 |
| 停止時發現發送紀錄對不上，暫停發送並警示服務負責人 | 其他操作也一樣 | 暫停與恢復發送、給服務負責人的 LINE 警示 |
| 停止中每隔多久更新一次畫面，更新失敗時的說明，更新時保留焦點與表單內容 | 是背景更新畫面的行為 | 自動更新追蹤清單 |
| 已結束的卡片怎麼排列、收合，以及列出刪除時間 | 每一種結束原因都一樣 | 查看追蹤清單 |
| 停止後，需要處理的事項清掉哪些 | 是需要處理事項的規則 | 處理需要處理的事項 |
| 停止時記下門診多久沒有變化 | 每一種結束原因都一樣 | 自動結束追蹤 |
| 要停止的追蹤已經刪除時，畫面說「請重新載入」，但頁面已重新讀過 | 和「停止失敗時叫人重新載入」是同一個原因 | 地圖的「疑似 bug 與已知問題」 |
| 用沒有時區的時間停止會出錯 | 使用者做不出來 | 不寫 |
