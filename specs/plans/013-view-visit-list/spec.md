# 行為依據：查看追蹤清單

- 基準版本：`a6c2c8c`

每條 `Rule` 從哪裡來。有決策紀錄的不用再問；只有測試或程式佐證、可疑，而且會影響使用者的，才問使用者。

`worker.py` 在 `src/`，`visit_view.py`、`persistence.py`、`progress_links.py` 在 `src/next_is_you/`，`main.ts`、`visit-state.js`、`dashboard-projection.js` 在 `frontend/src/`。測試名稱所在的檔案見 `test-mapping.md`。

## 後端

| Rule | 誰決定的 | 哪個測試或程式證實 |
|---|---|---|
| 每一位設定者都必須看到全部的追蹤 | **沒有找到決策** | **只有程式**：`persistence.py` 的 `organizer_visits` |
| 後建立的追蹤必須列在前面 | **沒有找到決策** | **只有程式**：`persistence.py` 的 `organizer_visits`；`test_one_item_per_visit_in_row_order_with_its_recipients` 只證實不再重新排列 |
| 每筆追蹤只能提供目前的狀態可以做的動作 | #359、ADR 0009 | `test_a_visit_carries_the_actions_its_card_offers` |
| 門診必須用診間與醫師稱呼 | #437 | `test_a_clinic_is_named_the_way_the_picker_names_it` |
| 追蹤必須附上醫院官方的看診進度網址 | #45 | `test_a_row_becomes_the_item_the_organizer_page_reads`、`test_progress_link_catalog_is_limited_to_fixed_https_hospitals` |
| 讀到看診進度後，必須列出已叫最大號與檢查時間 | `GLOSSARY.md` (已叫最大號) | `test_a_row_becomes_the_item_the_organizer_page_reads` |
| 還沒讀過看診進度時，不能列出已叫最大號與檢查時間 | **沒有找到決策** | `test_organizer_reads_eligible_roster_and_creates_draft_with_auth_and_csrf` |
| 讀不到已叫最大號時，必須列出原因，並保留上次讀到的已叫最大號 | **沒有找到決策** | `test_the_visit_list_carries_the_visit_day_card_reasons` 證實原因；保留上次的號碼 **只有程式**：`persistence.py` 的 `organizer_visits` |
| 訊息傳送結果必須分別列出 LINE 收下與需要留意的進度通知 | **沒有找到決策** | `test_a_cancellation_is_recorded_with_its_cause_and_time_and_not_shown`；沒有回覆是否收到算需要留意 **只有程式**：`persistence.py` 的 `organizer_visits` |
| 因為有更急的或已經過時而沒有送出的進度通知，不能算進訊息傳送結果 | #294 | `test_a_cancellation_is_recorded_with_its_cause_and_time_and_not_shown`、`test_skipped_reminders_hold_their_kind_and_never_count_or_send` |
| 已結束的追蹤必須列出清除時間，是結束後 48 小時 | `GLOSSARY.md` | `test_an_ended_visit_carries_the_time_it_will_be_deleted` |

## 前端

| Rule | 誰決定的 | 哪個測試或程式證實 |
|---|---|---|
| 草稿、進行中與已結束的追蹤必須分開列出，並標出各有幾筆 | #252 | `running and ended visits are listed apart, drafts in neither`、`test_the_running_list_counts_only_running_visits` |
| 沒有追蹤時，必須說明草稿與進行中是空的，不能列出已結束 | **沒有找到決策** | **只有程式**：`main.ts` 的 `endedSectionMarkup`、`renderDashboard` |
| 打開頁面時，已儲存草稿必須收合，已結束必須展開 | **沒有找到決策** | `test_ended_visits_sit_in_their_own_section_and_collapse_to_a_count`；草稿收合 **只有程式**：`main.ts` 的 `draftsCollapsed` |
| 已儲存草稿與已結束必須可以展開與收合 | **沒有找到決策** | `test_ended_visits_sit_in_their_own_section_and_collapse_to_a_count` |
| 更新資料後，必須維持原本的展開或收合 | **沒有找到決策** | `test_ended_visits_sit_in_their_own_section_and_collapse_to_a_count` |
| 追蹤的卡片必須用中文列出看哪一診與看診號碼 | #437 | `test_a_card_names_its_department_and_session_in_chinese` |
| 醫院的科別清單沒有這一科時，必須列出保存的科別代碼 | #437 | `test_a_department_missing_from_the_hospital_list_is_shown_as_stored` |
| 卡片標題換行時，不能把醫師的名字拆成兩行 | **沒有找到決策** | `test_a_card_heading_never_breaks_inside_the_doctors_name` |
| 卡片必須列出最近檢查的時間、已叫最大號與來源狀態 | `GLOSSARY.md` (已叫最大號) | `test_a_running_visit_shows_the_highest_called_on_its_card`、`a usable read with no reason says it is checked once` |
| 讀不到已叫最大號時，卡片必須說明原因 | **沒有找到決策** | `every other source status and reason pair keeps both parts`、`test_running_visit_card_tells_why_the_source_is_unavailable` |
| 卡片上的時間必須是臺灣時間，不能跟著瀏覽器的時區改變 | **沒有找到決策** | `the deletion time is shown in Taipei time`、`test_the_deletion_time_is_shown_in_taipei_time` |
| 卡片必須列出訊息傳送的結果 | **沒有找到決策** | **只有程式**：`main.ts` 的 `visitCard` |
| 卡片必須可以在新分頁開啟醫院官方的看診進度 | #45 | `official API links render as safe external links for both hospitals` |
| 卡片只能提供目前的狀態可以做的動作 | #359 | `test_every_card_offers_only_its_own_actions` |
| 已結束的卡片必須說明結束的原因，不能再有狀態標示與按鈕 | ADR 0009、#359 | `test_every_card_offers_only_its_own_actions`、`test_a_day_over_visit_shows_its_own_sentence`、`test_a_visit_whose_number_left_the_list_says_so_and_asks_for_no_correction`、`test_a_visit_whose_clinic_went_quiet_says_so_and_asks_for_no_correction` |
| 更新失敗時，必須說明服務不可用，並保留清單與正在填的內容 | **沒有找到決策** | `test_a_failed_refresh_says_so_and_the_next_refresh_works` |
| 服務恢復後再更新一次，更新失敗的說明必須消失 | **沒有找到決策** | `test_a_failed_refresh_says_so_and_the_next_refresh_works` |
| 頁面不能超出畫面的寬度 | #432 | `test_the_dashboard_fits_the_screen_width_with_no_clipped_control` |
| 通知名單的標題與停止追蹤的按鈕不能換行 | **沒有找到決策** | `test_a_running_visit_is_named_with_the_agreed_words_through_its_stop` |
| 卡片的通知對象不能多出一條分隔線 | **沒有找到決策** | `test_the_recipient_list_adds_no_divider_inside_its_field` |
| 頁面必須說明這不是醫院的官方服務 | **沒有找到決策** | `${page} footer says the service is not an official hospital service` |
