# 舊測試對照：進度通知規則：還沒報到的家人

| 測試檔 | 測試名稱 | 去處 | 說明 | 接手結果 |
|---|---|---|---|---|
| test_reminder_decision.py | test_a_number_not_checked_in_is_told_it_will_be_called_soon | backend：85 號<狀態>，已叫最大號是 <號碼> |  | 刪：改成不通知快叫到了，Example 失敗 |
| test_reminder_decision.py | test_a_first_visit_number_is_not_checked_in_either | backend：85 號<狀態>，已叫最大號是 <號碼> |  | 刪：改成初診不算還沒報到，Example 失敗 |
| test_reminder_decision.py | test_check_in_soon_is_within_10_below_and_passed_is_past_the_number | backend：85 號<狀態>，已叫最大號是 <號碼>、backend：85 號未報到，已叫最大號是 74、backend：85 號<狀態>，已叫最大號是 <號碼>，已經超過 85 |  | 刪：改成差 10 號不算、差 11 號就算、差 1 號不算、超過 1 號不算，Example 每次都失敗 |
| test_reminder_decision.py | test_a_number_the_clinic_has_called_past_is_told_to_check_in_now | backend：85 號<狀態>，已叫最大號是 <號碼>，已經超過 85 |  | 刪：改成不通知已經叫過，Example 失敗 |
| test_reminder_decision.py | test_a_jump_past_the_number_in_one_read_sends_only_the_passed_message | backend：85 號<狀態>，已叫最大號是 <號碼>，已經超過 85 |  | 刪：改成不通知已經叫過，Example 失敗 |
| test_reminder_decision.py | test_each_of_them_is_sent_once_and_a_later_read_sends_the_next | backend：85 號未報到，已叫最大號從 84 變成 86 | 沒有 Example：每種只發一次。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，每種只發一次 |
| test_reminder_decision.py | test_a_page_frozen_from_an_earlier_session_sends_neither | backend：還沒開始叫號，85 號未報到，頁面留著已叫最大號 <號碼> |  | 刪：改壞後沒有 Example 失敗，只驗證內部做法：醫院讀取程式不會產生這種讀取結果，叫號前的頁面由 Example 檢查 |
| test_reminder_decision.py | test_no_highest_called_sends_neither | backend：85 號未報到，目前燈號是 <燈號>，沒有已叫最大號 |  | 刪：改成沒有已叫最大號就用目前燈號，Example 失敗 |
| test_reminder_decision.py | test_a_check_in_order_clinic_gets_neither | backend：依報到順序看診，85 號未報到，已叫最大號是 <號碼> |  | 刪：改壞後沒有 Example 失敗，只驗證內部做法：醫院讀取程式不會產生這種讀取結果，依報到順序看診的診由 Example 檢查 |
| test_reminder_decision.py | test_a_number_the_page_does_not_list_gets_neither | backend：85 號未報到，接著頁面只列出 90 號，已叫最大號是 86 |  | 刪：改成沒有列出這個號碼也算沒報到，Example 失敗 |
| test_reminder_decision.py | test_a_read_that_lists_no_numbers_gets_neither | backend：頁面沒有看診號碼的清單，已叫最大號是 84 |  | 刪：改成沒有清單也算沒報到，Example 失敗 |
| test_reminder_decision.py | test_being_seen_on_a_number_last_read_as_not_checked_in_sends_one_message | backend：85 號從<狀態>變成看診中 |  | 刪：改成上次未報到、上次初診時不發，各自的 Example 失敗 |
| test_reminder_decision.py | test_a_later_pass_after_the_being_seen_message_sends_nothing_more | backend：85 號通知過診間正在叫，之後又變回未報到，已叫最大號是 86 |  | 刪：改成診間正在叫另算一種，Example 失敗 |
| test_reminder_decision.py | test_being_seen_sends_nothing_without_a_not_checked_in_read_before | backend：85 號第一次出現在頁面就是看診中、backend：85 號連續兩次讀到都是看診中、backend：85 號從已報到變成看診中 |  | 刪：改成第一次讀到、連續看診、報到過也發，各自的 Example 失敗 |
| test_reminder_decision.py | test_after_the_passed_message_a_later_being_seen_read_sends_nothing | backend：85 號通知過已經叫過，之後看診中 |  | 刪：改成診間正在叫另算一種，Example 失敗 |
| test_reminder_decision.py | test_being_seen_on_a_checked_in_number_sends_nothing | backend：85 號從已報到變成看診中 |  | 刪：改成報到過也發，Example 失敗 |
| test_reminder_decision.py | test_a_number_labelled_highest_called_may_have_been_called | backend：85 號<狀態>，頁面把 85 標示成已叫最大號 | 沒有 Example：標示的號碼不記成已叫最大號。屬於「記住已叫最大號與診間狀態」 | 留：等「記住已叫最大號與診間狀態」，標示的號碼不記成已叫最大號 |
| test_reminder_decision.py | test_the_may_have_been_called_message_needs_every_condition | backend：85 號未報到，標示成已叫最大號，也還列在預計叫號、backend：85 號未報到，標示成已叫最大號，目前燈號也是 85、backend：85 號未報到，頁面把 84 標示成已叫最大號、backend：還沒開始叫號，85 號未報到，頁面把 85 標示成已叫最大號、backend：85 號已報到，頁面把 85 標示成已叫最大號 |  | 刪：改成不看預計叫號、目前燈號、標示的號碼、有沒有開始叫號、有沒有報到，各自的 Example 失敗；依報到順序看診的診不會產生這種讀取結果 |
| test_reminder_decision.py | test_a_blank_light_after_the_last_call_still_may_have_been_called | backend：85 號未報到，頁面把 85 標示成已叫最大號，目前燈號是空白 | 沒有 Example：同一則不再發第二次。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，同一則不再發第二次 |
| test_reminder_decision.py | test_may_have_been_called_is_more_urgent_than_check_in_soon | backend：85 號未報到，已叫最大號是 80，頁面把 85 標示成已叫最大號 | 沒有 Example：沒有發出的快叫到了算已發過。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，沒有發出的快叫到了算已發過 |
| test_reminder_decision.py | test_after_the_passed_kind_the_label_and_a_later_call_send_nothing | backend：85 號通知過可能已經叫過，之後已叫最大號是 86、backend：85 號通知過診間正在叫，之後又變回未報到，頁面把 85 標示成已叫最大號 |  | 刪：改成可能已經叫過另算一種，Example 失敗 |
| test_reminder_decision.py | test_a_read_that_lists_the_number_remembers_its_status | backend：85 號從<狀態>變成看診中 | 沒有 Example：讀不到的次數、記住這個號碼出現過、記住這一診已開始叫號。屬於「進度通知規則：讀不到看診進度」 | 留：等「進度通知規則：讀不到看診進度」，讀不到的次數、記住這個號碼出現過、記住這一診已開始叫號 |
| test_reminder_decision.py | test_a_read_that_lists_numbers_without_the_patients_forgets_the_status | backend：85 號未報到，接著有一次頁面只列出 90 號，然後看診中 | 沒有 Example：讀不到的次數、記住這個號碼出現過、記住這一診已開始叫號，以及算出這個號碼沒列出幾次。屬於「進度通知規則：讀不到看診進度」「自動結束追蹤」 | 留：等「進度通知規則：讀不到看診進度」「自動結束追蹤」，讀不到的次數、記住這個號碼出現過、記住這一診已開始叫號，以及算出這個號碼沒列出幾次 |
| test_reminder_decision.py | test_a_read_that_lists_no_numbers_keeps_the_status | backend：85 號未報到，接著有一次頁面沒有看診號碼的清單，然後看診中 | 沒有 Example：讀不到的次數、記住這個號碼出現過、記住這一診已開始叫號。屬於「進度通知規則：讀不到看診進度」 | 留：等「進度通知規則：讀不到看診進度」，讀不到的次數、記住這個號碼出現過、記住這一診已開始叫號 |
| test_reminder_decision.py | test_an_unusable_read_that_lists_numbers_still_records_the_status | 不寫 | 沒有 Example：不能用的進度仍記下看診號碼的狀態，以及讀不到的次數。屬於「判定這次讀到的進度能不能用」「進度通知規則：讀不到看診進度」 | 留：等「判定這次讀到的進度能不能用」「進度通知規則：讀不到看診進度」，不能用的進度仍記下看診號碼的狀態，以及讀不到的次數 |
| test_reminder_decision.py | test_an_unusable_read_of_another_clinic_keeps_the_status | 不寫 | 沒有 Example：讀到別的診時不改狀態，以及讀不到的次數。屬於「判定這次讀到的進度能不能用」「進度通知規則：讀不到看診進度」 | 留：等「判定這次讀到的進度能不能用」「進度通知規則：讀不到看診進度」，讀到別的診時不改狀態，以及讀不到的次數 |
| test_reminder_decision.py | test_a_failed_read_keeps_the_status | backend：85 號未報到，接著有一次讀不到院方頁面，然後看診中 | 沒有 Example：讀不到的次數、記住這個號碼出現過、記住這一診已開始叫號。屬於「進度通知規則：讀不到看診進度」 | 留：等「進度通知規則：讀不到看診進度」，讀不到的次數、記住這個號碼出現過、記住這一診已開始叫號 |
| test_reminder_decision.py | test_a_skipped_read_that_lists_numbers_records_the_status | backend：還沒開始叫號時 85 號未報到，開始叫號後看診中 | 沒有 Example：讀不到的次數、記住這個號碼出現過、記住這一診已開始叫號。屬於「進度通知規則：讀不到看診進度」 | 留：等「進度通知規則：讀不到看診進度」，讀不到的次數、記住這個號碼出現過、記住這一診已開始叫號 |
| test_reminder_decision.py | test_a_start_read_records_the_status | 不寫 | 沒有 Example：開始追蹤時讀到的狀態也算數。屬於「開始追蹤」「進度通知規則：讀不到看診進度」 | 留：等「開始追蹤」「進度通知規則：讀不到看診進度」，開始追蹤時讀到的狀態也算數 |
| test_reminder_decision.py | test_a_number_not_checked_in_is_told_once_the_clinic_calls_by_check_in_order | backend：依報到順序看診，85 號<狀態> | 沒有 Example：同一則不再發第二次。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，同一則不再發第二次 |
| test_reminder_decision.py | test_the_check_in_order_reminder_may_come_before_the_clinic_calls | backend：依報到順序看診，還沒開始叫號，85 號未報到、backend：依報到順序看診，頁面沒有看診號碼的清單 |  | 刪：改成叫號前不請、沒有清單時不請，各自的 Example 失敗 |
| test_reminder_decision.py | test_the_check_in_order_reminder_is_sent_when_the_page_does_not_list_the_number | backend：依報到順序看診，頁面沒有列出 85 號 |  | 刪：改成沒有列出這個號碼時不請，Example 失敗 |
| test_reminder_decision.py | test_a_number_already_checked_in_is_not_told_to_check_in | backend：85 號是報到順序 22，診間的報到順序可能是上一診留下的 |  | 刪：改成已報到也請家人報到，Example 失敗 |
| test_reminder_decision.py | test_a_check_in_order_clinic_never_sends_a_or_b | backend：依報到順序看診，85 號未報到，已叫最大號是 <號碼> |  | 刪：改成也發已經叫過、也發快叫到了，各自的 Example 失敗 |
| test_reminder_decision.py | test_nothing_is_sent_before_the_sessions_published_start | backend：依報到順序看診，還沒到公告的開診時間，85 號未報到、backend：還沒到公告的開診時間，85 號是報到順序 25 |  | 刪：改成開診時間前就請家人報到，Example 失敗 |
| test_reminder_decision.py | test_no_line_message_holds_markup_and_a_line_break_is_a_newline | backend：85 號<狀態>，已叫最大號是 <號碼>、backend：85 號<狀態>，已叫最大號是 <號碼>，已經超過 85、backend：85 號從<狀態>變成看診中、backend：85 號<狀態>，頁面把 85 標示成已叫最大號、backend：依報到順序看診，85 號<狀態> | 沒有 Example：讀不到看診進度的通知與給服務負責人的警示，文字沒有標記與錯誤的換行。屬於「進度通知規則：讀不到看診進度」「給服務負責人的 LINE 警示」 | 留：等「進度通知規則：讀不到看診進度」「給服務負責人的 LINE 警示」，讀不到看診進度的通知與給服務負責人的警示，文字沒有標記與錯誤的換行 |
| test_reminder_decision.py | test_a_number_remembered_as_checked_in_is_not_told_to_check_in_by_a_list_card | backend：85 號報到過，頁面先沒有列出 85 號，再變成沒有清單 |  | 刪：改成忘記報到過，Example 失敗 |
| test_reminder_decision.py | test_a_check_in_is_remembered_after_reads_that_leave_the_number_out | backend：85 號看診過，之後頁面沒有列出 85 號 | 沒有 Example：算出這個號碼沒列出幾次，以及記住它出現過。屬於「自動結束追蹤」「進度通知規則：讀不到看診進度」 | 留：等「自動結束追蹤」「進度通知規則：讀不到看診進度」，算出這個號碼沒列出幾次，以及記住它出現過 |
| test_not_checked_in_flow.py | test_the_soon_and_passed_messages_each_go_out_once_as_the_clinic_calls_on | backend：85 號<狀態>，已叫最大號是 <號碼>、backend：85 號未報到，已叫最大號從 84 變成 86 | 沒有 Example：每種只發一次。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，每種只發一次 |
| test_not_checked_in_flow.py | test_a_jump_past_the_number_in_one_read_sends_only_the_passed_message | backend：85 號<狀態>，已叫最大號是 <號碼>，已經超過 85 |  | 刪：改成不通知已經叫過，Example 失敗 |
| test_not_checked_in_flow.py | test_being_seen_after_a_not_checked_in_read_sends_its_message_once | backend：85 號從<狀態>變成看診中、backend：85 號連續兩次讀到都是看診中 |  | 刪：改成上次未報到時不發，Example 失敗 |
| test_not_checked_in_flow.py | test_a_skipped_read_that_lists_the_number_records_its_status | backend：還沒開始叫號時 85 號未報到，開始叫號後看診中 |  | 刪：改成叫號前讀到的不算，Example 失敗 |
| test_not_checked_in_flow.py | test_being_seen_after_the_passed_message_sends_nothing_more | backend：85 號通知過已經叫過，之後看診中 |  | 刪：改成診間正在叫另算一種，Example 失敗 |
| test_not_checked_in_flow.py | test_being_seen_with_no_earlier_read_or_after_checking_in_sends_nothing | backend：85 號第一次出現在頁面就是看診中、backend：85 號從已報到變成看診中 |  | 刪：改成第一次讀到、報到過也發，各自的 Example 失敗 |
| test_not_checked_in_flow.py | test_a_frozen_highest_called_from_an_earlier_session_sends_nothing | backend：還沒開始叫號，85 號未報到，頁面留著已叫最大號 <號碼> |  | 刪：改壞後沒有 Example 失敗，只驗證內部做法：醫院讀取程式不會產生這種讀取結果，叫號前的頁面由 Example 檢查 |
| test_not_checked_in_flow.py | test_the_own_status_is_stored_on_the_visit_in_its_typed_column | backend：85 號從<狀態>變成看診中 | 沒有 Example：狀態存進哪個欄位。只驗證內部做法：兩次檢查之間記得狀態，由 Example 檢查 | 刪：只驗證內部做法：狀態存在哪個欄位；改成忘記上次的狀態，Example 失敗 |
| test_not_checked_in_flow.py | test_start_records_the_own_status_of_its_read | 不寫 | 沒有 Example：開始追蹤時讀到的狀態也算數。屬於「開始追蹤」 | 留：等「開始追蹤」，開始追蹤時讀到的狀態也算數 |
| test_not_checked_in_flow.py | test_start_on_a_clinic_not_started_records_the_status_its_page_lists | 不寫 | 沒有 Example：還沒開始叫號時開始追蹤，讀到的狀態也算數。屬於「開始追蹤」 | 留：等「開始追蹤」，還沒開始叫號時開始追蹤，讀到的狀態也算數 |
| test_may_have_been_called_replay.py | test_a_call_between_two_reads_is_told_to_each_recipient_once | backend：85 號<狀態>，頁面把 85 標示成已叫最大號 | 沒有 Example：從擷取到的頁面讀出標示的號碼；每位通知對象各發一次。屬於「讀取看診進度」「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「讀取看診進度」「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，從擷取到的頁面讀出標示的號碼；每位通知對象各發一次 |
| test_ntuh_detail_reading.py | test_a_frozen_highest_called_still_shown_after_a_call_is_not_used | backend：還沒開始叫號，85 號未報到，頁面留著已叫最大號 <號碼> | 沒有 Example：上一診留下的已叫最大號，變過之後才算這一診的。屬於「讀取看診進度」「記住已叫最大號與診間狀態」 | 留：等「讀取看診進度」「記住已叫最大號與診間狀態」，上一診留下的已叫最大號，變過之後才算這一診的 |
| test_ntuh_detail_reading.py | test_a_highest_called_that_changed_may_reach_the_frozen_number_again | backend：85 號<狀態>，已叫最大號是 <號碼> | 沒有 Example：變過之後又回到同一個號碼，算這一診的。屬於「讀取看診進度」「記住已叫最大號與診間狀態」 | 留：等「讀取看診進度」「記住已叫最大號與診間狀態」，變過之後又回到同一個號碼，算這一診的 |
| test_ntuh_detail_reading.py | test_a_label_with_no_frozen_values_to_compare_is_not_trusted | 不寫 | 沒有 Example：沒有更早的頁面可以比對時，不採用標示的已叫最大號。屬於「讀取看診進度」 | 留：等「讀取看診進度」，沒有更早的頁面可以比對時，不採用標示的已叫最大號 |
| test_ntuh_detail_reading.py | test_a_check_in_order_clinic_delivers_its_position_and_reminds_from_it | backend：依報到順序看診，85 號<狀態> | 沒有 Example：報到順序往前後不重複發；讀出報到順序與號碼。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」「讀取看診進度」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」「讀取看診進度」，報到順序往前後不重複發；讀出報到順序與號碼 |
| test_ntuh_afternoon_replay.py | test_a_visit_for_the_number_being_seen_in_a_check_in_order_clinic_is_told_nothing | backend：依報到順序看診，85 號<狀態> | 沒有 Example：從擷取到的頁面讀出這些資料。屬於「讀取看診進度」 | 留：等「讀取看診進度」，從擷取到的頁面讀出這些資料 |
| test_reminder_kinds.py | test_a_number_once_shown_checked_in_is_never_told_to_check_in | backend：85 號報到過，之後頁面又顯示未報到、backend：85 號看診過，之後頁面沒有列出 85 號 | 沒有 Example：離開清單後結束追蹤。屬於「自動結束追蹤」 | 留：等「自動結束追蹤」，離開清單後結束追蹤 |
