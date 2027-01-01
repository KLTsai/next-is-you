# 舊測試對照：查看追蹤清單

| 測試檔 | 測試名稱 | 去處 | 說明 | 接手結果 |
|---|---|---|---|---|
| test_visit_view.py | test_one_item_per_visit_in_row_order_with_its_recipients | backend：21:00 建立看診號碼 90，21:05 建立看診號碼 85，21:10 建立看診號碼 88、backend：通知對象從媽媽、爸爸改成<通知對象> |  | 刪：改成由舊到新排列、只列出第一筆後，第一個 Example 失敗；通知對象由第二個 Example 證明 |
| test_visit_view.py | test_a_row_becomes_the_item_the_organizer_page_reads | backend：21:00 讀到已叫最大號 40、backend：看診號碼 85 在臺大總院看診、backend：看診號碼 85 選的是 03診合成醫師甲的角膜門診、backend：LINE 收下 1 則 |  | 刪：拿掉網址、號碼、時間、門診的稱呼或傳送結果後，對應的 Example 各自失敗；其餘是資料格式，只驗證內部做法 |
| test_visit_view.py | test_a_hospital_with_no_link_has_no_source_url | 不寫 | 沒有 Example：沒有官方網址的醫院。現在只有一家支援的醫院，做不出這個狀態，要寫的規則記在地圖 | 刪：現在的產品做不出這個狀態，已記進地圖 |
| test_visit_view.py | test_a_clinic_still_to_be_chosen_has_a_null_clinic_code | backend：小美建立 2026-09-29 眼科夜診的草稿，沒有選門診 |  | 刪：待選門診的草稿在清單上沒有門診，由這個 Example 證明 |
| test_visit_view.py | test_each_visit_carries_its_own_reasons_in_the_order_given | 不寫 | 沒有 Example：每筆追蹤列出自己的原因，並依順序排列。屬於「處理需要處理的事項」 | 留：等「處理需要處理的事項」，每筆追蹤列出自己的原因，並依順序排列 |
| test_visit_view.py | test_a_clinic_is_named_the_way_the_picker_names_it | backend：看診號碼 85 選的是 03診合成醫師甲的角膜門診 | 沒有 Example：手動輸入、讀不出診間與醫師的門診照樣列出。屬於「追蹤只公布目前號碼的醫院」 | 留：等「追蹤只公布目前號碼的醫院」，手動輸入、讀不出診間與醫師的門診照樣列出 |
| test_visit_view.py | test_a_visit_carries_the_actions_its_card_offers | backend：看診號碼 85 的狀態是<狀態> | 沒有 Example：哪些狀態可以移除通知對象。屬於「移除單筆追蹤的通知對象」 | 留：等「移除單筆追蹤的通知對象」，哪些狀態可以移除通知對象 |
| test_visit_view.py | test_the_only_recipient_of_a_running_visit_offers_no_removal | 不寫 | 沒有 Example：唯一的通知對象不能移除。屬於「移除單筆追蹤的通知對象」 | 留：等「移除單筆追蹤的通知對象」，唯一的通知對象不能移除 |
| test_visit_view.py | test_only_an_informational_reason_offers_acknowledge | 不寫 | 沒有 Example：哪些原因可以按知道了。屬於「處理需要處理的事項」 | 留：等「處理需要處理的事項」，哪些原因可以按知道了 |
| test_visit_view.py | test_an_ended_visit_carries_the_time_it_will_be_deleted | backend：小美在 21:00 停止看診號碼 85、backend：看診號碼 85 在 23:59 因為看診日期已過而結束 |  | 刪：改成不列出清除時間後，兩個 Example 都失敗；四種結束原因走同一段程式 |
| test_organizer_api.py | test_organizer_reads_eligible_roster_and_creates_draft_with_auth_and_csrf | backend：看診號碼 85 在臺大總院看診、backend：看診號碼 85 是還沒檢查過的草稿 | 沒有 Example：名單的欄位、權限拒絕，以及夾帶其他欄位被拒絕。屬於「同意接收通知」「設定者自己也收通知」「操作權限與被拒絕時的說明」 | 留：等「同意接收通知」「設定者自己也收通知」「操作權限與被拒絕時的說明」，名單的欄位、權限拒絕，以及夾帶其他欄位被拒絕 |
| test_organizer_api.py | test_progress_link_catalog_is_limited_to_fixed_https_hospitals | backend：看診號碼 85 在臺大總院看診 | 沒有 Example：新光與沒有登記的醫院的網址。現在只有一家支援的醫院，做不出這個狀態，要寫的規則記在地圖 | 刪：拿掉網址後 Example 失敗；其他醫院現在做不出來，已記進地圖 |
| test_organizer_api.py | test_the_visit_list_carries_the_visit_day_card_reasons | backend：讀到已叫最大號 40 後，醫院網站逾時、backend：看診號碼 85 是還沒檢查過的草稿 |  | 刪：改成不列出原因或狀態後，兩個 Example 都失敗；每一種原因走同一段程式 |
| test_cancel_unsupported_messages.py | test_a_cancellation_is_recorded_with_its_cause_and_time_and_not_shown | backend：快叫到了還沒送出，85 號就已經報到 | 沒有 Example：取消的原因與時間。只驗證內部做法：只存在資料庫，沒有畫面或通知會列出 | 刪：改成把取消的算進去後，Example 失敗 |
| test_reminder_kinds.py | test_skipped_reminders_hold_their_kind_and_never_count_or_send | backend：第一次讀到時前面還有 5 人，只送出快輪到了 |  | 刪：改成把沒有發出的算進去後，Example 失敗 |
| test_rehearsal.py | test_rehearsal_expired_reminder_offers_no_correction | frontend：看診號碼 84 的看診日期已過、backend：看診號碼 85 的狀態是<狀態> |  | 刪：在已結束的卡片加上按鈕後，第一個 Example 失敗；改成已結束還有動作後，第二個失敗 |
| test_organizer_page.py | test_the_running_list_counts_only_running_visits | frontend：1 筆草稿、1 筆追蹤中、1 筆停止中、2 筆已結束 |  | 刪：改成把已結束的列在進行中後，Example 失敗 |
| test_organizer_page.py | test_ended_visits_sit_in_their_own_section_and_collapse_to_a_count | frontend：有 1 筆草稿與 1 筆已結束、frontend：已結束展開時按下收合、frontend：已結束收合後再按下展開、frontend：收合已結束後更新資料 |  | 刪：改成一開始收合、按了沒有反應、更新後又展開後，對應的 Example 各自失敗 |
| test_organizer_page.py | test_every_card_offers_only_its_own_actions | frontend：看診號碼 81 是草稿、frontend：看診號碼 82 是追蹤中、frontend：看診號碼 84 由設定者停止 | 沒有 Example：已結束的卡片仍可以按知道了，不再列出額度的問題。屬於「處理需要處理的事項」 | 留：等「處理需要處理的事項」，已結束的卡片仍可以按知道了，不再列出額度的問題 |
| test_organizer_page.py | test_the_deletion_time_is_shown_in_taipei_time | frontend：瀏覽器在洛杉磯時區，看診號碼 84 在 9 月 27 日 21:01 結束 |  | 刪：改成瀏覽器的時區後，Example 失敗 |
| test_organizer_page.py | test_a_running_visit_is_named_with_the_agreed_words_through_its_stop | frontend：看診號碼 82 是追蹤中的卡片、frontend：1 筆草稿、1 筆追蹤中、1 筆停止中、2 筆已結束、frontend：小美打開叫號追蹤頁面 |  | 刪：改成標題或按鈕換行後，第一個 Example 失敗；用詞與停止的結果由其他 Example 證明 |
| test_organizer_page.py | test_a_day_over_visit_shows_its_own_sentence | frontend：看診號碼 84 的看診日期已過 |  | 刪：改成每種原因說同一句後，Example 失敗 |
| test_organizer_page.py | test_a_visit_whose_number_left_the_list_says_so_and_asks_for_no_correction | frontend：看診號碼 84 已經不在候診名單上 |  | 刪：改成每種原因說同一句、加上狀態標示或按鈕後，Example 都失敗 |
| test_organizer_page.py | test_a_visit_whose_clinic_went_quiet_says_so_and_asks_for_no_correction | frontend：看診號碼 84 的門診一小時沒有變化 |  | 刪：改成每種原因說同一句、加上狀態標示或按鈕後，Example 都失敗 |
| test_organizer_page.py | test_a_running_visit_shows_the_highest_called_on_its_card | frontend：21:00 讀到已叫最大號 40、frontend：看診號碼 82 的門診還沒開始叫號 |  | 刪：改成卡片不列號碼後，第一個 Example 失敗；沒有號碼時由第二個證明 |
| test_organizer_page.py | test_a_failed_refresh_says_so_and_the_next_refresh_works | frontend：服務讀不到追蹤清單，表單的看診號碼填了 42、frontend：更新失敗過一次，服務已恢復 |  | 刪：改成不說明、清掉清單、留著舊說明後，對應的 Example 各自失敗 |
| test_organizer_page.py | test_a_card_names_its_department_and_session_in_chinese | frontend：看診號碼 82 是臺大總院眼科 03診的早診 |  | 刪：改成列出科別或門診的代碼後，Example 失敗 |
| test_organizer_page.py | test_a_department_missing_from_the_hospital_list_is_shown_as_stored | frontend：看診號碼 82 的科別代碼是 OLD |  | 刪：改成不列出保存的代碼後，Example 失敗 |
| test_organizer_page.py | test_the_dashboard_fits_the_screen_width_with_no_clipped_control | frontend：表單已填好，草稿已展開，還有追蹤中與已結束的卡片 |  | 刪：把卡片改寬後，Example 失敗；電腦與手機的畫面都會執行 |
| test_organizer_page.py | test_the_recipient_list_adds_no_divider_inside_its_field | frontend：看診號碼 84 是已結束的卡片 |  | 刪：加上分隔線後，Example 失敗 |
| test_organizer_page.py | test_a_card_heading_never_breaks_inside_the_doctors_name | frontend：看診號碼 82 的醫師是合成醫師甲 |  | 刪：改成名字可以拆開後，Example 失敗 |
| dashboard-projection.test.js | running and ended visits are listed apart, drafts in neither | frontend：1 筆草稿、1 筆追蹤中、1 筆停止中、2 筆已結束 |  | 刪：改成停止中列在已結束，或已結束列在進行中後，Example 失敗 |
| visit-state.test.js | source availability and lifecycle state remain distinct in the UI | frontend：1 筆草稿、1 筆追蹤中、1 筆停止中、2 筆已結束、frontend：看診號碼 82 的看診進度已經過期、frontend：看診號碼 82 的看診進度還不能確定可信、frontend：讀到的診次和看診號碼 82 選的不同、frontend：看診號碼 82 的看診進度內容無效 | 沒有 Example：狀態標示的顏色。只驗證內部做法：斷言的是樣式代號 | 刪：把來源狀態的文字互換後，對應的 Example 失敗 |
| visit-state.test.js | an ended visit says why it ended, in the organizer's words | frontend：看診號碼 84 由設定者停止、frontend：看診號碼 84 的看診日期已過 |  | 刪：改成每種原因說同一句後，第二個 Example 失敗；由設定者停止的文字由第一個證明 |
| visit-state.test.js | a usable read with no reason says it is checked once | frontend：21:00 讀到已叫最大號 40 |  | 刪：改成說兩次後，Example 失敗 |
| visit-state.test.js | every other source status and reason pair keeps both parts | frontend：讀取看診號碼 82 的看診進度時逾時、frontend：看診號碼 82 的看診進度已經過期 | 沒有 Example：今天由其他醫師代診時，卡片的說明。屬於「處理需要處理的事項」 | 留：等「處理需要處理的事項」，今天由其他醫師代診時，卡片的說明 |
| visit-state.test.js | the deletion time is shown in Taipei time | frontend：瀏覽器在洛杉磯時區，看診號碼 84 在 9 月 27 日 21:01 結束 |  | 刪：改成瀏覽器的時區後，Example 失敗 |
| source-link.test.js | official API links render as safe external links for both hospitals | frontend：看診號碼 82 在臺大總院看診 | 沒有 Example：新光的網址。現在只有一家支援的醫院，做不出這個狀態，要寫的規則記在地圖 | 刪：改成在同一個分頁開啟，或不列出連結後，Example 失敗 |
| source-link.test.js | absent or unsafe API links are never rendered as clickable links | 不寫 | 沒有 Example：沒有官方網址，或網址不安全。現在只有一家支援的醫院，做不出這個狀態，要寫的規則記在地圖 | 刪：現在的產品做不出這個狀態，已記進地圖 |
| organizer-api.test.js | GET clients use the approved organizer list routes and response envelopes | frontend：1 筆草稿、1 筆追蹤中、1 筆停止中、2 筆已結束、frontend：名單上有兩位家人和小美自己 |  | 刪：讀名單或讀追蹤清單的路徑錯了，兩個 Example 的畫面都讀不出來 |
| organizer-api.test.js | visit projection preserves trusted source links for both supported hospitals | frontend：看診號碼 82 在臺大總院看診 | 沒有 Example：新光的網址。現在只有一家支援的醫院，做不出這個狀態，要寫的規則記在地圖 | 刪：不列出連結後，Example 失敗 |
| footer.test.js | ${page} footer says the service is not an official hospital service | frontend：小美登入後的頁面 | 沒有 Example：確認加入的頁面也說明這不是醫院的官方服務。屬於「同意接收通知」 | 留：等「同意接收通知」，確認加入的頁面也說明這不是醫院的官方服務 |
| taipei-day.test.js | the day is Taipei's for an instant given explicitly | 不寫 | 沒有 Example：日期的預設值與限制用臺灣的今天。屬於「選擇門診」 | 留：等「選擇門診」，日期的預設值與限制用臺灣的今天 |
| taipei-day.test.js | the day is Taipei's from the page clock when no instant is given | 不寫 | 沒有 Example：日期的預設值與限制用臺灣的今天。屬於「選擇門診」 | 留：等「選擇門診」，日期的預設值與限制用臺灣的今天 |
| taipei-day.test.js | the day does not depend on the browser's zone | 不寫 | 沒有 Example：日期的預設值與限制用臺灣的今天。屬於「選擇門診」 | 留：等「選擇門診」，日期的預設值與限制用臺灣的今天 |
| taipei-day.test.js | the day is not taken from the browser's locale | 不寫 | 沒有 Example：日期的預設值與限制用臺灣的今天。屬於「選擇門診」 | 留：等「選擇門診」，日期的預設值與限制用臺灣的今天 |
| test_local_acceptance.py | test_local_browser_acceptance_journey | frontend：已儲存草稿收合時按下展開 | 沒有 Example：門診名單與開始追蹤，整條瀏覽器流程。屬於「設定者登入與登出」「邀請家人」「選擇門診」「開始追蹤」 | 留：等「設定者登入與登出」「邀請家人」「選擇門診」「開始追蹤」，門診名單與開始追蹤，整條瀏覽器流程 |
