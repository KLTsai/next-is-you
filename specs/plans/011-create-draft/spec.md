# 行為依據：建立草稿

- 基準版本：`5815fc5`

每條 `Rule` 從哪裡來。有決策紀錄的不用再問；只有測試或程式佐證、可疑，而且會影響使用者的，才問使用者。

`worker.py` 在 `src/`，`persistence.py` 在 `src/next_is_you/`，`main.ts`、`setup-form.js` 在 `frontend/src/`。測試名稱所在的檔案見 `test-mapping.md`。

## 後端

| Rule | 誰決定的 | 哪個測試或程式證實 |
|---|---|---|
| 建立草稿時，必須存下設定者填的內容 | `GLOSSARY.md` (Visit) | `test_organizer_reads_eligible_roster_and_creates_draft_with_auth_and_csrf` |
| 還沒選門診時，必須可以先存成待選門診 | #150、`GLOSSARY.md` (待選門診) | `test_a_clinic_to_be_chosen_is_saved_updated_and_listed_as_null` |
| 建立草稿時，不能向醫院讀取資料 | #370 | `test_saving_editing_and_correcting_an_evening_draft_read_no_schedule` |
| 草稿的內容不能缺少 | **沒有找到決策** | **只有程式**：`worker.py` 的 `_visit_input`；通知對象是空的由 `test_a_saved_draft_edit_keeps_exactly_the_selected_recipients` 證實 |
| 看診號碼必須是 1 以上的整數 | **沒有找到決策** | **只有程式**：`worker.py` 的 `_visit_input` |
| 醫院必須是系統支援的醫院 | #128、#45 | `test_unsupported_hospital_is_refused_on_every_draft_path_with_no_write`、`test_unknown_hospital_id_is_rejected_on_every_accepting_path_with_no_write` |
| 通知對象只能是可以收 LINE 通知的人 | `GLOSSARY.md` (Recipient) | `test_server_side_roles_and_selection_require_active_enrollment_and_consent`、`test_organizer_can_withdraw_recipient_from_roster_and_block_future_sends` |
| 一筆草稿的通知對象不能超過 50 位 | **沒有找到決策** | **只有程式**：`worker.py` 的 `_visit_input` |

## 前端

| Rule | 誰決定的 | 哪個測試或程式證實 |
|---|---|---|
| 草稿建立完成後，必須說明這時還沒開始追蹤 | #457 | `test_the_outcome_of_saving_a_new_draft_is_in_view` |
| 草稿建立完成後，已儲存草稿必須列出這一筆 | #24 | `test_saving_a_draft_shows_the_result_and_keeps_the_scroll_position` |
| 草稿建立完成後，表單必須清空 | #24 | `test_saving_a_draft_shows_the_result_and_keeps_the_scroll_position` |
| 草稿建立完成後，畫面不能跳到別的位置 | #457 | `test_saving_a_draft_shows_the_result_and_keeps_the_scroll_position` |
| 儲存處理中，必須顯示正在儲存 | **沒有找到決策** | **只有程式**：`main.ts` 的 `formMarkup` |
| 儲存處理中，不能再儲存一次 | **沒有找到決策** | **只有程式**：`main.ts` 的 `formMarkup` |
| 必填的內容沒有填完時，不能儲存 | **沒有找到決策** | `test_a_save_the_form_refuses_takes_away_the_failure_of_the_last_save` |
| 看診號碼必須是 1 到 999999 的整數 | **沒有找到決策** | **只有程式**：`main.ts` 的 `formMarkup` |
| 選了已過的看診日期，還沒儲存時就必須說明 | #277 | `test_a_submitted_past_date_says_it_is_past_once` |
| 看診日期已過時，不能儲存 | #115、#277 | `a visit date before today is an error, today and later are allowed`、`test_a_submitted_past_date_says_it_is_past_once` |
| 表單的通知對象只能列出可以收 LINE 通知的人 | `GLOSSARY.md` (Recipient) | **只有程式**：`main.ts` 的 `recipientChoices` |
| 儲存失敗時，必須提示沒有完成 | **沒有找到決策** | `test_a_failed_save_says_so_and_the_next_save_works` |
| 儲存失敗時，必須保留填好的內容 | **沒有找到決策** | `test_a_failed_save_says_so_and_the_next_save_works` |
| 儲存失敗後，必須可以再儲存 | **沒有找到決策** | `test_a_failed_save_says_so_and_the_next_save_works` |
| 再次操作後，不能留著上一次儲存失敗的警示 | #457 | `test_a_save_the_form_refuses_takes_away_the_failure_of_the_last_save` |
| 更新資料時，不能清掉還沒儲存的內容 | **沒有找到決策** | **只有程式**：`main.ts` 的 `rememberFormValues` |
| 還沒儲存的新草稿必須可以一次清除 | **沒有找到決策** | **只有程式**：`main.ts` 的 `formMarkup` |
| 用鍵盤移動時，必須標示停在表單的哪一個欄位 | #437 | `test_the_date_field_keeps_one_focus_ring_on_each_of_its_keyboard_stops`、`test_the_forms_selects_look_like_its_inputs_on_keyboard_focus` |
