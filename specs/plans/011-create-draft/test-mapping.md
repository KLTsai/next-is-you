# 舊測試對照：建立草稿

| 測試檔 | 測試名稱 | 去處 | 說明 | 接手結果 |
|---|---|---|---|---|
| test_organizer_api.py | test_organizer_reads_eligible_roster_and_creates_draft_with_auth_and_csrf | backend：看診號碼 90 已有草稿，小美再建立看診號碼 85、backend：看診號碼 85 的每一項內容都改掉，看診號碼 90 沒有修正 | 沒有 Example：名單的欄位、權限拒絕、夾帶其他欄位被拒絕，以及清單上的來源連結與讀取狀態。屬於「同意接收通知」「設定者自己也收通知」「操作權限與被拒絕時的說明」「查看追蹤清單」 | 留：等「同意接收通知」「設定者自己也收通知」「操作權限與被拒絕時的說明」「查看追蹤清單」，名單的欄位、權限拒絕、夾帶其他欄位被拒絕，以及清單上的來源連結與讀取狀態 |
| test_organizer_api.py | test_unknown_hospital_id_is_rejected_on_every_accepting_path_with_no_write | backend：醫院是<醫院>、backend：把<欄位>改成<內容> | 沒有 Example：向沒有登記的醫院查門診名單被拒絕。屬於「選擇門診」 | 留：等「選擇門診」，向沒有登記的醫院查門診名單被拒絕 |
| test_organizer_api.py | test_unsupported_hospital_is_refused_on_every_draft_path_with_no_write | backend：醫院是<醫院>、backend：把<欄位>改成<內容> |  | 刪：改成接受還沒支援的醫院後，兩個 Example 的新光醫院都失敗 |
| test_organizer_error_codes.py | test_a_domain_refusal_answers_its_catalog_code | backend：媽媽已被移出通知名單、backend：看診號碼 70 已刪除，小美開啟修正、backend：看診號碼 70 已刪除，小美儲存修正 | 沒有 Example：開始已經不存在的追蹤、移除它的通知對象時的說明代碼。屬於「開始追蹤」「移除單筆追蹤的通知對象」 | 留：等「開始追蹤」「移除單筆追蹤的通知對象」，開始已經不存在的追蹤、移除它的通知對象時的說明代碼 |
| test_organizer_error_codes.py | test_an_unreadable_clinic_code_is_refused_and_nothing_is_stored | 不寫 | 沒有 Example：讀不懂的診間代碼被拒絕。屬於「拒絕重複與過期的草稿」 | 留：等「拒絕重複與過期的草稿」，讀不懂的診間代碼被拒絕 |
| test_organizer_error_codes.py | test_a_clinic_code_with_a_blank_type_is_saved_as_typed | 不寫 | 沒有 Example：沒有看診類別的門診代碼照樣存下，並顯示成診間與醫師。屬於「選擇門診」 | 留：等「選擇門診」，沒有看診類別的門診代碼照樣存下，並顯示成診間與醫師 |
| test_organizer_error_codes.py | test_a_clinic_to_be_chosen_is_saved_updated_and_listed_as_null | backend：小美建立 2026-09-29 眼科夜診的草稿，沒有選門診、backend：看診號碼 85 改成待選門診、backend：看診號碼 85 的每一項內容都改掉，看診號碼 90 沒有修正 |  | 刪：改成不接受待選門診後，前兩個 Example 失敗；改成不存新的看診號碼後，第三個失敗 |
| test_organizer_error_codes.py | test_a_hospital_without_a_clinic_schedule_needs_a_clinic_code | 不寫 | 沒有 Example：沒有門診表的醫院不能存成待選門診。屬於「追蹤只公布目前號碼的醫院」 | 留：等「追蹤只公布目前號碼的醫院」，沒有門診表的醫院不能存成待選門診 |
| test_line_identity_routes.py | test_server_side_roles_and_selection_require_active_enrollment_and_consent | backend：爸爸可以收，小妹已接受邀請，還沒按確認加入、backend：看診號碼 90 已有草稿，小美再建立看診號碼 85 | 沒有 Example：家人不能建立草稿。屬於「操作權限與被拒絕時的說明」 | 留：等「操作權限與被拒絕時的說明」，家人不能建立草稿 |
| test_line_identity_routes.py | test_organizer_can_withdraw_recipient_from_roster_and_block_future_sends | backend：媽媽已被移出通知名單 | 沒有 Example：不在名單的帳號與缺 CSRF 得到 403。屬於「操作權限與被拒絕時的說明」 | 留：等「操作權限與被拒絕時的說明」，不在名單的帳號與缺 CSRF 得到 403 |
| test_visit_lifecycle_callers.py | test_saving_editing_and_correcting_an_evening_draft_read_no_schedule | backend：醫院網站沒有回應，小美建立看診號碼 85、backend：醫院網站沒有回應，小美開啟看診號碼 85 的修正、backend：醫院網站沒有回應，小美把看診號碼 85 的診次改成夜診 |  | 刪：在建立、開啟修正、儲存修正各加一次讀取後，對應的 Example 都失敗 |
| test_persistence.py | test_draft_can_be_resumed_by_reading_or_deleted_before_start | backend：看診號碼 90 已有草稿，小美再建立看診號碼 85、backend：爸爸可以收，小妹已接受邀請，還沒按確認加入 |  | 刪：改成拒絕後不刪掉半筆草稿，第二個 Example 失敗；設定者沒有刪除草稿的操作，其餘只驗證內部做法 |
| test_worker_draft_rpc.py | test_wrangler_draft_save_crosses_real_worker_durable_object_binding | backend：看診號碼 90 已有草稿，小美再建立看診號碼 85、backend：看診號碼 85 的每一項內容都改掉，看診號碼 90 沒有修正、backend：看診號碼 70 已經是<狀態>，小美儲存修正 | 沒有 Example：在正式的執行環境建立與修正草稿、沒有登入與缺 CSRF 被拒絕，以及看診進度傳得過去。屬於「操作權限與被拒絕時的說明」「讀取看診進度」 | 留：等「操作權限與被拒絕時的說明」「讀取看診進度」，在正式的執行環境建立與修正草稿、沒有登入與缺 CSRF 被拒絕，以及看診進度傳得過去 |
| test_organizer_page.py | test_a_submitted_past_date_says_it_is_past_once | frontend：今天是 2026-09-27，小美改選 2026-09-26、frontend：今天是 2026-09-27，看診日期是 2026-09-26 |  | 刪：改成還沒儲存時不說，第一個 Example 失敗；改成說兩次或接受已過的日期，第二個失敗 |
| test_organizer_page.py | test_saving_a_draft_shows_the_result_and_keeps_the_scroll_position | frontend：小美儲存看診號碼 85 的新草稿、frontend：看診號碼 85 是第一筆草稿、frontend：表單原本填著看診號碼 85、frontend：表單下方還有一筆追蹤中追蹤，小美建立看診號碼 88 |  | 刪：改成不說結果、不更新清單、不清空表單、跳回頁首後，對應的 Example 各自失敗 |
| test_organizer_page.py | test_the_outcome_of_saving_a_new_draft_is_in_view | frontend：小美儲存看診號碼 85 的新草稿 |  | 刪：改成不說結果，或一直停在儲存中後，Example 失敗 |
| test_organizer_page.py | test_a_failed_save_says_so_and_the_next_save_works | frontend：服務回覆內部錯誤、frontend：服務回覆內部錯誤，表單填著看診號碼 85、frontend：服務回覆過一次內部錯誤，之後恢復正常 | 沒有 Example：警示的文字叫人重新載入。使用者判定是 bug，記在地圖 | 刪：改成不提示、清掉表單、不能再按、留著舊警示後，對應的 Example 各自失敗 |
| test_organizer_page.py | test_a_save_the_form_refuses_takes_away_the_failure_of_the_last_save | frontend：失敗後清掉看診號碼再儲存、frontend：失敗後取消選取通知對象再儲存、frontend：失敗後改成已過的看診日期再儲存、frontend：沒有填看診號碼、frontend：沒有選通知對象 |  | 刪：改成留著舊警示後，前三個 Example 失敗 |
| test_organizer_page.py | test_an_invitation_takes_away_the_failure_of_the_last_save | 不寫 | 沒有 Example：邀請家人後，上一次儲存失敗的警示消失。屬於「邀請家人」 | 留：等「邀請家人」，邀請家人後，上一次儲存失敗的警示消失 |
| test_organizer_page.py | test_the_date_field_keeps_one_focus_ring_on_each_of_its_keyboard_stops | frontend：依序移過看診日期的年、月、日與月曆按鈕 |  | 刪：改成沒有外框，或月曆按鈕多一層外框後，Example 失敗 |
| test_organizer_page.py | test_the_forms_selects_look_like_its_inputs_on_keyboard_focus | frontend：移到科別、frontend：移到醫師 / 診間 |  | 刪：改成沒有外框，或文字變小後，兩個 Example 都失敗 |
| test_organizer_page.py | test_the_typed_clinic_and_number_fields_are_named_by_their_names_alone | 不寫 | 沒有 Example：欄位的名稱不夾帶說明文字；手動輸入診間代碼時才有的欄位。屬於「追蹤只公布目前號碼的醫院」 | 留：等「追蹤只公布目前號碼的醫院」，欄位的名稱不夾帶說明文字；手動輸入診間代碼時才有的欄位 |
| test_organizer_page.py | test_the_department_date_and_session_fields_are_named_by_their_names_alone | frontend：今天是 2026-09-27，看診日期是 2026-09-26 | 沒有 Example：欄位的名稱不夾帶說明文字；手動輸入診間代碼時才有的診次欄位。屬於「追蹤只公布目前號碼的醫院」 | 留：等「追蹤只公布目前號碼的醫院」，欄位的名稱不夾帶說明文字；手動輸入診間代碼時才有的診次欄位 |
| test_organizer_page.py | test_the_published_doctor_field_is_named_by_its_name_alone | frontend：沒有選醫師 | 沒有 Example：醫師欄位的名稱不夾帶說明文字，以及所選門診的資料。屬於「選擇門診」 | 留：等「選擇門診」，醫師欄位的名稱不夾帶說明文字，以及所選門診的資料 |
| test_organizer_page.py | test_choices_survive_repaints | 不寫 | 沒有 Example：系統自己更新清單時，不清掉正在填的內容。屬於「查看追蹤清單」 | 留：等「查看追蹤清單」，系統自己更新清單時，不清掉正在填的內容 |
| test_organizer_page.py | test_a_doctor_chosen_from_the_published_clinics_survives_repaints | 不寫 | 沒有 Example：系統自己更新清單時，不清掉選好的醫師。屬於「查看追蹤清單」 | 留：等「查看追蹤清單」，系統自己更新清單時，不清掉選好的醫師 |
| test_local_acceptance.py | test_local_http_acceptance_journey | backend：看診號碼 90 已有草稿，小美再建立看診號碼 85 | 沒有 Example：名單、門診清單與開始追蹤，整條本機流程。屬於「邀請家人」「設定者自己也收通知」「選擇門診」「開始追蹤」 | 留：等「邀請家人」「設定者自己也收通知」「選擇門診」「開始追蹤」，名單、門診清單與開始追蹤，整條本機流程 |
| test_local_acceptance.py | test_local_browser_acceptance_journey | frontend：看診號碼 85 是第一筆草稿、frontend：小美開啟看診號碼 90 的修正、frontend：小美把看診號碼 86 改成 87 後取消 | 沒有 Example：展開與收合草稿、門診名單與開始追蹤，整條瀏覽器流程。屬於「設定者登入與登出」「邀請家人」「選擇門診」「開始追蹤」「查看追蹤清單」 | 留：等「設定者登入與登出」「邀請家人」「選擇門診」「開始追蹤」「查看追蹤清單」，展開與收合草稿、門診名單與開始追蹤，整條瀏覽器流程 |
| test_local_acceptance_hospital_fallbacks.py | test_unsupported_hospital_cannot_be_selected_or_saved | 不寫 | 沒有 Example：畫面上不能選還沒支援的醫院。屬於「選擇門診」 | 留：等「選擇門診」，畫面上不能選還沒支援的醫院 |
| test_local_acceptance_hospital_fallbacks.py | test_an_unreadable_clinic_list_saves_a_draft_with_its_clinic_to_be_chosen | 不寫 | 沒有 Example：讀不到門診名單時存成待選門診，之後選好再開始。屬於「選擇門診」「開始追蹤」 | 留：等「選擇門診」「開始追蹤」，讀不到門診名單時存成待選門診，之後選好再開始 |
| test_local_acceptance_current_number_only.py | test_current_number_only_hospital_goes_straight_to_manual_entry | 不寫 | 沒有 Example：只公布目前號碼的醫院手動輸入診間代碼。屬於「追蹤只公布目前號碼的醫院」 | 留：等「追蹤只公布目前號碼的醫院」，只公布目前號碼的醫院手動輸入診間代碼 |
| test_save_refusal_journey.py | test_an_unreadable_clinic_code_shows_why_it_was_not_saved | 不寫 | 沒有 Example：讀不懂的診間代碼不能儲存，並說明原因。屬於「拒絕重複與過期的草稿」 | 留：等「拒絕重複與過期的草稿」，讀不懂的診間代碼不能儲存，並說明原因 |
| test_rehearsal.py | test_rehearsal_promotes_started_drafts_to_running_reminders_and_stops_them | frontend：看診號碼 85 是第一筆草稿 | 沒有 Example：開始追蹤後，草稿移到進行中。屬於「開始追蹤」 | 留：等「開始追蹤」，開始追蹤後，草稿移到進行中 |
| test_rehearsal.py | test_rehearsal_failed_start_explains_reason_on_the_draft_card_and_aligns_fields | frontend：看診號碼 85 是第一筆草稿 | 沒有 Example：開始失敗時的說明，以及科別與看診日期對齊。屬於「選擇門診」「開始追蹤」 | 留：等「選擇門診」「開始追蹤」，開始失敗時的說明，以及科別與看診日期對齊 |
| setup-form.test.js | a visit date before today is an error, today and later are allowed | frontend：今天是 2026-09-27，看診日期是 2026-09-26、frontend：今天是 2026-09-27，看診日期是 2026-09-27、frontend：看診號碼 85 是第一筆草稿 |  | 刪：改成接受昨天，或拒絕今天後，前兩個 Example 各自失敗；第三個是今天以後 |
| setup-form.test.js | an empty date adds no date error | frontend：沒有選看診日期 | 沒有 Example：沒有日期時不算日期已過。只驗證內部做法：瀏覽器先擋下空白的日期，走不到這個檢查 | 刪：只驗證內部做法，空白的日期先由瀏覽器擋下 |
| organizer-api.test.js | draft create, edit, Start, and Stop use approved routes and CSRF | frontend：看診號碼 85 是第一筆草稿、frontend：看診號碼、醫師與通知對象都改掉，看診號碼 90 沒有修正 | 沒有 Example：開始追蹤送到正確的路由，並帶著畫面看到的版本。屬於「開始追蹤」 | 留：等「開始追蹤」，開始追蹤送到正確的路由，並帶著畫面看到的版本 |
