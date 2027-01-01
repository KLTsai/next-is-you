# 行為依據：自動更新追蹤清單

- 基準版本：`a6c2c8c`

每條 `Rule` 從哪裡來。有決策紀錄的不用再問；只有測試或程式佐證、可疑，而且會影響使用者的，才問使用者。

`main.ts`、`visits-poller.js` 在 `frontend/src/`。測試名稱所在的檔案見 `test-mapping.md`。

## 前端

| Rule | 誰決定的 | 哪個測試或程式證實 |
|---|---|---|
| 有停止中的追蹤時，必須自動更新，間隔逐次加倍，最多 60 秒 | #192 | `test_a_stuck_stopping_visit_is_polled_after_2_4_8_16_32_60_60_seconds_with_one_request_each` |
| 沒有停止中的追蹤時，不能自動更新 | #192 | `no timer runs while no visit is stopping`、`a stopping visit that finished ends the polling and resets the waits` |
| 又停止一筆追蹤時，間隔必須從 2 秒重新開始 | #192 | `test_pressing_stop_starts_the_waits_again_at_2_seconds` |
| LINE 通知暫停發送時，每次更新必須間隔 60 秒 | #192 | `test_during_a_send_interruption_every_wait_is_60_seconds` |
| 看不到頁面時，不能自動更新 | #192 | `test_a_hidden_page_sends_nothing_and_polls_at_once_when_shown_again`、`a page that opens hidden does not start a timer` |
| 回到頁面時，必須立刻更新一次 | #192 | `test_shown_again_after_a_family_member_was_removed_elsewhere_the_list_drops_them` |
| 上一次更新還沒有結果時，不能再送出一次 | #192 | `one poll at a time: shown again during a poll adds none` |
| 自動更新失敗時，必須說明會自動重試，並保留卡片繼續更新 | #192 | `test_a_failed_poll_shows_the_notice_the_waits_go_on_and_the_next_success_clears_it` |
| 有停止中的追蹤時，按下更新失敗也必須說明會自動重試 | **沒有找到決策** | `test_rehearsal_stop_shows_stopping_while_fake_line_request_is_in_flight` |
| 自動更新時登入已過期，必須回到登入畫面，不能再更新 | **沒有找到決策** | `test_a_background_poll_answering_401_signs_the_page_out` |
| 自動更新必須帶來最新的暫停發送狀態 | #192、`GLOSSARY.md` | `test_the_paused_state_arrives_with_the_visits_list_and_costs_no_request` |
| 自動更新不能改變正在輸入的文字與輸入位置 | #182 | `test_typing_across_repaints_keeps_every_character_and_the_caret` |
| 自動更新不能清掉表單已填的內容 | #182 | `test_choices_survive_repaints`、`test_a_doctor_chosen_from_the_published_clinics_survives_repaints` |
| 還在選字時不能更新畫面，選好字後必須更新 | #182 | `test_a_word_being_composed_keeps_its_candidates_across_polls` |
| 打開月曆或選單時不能更新畫面，關上後必須更新 | #182 | `test_calendar_stays_open_while_a_visit_is_stopping`、`test_dropdown_stays_open_while_a_visit_is_stopping`、`test_calendar_stays_open_when_the_visit_finishes_stopping` |
| 追蹤沒有變化時，自動更新不能打斷還沒打完的日期 | #182 | `test_half_typed_date_is_kept_while_a_visit_is_stopping` |
| 自動更新不能移走停止追蹤的詢問 | **沒有找到決策** | `test_the_confirm_step_keeps_its_focus_through_a_background_repaint` |
| 自動更新不能捲動畫面 | #182 | `test_slow_scrolling_with_a_focused_field_is_never_pulled_back`、`test_a_focused_field_that_is_off_screen_does_not_move_the_page` |
| 自動更新不能蓋掉後來操作的結果 | **沒有找到決策** | `test_a_stop_that_finishes_leaves_the_outcome_of_a_later_action` |
