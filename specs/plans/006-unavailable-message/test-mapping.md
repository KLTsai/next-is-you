# 舊測試對照：進度通知規則：讀不到看診進度

| 測試檔 | 測試名稱 | 去處 | 說明 | 接手結果 |
|---|---|---|---|---|
| test_reminder_decision.py | test_a_read_that_lists_no_numbers_is_never_counted_as_nobody_ahead | backend：讀不到 2 次後讀到沒有看診號碼清單的頁面，接著又讀不到、backend：讀不到 2 次後讀到沒有看診號碼清單的頁面，之後又讀不到 2 次、backend：還沒到 13:30 開診但已開始叫號，之後連續 3 次讀不到院方頁面 |  | 刪：改成讀到沒有清單的頁面後不重算次數、忘記已開始叫號，各自的 Example 失敗 |
| test_reminder_decision.py | test_untrusted_or_wrong_scope_read_owes_no_checked_in_reminder | 不寫 | 沒有 Example：不可信或別診的進度算讀不到。屬於「判定這次讀到的進度能不能用」 | 留：等「判定這次讀到的進度能不能用」，不可信或別診的進度算讀不到 |
| test_reminder_decision.py | test_third_unusable_read_owes_one_warning_to_those_not_yet_warned | backend：連續第 3 次讀不到院方頁面 | 沒有 Example：已經收過這則的通知對象不再收到。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 刪：改成有一位收過就都不發、只發給第一位，各自的 Example 失敗 |
| test_reminder_decision.py | test_fourth_unusable_read_does_not_repeat_the_warning | 不寫 | 沒有 Example：第 4 次讀不到時不再發。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 刪：改成同一種可以再發，Example 失敗 |
| test_reminder_decision.py | test_valid_read_resets_the_unusable_run_and_equality_is_display_only | backend：讀不到 2 次後讀到 85 號未報到，接著又讀不到 | 沒有 Example：沒有已叫最大號可以顯示。屬於「記住已叫最大號與診間狀態」 | 留：等「記住已叫最大號與診間狀態」，沒有已叫最大號可以顯示 |
| test_reminder_decision.py | test_an_understood_page_without_a_number_ends_the_unusable_run | backend：讀不到 2 次後讀到還沒開始叫號的頁面，接著又讀不到、backend：讀不到 2 次後讀到還沒開始叫號的頁面，之後又讀不到 2 次 |  | 刪：改成讀到還沒開始叫號的頁面後不重算次數，Example 失敗 |
| test_reminder_decision.py | test_a_start_read_ends_the_unusable_run | 不寫 | 沒有 Example：開始追蹤時讀到後次數從 0 開始，以及顯示已叫最大號。屬於「開始追蹤」「記住已叫最大號與診間狀態」 | 留：等「開始追蹤」「記住已叫最大號與診間狀態」，開始追蹤時讀到後次數從 0 開始，以及顯示已叫最大號 |
| test_reminder_decision.py | test_a_skipped_read_with_a_page_ends_a_run_of_unusable_reads | backend：讀不到 2 次後讀到目前燈號空白的頁面，接著又讀不到、backend：讀不到 2 次後讀到目前燈號空白的頁面，之後又讀不到 2 次 | 沒有 Example：目前燈號空白時仍顯示已叫最大號。屬於「記住已叫最大號與診間狀態」 | 留：等「記住已叫最大號與診間狀態」，目前燈號空白時仍顯示已叫最大號 |
| test_reminder_decision.py | test_a_skipped_read_without_a_page_decides_nothing | backend：讀不到 2 次後，這次還不到讀取時間、backend：讀不到 2 次後，隔了一次還不到讀取時間，接著又讀不到 |  | 刪：改成沒有讀取也算讀不到、也算讀到，各自的 Example 失敗 |
| test_reminder_decision.py | test_a_read_that_lists_the_number_remembers_its_status | backend：85 號從<狀態>變成看診中、backend：讀不到 2 次後讀到 85 號未報到，接著又讀不到、backend：85 號列出過，之後頁面只列出 90 號，已叫最大號是 86、backend：還沒到 13:30 開診但已開始叫號，之後連續 3 次讀不到院方頁面 |  | 刪：改成讀到後不重算次數、忘記出現過、忘記已開始叫號，各自的 Example 失敗 |
| test_reminder_decision.py | test_a_read_that_lists_numbers_without_the_patients_forgets_the_status | backend：85 號未報到，接著有一次頁面只列出 90 號，然後看診中、backend：85 號列出過，之後頁面只列出 90 號，已叫最大號是 86 | 沒有 Example：算出這個號碼沒列出幾次。屬於「自動結束追蹤」 | 刪：沒列出幾次由「85 號未報到，之後連續 2 次名單只有 90 號」接手，其餘斷言在進度通知規則的功能已接手 |
| test_reminder_decision.py | test_a_read_that_lists_no_numbers_keeps_the_status | backend：85 號未報到，接著有一次頁面沒有看診號碼的清單，然後看診中、backend：讀不到 2 次後讀到沒有看診號碼清單的頁面，接著又讀不到 |  | 刪：改成讀到後不重算次數、忘記出現過、忘記已開始叫號，各自的 Example 失敗 |
| test_reminder_decision.py | test_an_unusable_read_that_lists_numbers_still_records_the_status | 不寫 | 沒有 Example：不能用的進度仍記下看診號碼的狀態，並算一次讀不到。屬於「判定這次讀到的進度能不能用」 | 留：等「判定這次讀到的進度能不能用」，不能用的進度仍記下看診號碼的狀態，並算一次讀不到 |
| test_reminder_decision.py | test_an_unusable_read_of_another_clinic_keeps_the_status | 不寫 | 沒有 Example：讀到別的診時不改狀態，並算一次讀不到。屬於「判定這次讀到的進度能不能用」 | 留：等「判定這次讀到的進度能不能用」，讀到別的診時不改狀態，並算一次讀不到 |
| test_reminder_decision.py | test_a_failed_read_keeps_the_status | backend：85 號未報到，接著有一次讀不到院方頁面，然後看診中、backend：連續第 3 次讀不到院方頁面、backend：還沒到 13:30 開診但已開始叫號，之後連續 3 次讀不到院方頁面 |  | 刪：改成讀到後不重算次數、忘記出現過、忘記已開始叫號，各自的 Example 失敗 |
| test_reminder_decision.py | test_a_skipped_read_that_lists_numbers_records_the_status | backend：還沒開始叫號時 85 號未報到，開始叫號後看診中、backend：讀不到 2 次後讀到還沒開始叫號的頁面，接著又讀不到 |  | 刪：改成讀到後不重算次數、忘記出現過、忘記已開始叫號，各自的 Example 失敗 |
| test_reminder_decision.py | test_a_start_read_records_the_status | 不寫 | 沒有 Example：開始追蹤時讀到的狀態也算數。屬於「開始追蹤」 | 留：等「開始追蹤」，開始追蹤時讀到的狀態也算數 |
| test_reminder_decision.py | test_a_check_in_is_remembered_after_reads_that_leave_the_number_out | backend：85 號看診過，之後頁面沒有列出 85 號 | 沒有 Example：算出這個號碼沒列出幾次。屬於「自動結束追蹤」 | 刪：沒列出幾次由「依報到順序看診，85 號已報到，之後連續 2 次名單沒有 85 號」接手，其餘斷言在進度通知規則的功能已接手 |
| test_reminder_decision.py | test_a_card_not_found_or_matched_twice_warns_on_the_first_read | backend：名單上找不到此診、backend：名單上有兩個門診都符合此診 | 沒有 Example：同一則不再發第二次。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 刪：改成同一種可以再發，Example 失敗 |
| test_reminder_decision.py | test_an_unreadable_source_sends_nothing_before_the_published_start | backend：還沒到 13:30 開診，連續第 3 次讀不到院方頁面、backend：還沒到 13:30 開診，名單上有兩個門診都符合此診、backend：從 13:26 開始連續讀不到院方頁面，直到 13:30 開診 |  | 刪：改成開診前也通知、開診前讀不到不計次數，各自的 Example 失敗 |
| test_reminder_decision.py | test_a_source_still_unreadable_at_the_published_start_warns_once_then | backend：從 13:26 開始連續讀不到院方頁面，直到 13:30 開診 |  | 刪：改成只在剛好第 3 次時通知，Example 失敗 |
| test_reminder_decision.py | test_a_clinic_already_calling_opens_the_gate_before_the_published_start | backend：還沒到 13:30 開診但已開始叫號，之後連續 3 次讀不到院方頁面 |  | 刪：改成忘記已開始叫號，Example 失敗 |
| test_reminder_decision.py | test_a_usable_read_after_the_warning_resumes_reminders_without_a_recovery | backend：通知過無法取得進度，之後讀到 85 號已報到，前面還有 12 人、backend：通知過無法取得進度，之後讀到 85 號未報到 |  | 刪：改成通知過就不再發別的、恢復時也通知，各自的 Example 失敗 |
| test_reminder_decision.py | test_a_number_not_yet_called_past_is_not_reported_as_never_seen | backend：頁面從來沒有出現 85 號，已叫最大號是 <號碼>、backend：頁面從來沒有出現 85 號，沒有已叫最大號 |  | 刪：改成沒有已叫最大號也算、已叫最大號差 1 號也算，各自的 Example 失敗 |
| test_reminder_decision.py | test_a_number_called_past_that_never_appeared_warns_once | backend：頁面從來沒有出現 85 號，已叫最大號是 86 | 沒有 Example：同一則不再發第二次。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 刪：改成同一種可以再發，Example 失敗 |
| test_reminder_decision.py | test_a_number_listed_once_is_never_reported_as_never_seen | backend：85 號列出過，之後頁面只列出 90 號，已叫最大號是 86 |  | 刪：改成只看這次有沒有出現，Example 失敗 |
| test_reminder_decision.py | test_a_number_the_page_names_outside_its_list_has_appeared | backend：頁面只列出 90 號，但預計叫號有 85 號，已叫最大號是 86、backend：頁面只列出 90 號，但目前燈號是 85，已叫最大號是 86 |  | 刪：改成預計叫號、目前燈號不算出現過，各自的 Example 失敗 |
| test_reminder_decision.py | test_a_read_that_lists_no_numbers_is_no_evidence_of_never_seen | backend：頁面沒有看診號碼的清單，已叫最大號是 86、backend：頁面的看診號碼清單是空的，已叫最大號是 86 |  | 刪：改成沒有清單、清單是空的也算沒有出現過，各自的 Example 失敗 |
| test_reminder_decision.py | test_a_highest_called_left_from_an_earlier_session_proves_nothing | backend：還沒開始叫號，頁面沒有列出 85 號，留著已叫最大號 86 |  | 刪：改壞後沒有 Example 失敗，只驗證內部做法：醫院讀取程式不會產生這種讀取結果，叫號前的頁面由 Example 檢查 |
| test_reminder_decision.py | test_a_blank_page_after_the_calls_still_shows_a_number_never_seen | backend：頁面從來沒有出現 85 號，已叫最大號是 86，目前燈號是空白 |  | 刪：改成目前燈號空白時不通知，Example 失敗 |
| test_reminder_decision.py | test_a_number_read_as_the_highest_called_has_appeared | backend：已叫最大號曾經是 85，之後是 86 |  | 刪：改成已叫最大號不算出現過，Example 失敗 |
| test_reminder_decision.py | test_no_line_message_holds_markup_and_a_line_break_is_a_newline | backend：連續第 3 次讀不到院方頁面 | 沒有 Example：給服務負責人的警示，文字沒有標記與錯誤的換行。屬於「給服務負責人的 LINE 警示」 | 留：等「給服務負責人的 LINE 警示」，給服務負責人的警示，文字沒有標記與錯誤的換行 |
| test_scheduler_outbox.py | test_no_reminder_is_sent_while_the_page_is_blank_after_a_call | backend：讀不到 2 次後讀到目前燈號空白的頁面，接著又讀不到、backend：目前燈號變成空白，85 號前面還有 5 人 |  | 刪：改成目前燈號空白時算讀不到，Example 失敗 |
| test_scheduler_outbox.py | test_unavailable_alert_is_created_once_on_third_bad_read | backend：連續第 3 次讀不到院方頁面、backend：連續第 2 次讀不到院方頁面 | 沒有 Example：第 4 次讀不到時不再發。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 刪：改成同一種可以再發，Example 失敗 |
| test_tick_read_flow.py | test_a_stale_read_is_stored_stale_and_still_owes_the_checked_in_reminder | backend：讀不到 2 次後讀到 30 分鐘前的頁面，接著又讀不到 | 沒有 Example：記下讀到的是舊的進度。屬於「判定這次讀到的進度能不能用」 | 留：等「判定這次讀到的進度能不能用」，記下讀到的是舊的進度 |
| test_tick_read_flow.py | test_a_stale_read_ends_a_run_of_failed_reads | backend：讀不到 2 次後讀到 30 分鐘前的頁面，接著又讀不到、backend：讀不到 2 次後讀到 30 分鐘前的頁面，之後又讀不到 2 次 |  | 刪：改成讀到舊的進度後不重算次數，Example 失敗 |
| test_tick_read_flow.py | test_a_clinic_not_started_skip_is_stored_and_ends_a_run_of_failed_reads | backend：讀不到 2 次後讀到還沒開始叫號的頁面，接著又讀不到、backend：讀不到 2 次後讀到還沒開始叫號的頁面，之後又讀不到 2 次 | 沒有 Example：讀取的結果與原因存下來給設定者看。屬於「判定這次讀到的進度能不能用」 | 留：等「判定這次讀到的進度能不能用」，讀取的結果與原因存下來給設定者看 |
| test_tick_read_flow.py | test_a_not_due_skip_without_a_page_changes_nothing | backend：讀不到 2 次後，這次還不到讀取時間、backend：讀不到 2 次後，隔了一次還不到讀取時間，接著又讀不到 | 沒有 Example：沒有讀取時不改讀取的結果與原因存下來給設定者看。屬於「判定這次讀到的進度能不能用」 | 留：等「判定這次讀到的進度能不能用」，沒有讀取時不改讀取的結果與原因存下來給設定者看 |
| test_tick_read_flow.py | test_a_read_without_a_page_stores_its_status_and_raises_the_failed_run | backend：連續第 2 次讀不到院方頁面 | 沒有 Example：各種讀取失敗都算讀不到，以及讀取的結果與原因存下來給設定者看。屬於「判定這次讀到的進度能不能用」 | 留：等「判定這次讀到的進度能不能用」，各種讀取失敗都算讀不到，以及讀取的結果與原因存下來給設定者看 |
| test_tick_read_flow.py | test_three_failed_reads_in_a_row_queue_one_unavailable_message_per_recipient | backend：連續第 3 次讀不到院方頁面 | 沒有 Example：每位通知對象各收到一則，之後不重複。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 刪：改成只發給第一位、同一種可以再發，各自的 Example 失敗 |
| test_ntuh_reader.py | test_three_failed_reads_inside_the_window_send_the_existing_unavailable_alert | backend：連續第 3 次讀不到院方頁面 | 沒有 Example：醫院網站回錯誤時算讀不到，以及讀不到後隔多久再讀。屬於「讀取看診進度」 | 留：等「讀取看診進度」，醫院網站回錯誤時算讀不到，以及讀不到後隔多久再讀 |
| test_ntuh_reader.py | test_blank_list_reads_count_as_unusable_reads_and_never_end_the_clinic | backend：連續第 3 次讀不到院方頁面 | 沒有 Example：門診名單沒有號碼時算讀不到，也不結束追蹤。屬於「讀取看診進度」「自動結束追蹤」 | 留：等「讀取看診進度」，門診名單沒有號碼時算讀不到，也不結束追蹤 |
| test_ntuh_reader.py | test_skipped_ticks_never_count_as_failed_reads | backend：讀不到 2 次後，這次還不到讀取時間 | 沒有 Example：多久讀一次醫院。屬於「讀取看診進度」 | 留：等「讀取看診進度」，多久讀一次醫院 |
| test_ntuh_detail_reading.py | test_a_garbled_detail_light_is_invalid_data_and_reaches_the_family | backend：連續第 3 次讀不到院方頁面 | 沒有 Example：目前燈號不是數字時算讀不到。屬於「讀取看診進度」 | 留：等「讀取看診進度」，目前燈號不是數字時算讀不到 |
| test_ntuh_detail_reading.py | test_a_number_called_past_warns_only_when_it_never_appeared | backend：頁面從來沒有出現 85 號，已叫最大號是 86、backend：85 號列出過，之後頁面只列出 90 號，已叫最大號是 86 | 沒有 Example：從院方頁面讀出號碼清單與已叫最大號。屬於「讀取看診進度」 | 留：等「讀取看診進度」，從院方頁面讀出號碼清單與已叫最大號 |
| test_ntuh_detail_reading.py | test_a_source_that_fails_reaches_the_family_in_any_session | backend：連續第 3 次讀不到院方頁面 | 沒有 Example：三個診次的醫院網站回錯誤都算讀不到。屬於「讀取看診進度」 | 留：等「讀取看診進度」，三個診次的醫院網站回錯誤都算讀不到 |
| test_ntuh_detail_reading.py | test_a_blank_after_the_clinic_called_is_not_a_failure_and_sends_nothing | backend：讀不到 2 次後讀到目前燈號空白的頁面，接著又讀不到 | 沒有 Example：從院方頁面讀出叫號後空白，以及仍顯示已叫最大號。屬於「讀取看診進度」「記住已叫最大號與診間狀態」 | 留：等「讀取看診進度」「記住已叫最大號與診間狀態」，從院方頁面讀出叫號後空白，以及仍顯示已叫最大號 |
| test_ntuh_detail_reading.py | test_a_card_that_disappears_before_the_clinic_calls_is_noticed | backend：13:29 名單上找不到此診，13:30 開診時仍找不到 | 沒有 Example：從院方名單讀出找不到門診，設定者立刻看得到。屬於「讀取看診進度」「看診當天的代診與找不到門診」 | 留：等「讀取看診進度」「看診當天的代診與找不到門診」，從院方名單讀出找不到門診，設定者立刻看得到 |
| test_ntuh_detail_reading.py | test_a_redirected_detail_page_stops_reading_the_session_for_the_day | backend：連續第 3 次讀不到院方頁面 | 沒有 Example：被醫院拒絕後當天不再讀取。屬於「暫停讀取醫院」 | 留：等「暫停讀取醫院」，被醫院拒絕後當天不再讀取 |
| test_ntuh_detail_reading.py | test_three_failed_detail_reads_send_one_unavailable_message | backend：連續第 3 次讀不到院方頁面 | 沒有 Example：醫院網站回錯誤時算讀不到；同一則不再發第二次。屬於「讀取看診進度」「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「讀取看診進度」，醫院網站回錯誤時算讀不到 |
| test_visit_day_matching.py | test_an_unlisted_card_sends_nothing_before_the_session_start | backend：還沒到 13:30 開診，名單上找不到此診 | 沒有 Example：從院方名單讀出找不到門診，開診前不算讀不到。屬於「讀取看診進度」 | 留：等「讀取看診進度」，從院方名單讀出找不到門診，開診前不算讀不到 |
| test_visit_day_matching.py | test_an_unlisted_card_counts_as_unusable_once_the_session_has_started | backend：13:29 名單上找不到此診，13:30 開診時仍找不到 | 沒有 Example：從院方名單讀出找不到門診；同一則不再發第二次。屬於「讀取看診進度」「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「讀取看診進度」，從院方名單讀出找不到門診 |
| test_visit_day_matching.py | test_two_cards_that_could_match_warn_from_the_published_start | backend：還沒到 13:30 開診，名單上有兩個門診都符合此診、backend：13:29 名單上有兩個門診符合，13:30 開診時仍有兩個 | 沒有 Example：從院方名單讀出兩個符合的門診；同一則不再發第二次。屬於「讀取看診進度」「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「讀取看診進度」，從院方名單讀出兩個符合的門診 |
| test_ntuh_read_window.py | test_a_page_that_fails_before_the_first_read_neither_blocks_nor_messages | backend：讀不到 2 次後，這次還不到讀取時間 | 沒有 Example：開診前 1 小時才開始讀取。屬於「讀取看診進度」 | 留：等「讀取看診進度」，開診前 1 小時才開始讀取 |
