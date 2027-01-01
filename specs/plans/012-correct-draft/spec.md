# 行為依據：修正草稿

- 基準版本：`5815fc5`

每條 `Rule` 從哪裡來。有決策紀錄的不用再問；只有測試或程式佐證、可疑，而且會影響使用者的，才問使用者。

`worker.py` 在 `src/`，`persistence.py`、`send_gate.py`、`visit_lifecycle.py` 在 `src/next_is_you/`，`main.ts`、`setup-form.js` 在 `frontend/src/`。測試名稱所在的檔案見 `test-mapping.md`。

## 後端

| Rule | 誰決定的 | 哪個測試或程式證實 |
|---|---|---|
| 開啟修正時，必須帶入這一筆原本的看診號碼 | #11 | `test_correction_patient_number_is_single_visit_authorized_csrf_protected_data` |
| 修正後，草稿必須改成設定者新填的內容 | #280 (只留下新選的通知對象) | `test_a_saved_draft_edit_keeps_exactly_the_selected_recipients`、`test_a_clinic_to_be_chosen_is_saved_updated_and_listed_as_null` |
| 開啟修正與儲存修正時，不能向醫院讀取資料 | #370 | `test_saving_editing_and_correcting_an_evening_draft_read_no_schedule` |
| 修正成別的門診後，不能再列出原門診的問題 | #394 (服務負責人 2026-12-08) | `test_changing_which_clinic_the_visit_is_for_clears_its_reasons`、`test_picking_the_clinic_clears_the_reason` |
| 新的門診存不進去時，必須保留原門診的問題 | #394 | `test_the_setup_change_and_the_clear_are_one_write` |
| 修正後仍是同一個門診時，必須保留這個門診的問題 | #394 (服務負責人 2026-12-08) | `test_saving_the_same_clinic_keeps_the_reasons` |
| 修正成別的門診時，不能清除和原門診無關的問題 | #137 | `test_a_setup_change_clears_that_visit_s_reasons_about_its_clinic` |
| 修正後的內容不符合草稿的規定時，不能儲存 | #128、#45 | `test_unsupported_hospital_is_refused_on_every_draft_path_with_no_write`、`test_unknown_hospital_id_is_rejected_on_every_accepting_path_with_no_write`、`test_a_saved_draft_edit_keeps_exactly_the_selected_recipients`；看診號碼是 0 **只有程式**：`worker.py` 的 `_visit_input` |
| 修正時選了不能收 LINE 通知的人，不能儲存任何修正 | **沒有找到決策** | `test_a_refused_setup_change_clears_nothing` |
| 已經不是草稿的追蹤不能修正 | ADR 0009、#359 | `test_an_ended_visit_is_never_reopened_for_correction`；追蹤中與停止中 **只有程式**：`visit_lifecycle.py` 的 `can_correct`、`persistence.py` 的 `update_draft` |
| 已經刪除的追蹤不能修正 | **沒有找到決策** | `test_a_domain_refusal_answers_its_catalog_code` |

## 前端

| Rule | 誰決定的 | 哪個測試或程式證實 |
|---|---|---|
| 開啟修正後，表單必須帶入這一筆草稿的內容 | #11 | `test_local_browser_acceptance_journey` |
| 開啟修正後，必須說明變更還沒有儲存 | **沒有找到決策** | **只有程式**：`main.ts` 的 `formMarkup` |
| 開啟修正失敗時，必須提示沒有完成 | **沒有找到決策** | **只有程式**：`main.ts` 處理「修正草稿」的地方 |
| 修正儲存完成後，必須說明要再檢查才會開始追蹤 | #457 | `test_the_outcome_of_saving_an_edited_draft_is_in_view` |
| 修正儲存完成後，草稿的卡片必須顯示新的內容 | #24 | `test_rehearsal_ui_retains_drafts_and_deduplicates_after_process_restart` |
| 修正儲存失敗時，已儲存的草稿不能改變 | **沒有找到決策** | **只有程式**：`main.ts` 送出表單的地方 |
| 修正儲存完成後，不能留著上次開始失敗的說明 | `docs/V4-LIFECYCLE-AUDIT.md` | **只有程式**：`main.ts` 送出表單的地方 |
| 取消修正時，已儲存的草稿不能改變 | `docs/LOCAL-REHEARSAL.md` | `test_rehearsal_ui_retains_drafts_and_deduplicates_after_process_restart` |
| 取消修正後，表單必須清空 | **沒有找到決策** | **只有程式**：`main.ts` 的 `#cancel-edit` |
| 有還沒儲存的內容時，不能開啟其他草稿的修正 | #115 | `a changed field is an edit`、`a different recipient set is an edit`、`the patient number is compared with the initial one`、`test_a_refused_correction_replaces_the_failure_of_the_last_save` |
| 有還沒儲存的內容時，不能離開頁面去重新登入 | **沒有找到決策** | **只有程式**：`main.ts` 的 `blockNavigationWithUnsavedChanges` |
| 不能開啟修正時，不能留著上一次儲存失敗的警示 | #457 | `test_a_refused_correction_replaces_the_failure_of_the_last_save` |
| 沒有還沒儲存的內容時，必須可以直接開啟其他草稿的修正 | #115 | `a form identical to the saved draft has no changes`、`recipients in a different order are not an edit` |
| 更新資料時，不能清掉還沒儲存的修正 | **沒有找到決策** | **只有程式**：`main.ts` 的 `rememberFormValues` |
| 已經不是草稿的追蹤不能修正 | ADR 0009、#359 | `test_an_ended_visit_offers_no_correction` |
