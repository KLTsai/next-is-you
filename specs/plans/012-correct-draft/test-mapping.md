# 舊測試對照：修正草稿

| 測試檔 | 測試名稱 | 去處 | 說明 | 接手結果 |
|---|---|---|---|---|
| test_organizer_api.py | test_a_saved_draft_edit_keeps_exactly_the_selected_recipients | backend：通知對象從媽媽、爸爸改成<通知對象>、backend：把<欄位>改成<內容> |  | 刪：改成不移除舊的人、不加入新的人、接受空的通知對象後，對應的 Example 各自失敗 |
| test_organizer_api.py | test_correction_patient_number_is_single_visit_authorized_csrf_protected_data | backend：看診號碼 85 與 90 都是草稿，小美開啟看診號碼 90 | 沒有 Example：沒有登入、不是設定者與缺 CSRF 時不能開啟修正。屬於「操作權限與被拒絕時的說明」 | 留：等「操作權限與被拒絕時的說明」，沒有登入、不是設定者與缺 CSRF 時不能開啟修正 |
| test_organizer_api.py | test_the_visit_list_carries_a_draft_s_reasons_until_its_setup_changes | backend：院方公告停診後，小美改了<欄位> | 沒有 Example：清單上的原因帶著新診間與可以做的動作。屬於「處理需要處理的事項」 | 留：等「處理需要處理的事項」，清單上的原因帶著新診間與可以做的動作 |
| test_visit_lifecycle_callers.py | test_an_ended_visit_is_never_reopened_for_correction | backend：看診號碼 70 已經是<狀態>，小美開啟修正、backend：看診號碼 70 已經是<狀態>，小美儲存修正 | 沒有 Example：從來沒有的修正入口回覆不存在。只驗證內部做法：畫面沒有用它 | 刪：改成已結束可以開啟或儲存修正後，兩個 Example 各自失敗；兩種結束原因走同一個檢查 |
| test_attention_reasons_repository.py | test_changing_which_clinic_the_visit_is_for_clears_its_reasons | backend：院方公告停診後，小美改了<欄位> | 沒有 Example：換成另一家醫院。現在只有一家支援的醫院，做不出這個狀態，要寫的規則記在地圖 | 刪：日期、科別、門診、診次各自改成不清除後，對應的 Example 都失敗；換醫院現在做不出來，已記進地圖 |
| test_attention_reasons_repository.py | test_saving_the_same_clinic_keeps_the_reasons | backend：院方公告停診後，小美沒有改內容就儲存、backend：院方公告停診後，小美只把通知對象改成小妹、backend：院方公告停診後，小美只把看診號碼 85 改成 86 |  | 刪：改成每次儲存都清除後，三個 Example 都失敗 |
| test_attention_reasons_repository.py | test_a_setup_change_clears_that_visit_s_reasons_about_its_clinic | backend：院方公告停診後，小美改了<欄位>、backend：本月 LINE 訊息額度已用完後，看診號碼 85 換成另一個門診、backend：看診號碼 90 也列出停診，小美只修正看診號碼 85 |  | 刪：改成連額度的問題或別筆的問題一起清除後，後兩個 Example 各自失敗 |
| test_attention_reasons_repository.py | test_a_refused_setup_change_clears_nothing | backend：小妹已被移出通知名單，小美同時換了門診，原門診已公告停診 |  | 刪：改成先清除再拒絕，或不檢查通知對象後，Example 失敗 |
| test_attention_reasons_repository.py | test_the_setup_change_and_the_clear_are_one_write | backend：院方公告停診後，小美換成另一個門診，但系統存不進去 |  | 刪：改成分兩次寫入後，Example 失敗 |
| test_attention_reasons_repository.py | test_an_answer_about_a_clinic_the_draft_no_longer_holds_is_dropped | 不寫 | 沒有 Example：複查原門診的結果，在修正後才回來時不算。屬於「每日複查」 | 留：等「每日複查」，複查原門診的結果，在修正後才回來時不算 |
| test_attention_reasons_repository.py | test_an_answer_about_a_visit_that_left_draft_is_dropped | 不寫 | 沒有 Example：複查的結果，在開始追蹤後才回來時不算。屬於「每日複查」 | 留：等「每日複查」，複查的結果，在開始追蹤後才回來時不算 |
| test_clinic_to_be_chosen.py | test_picking_the_clinic_clears_the_reason | backend：門診表公布後，小美替還沒選門診的看診號碼 85 選了門診 |  | 刪：改成把待選門診當成沒有換門診後，Example 失敗 |
| test_organizer_page.py | test_the_outcome_of_saving_an_edited_draft_is_in_view | frontend：小美把看診號碼 86 改成 87 後儲存 |  | 刪：改成不說結果，或一直停在儲存中後，Example 失敗 |
| test_organizer_page.py | test_a_refused_correction_replaces_the_failure_of_the_last_save | frontend：新草稿儲存失敗後，小美要修正看診號碼 86、frontend：新草稿只填了看診號碼 88，小美要修正看診號碼 86 |  | 刪：改成留著舊警示，或不擋下修正後，對應的 Example 失敗 |
| test_organizer_page.py | test_an_ended_visit_offers_no_correction | frontend：看診號碼 85 已經停止並結束 |  | 刪：在已結束的卡片加上修正的按鈕後，Example 失敗 |
| test_organizer_page.py | test_every_card_offers_only_its_own_actions | frontend：看診號碼 85 正在追蹤中、frontend：看診號碼 85 已經停止並結束 | 沒有 Example：每種卡片上剛好有哪些按鈕。屬於「查看追蹤清單」 | 留：等「處理需要處理的事項」，已結束的卡片仍可以按知道了，不再列出額度的問題 |
| test_rehearsal.py | test_rehearsal_ui_retains_drafts_and_deduplicates_after_process_restart | frontend：小美把看診號碼 86 改成 87 後取消、frontend：看診號碼、醫師與通知對象都改掉，看診號碼 90 沒有修正 | 沒有 Example：服務重新啟動後草稿還在，開始後不重複發送。屬於「開始追蹤」「傳送與重試 LINE 通知」 | 留：等「開始追蹤」「傳送與重試 LINE 通知」，服務重新啟動後草稿還在，開始後不重複發送 |
| test_attention_reason_journeys.py | test_a_draft_card_shows_the_reason_until_the_organizer_corrects_it | backend：院方公告停診後，小美改了<欄位> | 沒有 Example：卡片上每種原因的文字與下一步。屬於「處理需要處理的事項」 | 留：等「處理需要處理的事項」，卡片上每種原因的文字與下一步 |
| test_attention_reason_journeys.py | test_adding_a_recipient_while_the_clinic_list_is_unreadable_keeps_the_reason | backend：院方公告停診後，小美只把通知對象改成小妹 | 沒有 Example：讀不到門診名單時仍可以修正通知對象，卡片留著原因。屬於「選擇門診」「處理需要處理的事項」 | 留：等「選擇門診」「處理需要處理的事項」，讀不到門診名單時仍可以修正通知對象，卡片留著原因 |
| test_attention_reason_journeys.py | test_a_running_visit_returned_to_draft_is_corrected_and_started_again | 不寫 | 沒有 Example：追蹤退回草稿後，修正再開始。屬於「門診確認看不成時退回草稿」 | 留：等「門診確認看不成時退回草稿」，追蹤退回草稿後，修正再開始 |
| setup-form.test.js | a form identical to the saved draft has no changes | frontend：正在修正看診號碼 86，沒有改內容，小美要修正看診號碼 90、frontend：正在修正看診號碼 90，通知對象是兩位，沒有改內容，小美要修正看診號碼 86 |  | 刪：改成修正中一律算有變更後，兩個 Example 都失敗 |
| setup-form.test.js | a new draft with only the automatic defaults has no changes | frontend：小美開啟看診號碼 90 的修正 |  | 刪：改成新草稿一律算有變更後，Example 失敗 |
| setup-form.test.js | recipients in a different order are not an edit | frontend：正在修正看診號碼 90，通知對象是兩位，沒有改內容，小美要修正看診號碼 86 |  | 刪：改成順序不同就算有變更後，Example 失敗 |
| setup-form.test.js | a different recipient set is an edit | frontend：新草稿只選了爸爸，小美要修正看診號碼 86 |  | 刪：改成不看通知對象後，Example 失敗 |
| setup-form.test.js | the patient number is compared with the initial one | frontend：新草稿只填了看診號碼 88，小美要修正看診號碼 86、frontend：正在修正看診號碼 86，改成 87 又改回 86，小美要修正看診號碼 90 |  | 刪：改成不看看診號碼後，第一個 Example 失敗；改成修正中一律算有變更後，第二個失敗 |
| setup-form.test.js | a hidden recipient list is not an edit, even when the saved draft has recipients | 不寫 | 沒有 Example：表單沒有通知對象可選時，不算有變更。現在移出通知名單會一併移出草稿，做不出這個狀態，要寫的規則記在地圖 | 刪：現在的產品做不出這個狀態，已記進地圖 |
| setup-form.test.js | a changed field is an edit | frontend：正在修正看診號碼 86，改成同一個診次的合成醫師甲，小美要修正看診號碼 90、frontend：正在修正看診號碼 90，日期改成 2026-10-01，小美要修正看診號碼 86 | 沒有 Example：只改科別或醫院也算還沒儲存。屬於「選擇門診」 | 留：等「選擇門診」，只改科別或醫院也算還沒儲存 |
| setup-form.test.js | the default department follows the selected hospital | 不寫 | 沒有 Example：換醫院後，自動選的科別不算還沒儲存。屬於「選擇門診」 | 留：等「選擇門診」，換醫院後，自動選的科別不算還沒儲存 |
| setup-form.test.js | an empty derived session is not an edit, a different one is | 不寫 | 沒有 Example：待選門診時，手動選的診次算還沒儲存。屬於「選擇門診」 | 留：等「選擇門診」，待選門診時，手動選的診次算還沒儲存 |
| setup-form.test.js | a field absent from the form is not an edit | 不寫 | 沒有 Example：正在讀門診名單，表單還沒有醫師欄位時，不算還沒儲存。屬於「選擇門診」 | 留：等「選擇門診」，正在讀門診名單，表單還沒有醫師欄位時，不算還沒儲存 |
| organizer-api.test.js | correction initialization uses a single-visit route with CSRF | frontend：小美開啟看診號碼 90 的修正 |  | 刪：拿掉 CSRF，或送出錯的版本後，Example 失敗 |
