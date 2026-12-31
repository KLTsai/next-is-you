# 舊測試對照：進度通知規則：已報到的家人

| 測試檔 | 測試名稱 | 去處 | 說明 | 接手結果 |
|---|---|---|---|---|
| test_reminder_decision.py | test_a_jump_past_the_number_in_one_read_sends_only_the_passed_message | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 刪：改成不通知已經叫過，Example 失敗 |
| test_reminder_decision.py | test_a_checked_in_number_is_told_how_many_people_are_ahead | backend：85 號已報到，前面還有 <人數> 人 |  | 刪：改成不發已報到的通知，Example 失敗 |
| test_reminder_decision.py | test_the_checked_in_text_names_the_highest_called_only_when_the_read_has_one | backend：已叫最大號是 27，85 號前面還有 <人數> 人 |  | 刪：改成已報到的通知不寫已叫最大號，Example 失敗 |
| test_reminder_decision.py | test_getting_close_comes_at_8_people_ahead_and_almost_turn_at_5 | backend：85 號已報到，前面只剩 <人數> 人、backend：已叫最大號是 27，85 號前面還有 <人數> 人 | 沒有 Example：先前已收過的進度通知不再出現。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，先前已收過的進度通知不再出現 |
| test_reminder_decision.py | test_getting_close_names_the_highest_called_when_the_read_has_one | backend：已叫最大號是 27，85 號前面還有 <人數> 人 |  | 刪：改成可以往診間走的通知不寫已叫最大號，Example 失敗 |
| test_reminder_decision.py | test_a_number_listed_in_expected_calls_is_almost_turn_whatever_is_ahead | backend：85 號前面還有 12 人，已經列在預計叫號 |  | 刪：改成不看預計叫號，Example 失敗 |
| test_reminder_decision.py | test_only_the_most_urgent_is_sent_and_the_others_count_as_sent | backend：85 號報到時，前面已經只剩 4 人 | 沒有 Example：沒有發出的兩種算已發過。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，沒有發出的兩種算已發過 |
| test_reminder_decision.py | test_each_reminder_is_sent_once_and_a_later_rise_does_not_re_arm_it | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，整個測試 |
| test_reminder_decision.py | test_people_ahead_are_the_checked_in_and_being_seen_numbers_below_the_patients | backend：比 85 號小的號碼中，5 個已報到、1 個看診中、1 個未報到、1 個初診，86 號也已報到 |  | 刪：改成算到較大的號碼、不算看診中、算到未報到、算到初診，Example 每次都失敗 |
| test_reminder_decision.py | test_the_current_light_alone_never_triggers_a_reminder | backend：目前燈號是 85，85 號還沒報到、backend：目前燈號是 84，85 號已報到，前面還有 12 人 |  | 刪：改成目前燈號到了就發，Example 失敗 |
| test_reminder_decision.py | test_a_read_that_lists_no_numbers_is_never_counted_as_nobody_ahead | backend：目前燈號是 84，頁面沒有看診號碼的清單 | 沒有 Example：記下這一診已開始叫號。屬於「進度通知規則：讀不到看診進度」 | 刪：改成讀到沒有清單的頁面後不重算次數、忘記已開始叫號，各自的 Example 失敗 |
| test_reminder_decision.py | test_a_number_that_is_not_checked_in_gets_none_of_them | backend：85 號的狀態是<狀態>，前面有 3 人已報到、backend：85 號看診中，前面有 3 人已報到 |  | 刪：改成未報到、初診、看診中也發，各自的 Example 失敗 |
| test_reminder_decision.py | test_a_number_the_page_does_not_list_gets_none_of_them | backend：頁面列出 82、83、84 號，沒有 85 號 |  | 刪：改成頁面沒有列出這個號碼也發，Example 失敗 |
| test_reminder_decision.py | test_a_check_in_order_clinic_gets_none_of_them | 不寫 | 沒有 Example：依報到順序看診的診，讀取結果是一般讀取時不發。只驗證內部做法：醫院讀取程式一定把這種診回報成「沒有可比較的號碼」，不會走到這裡，使用者看不出差別 | 刪：改壞後沒有 Example 失敗，只驗證內部做法：醫院讀取程式不會產生這種讀取結果 |
| test_reminder_decision.py | test_a_recipient_already_told_is_not_told_again_while_another_is | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，整個測試 |
| test_reminder_decision.py | test_a_recipient_at_the_cap_of_8_gets_no_reminder_and_is_reported | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，整個測試 |
| test_reminder_decision.py | test_untrusted_or_wrong_scope_read_owes_no_checked_in_reminder | 不寫 | 沒有 Example：全部斷言。屬於「判定這次讀到的進度能不能用」「進度通知規則：讀不到看診進度」 | 留：等「判定這次讀到的進度能不能用」，不可信或別診的進度算讀不到 |
| test_reminder_decision.py | test_third_unusable_read_owes_one_warning_to_those_not_yet_warned | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：讀不到看診進度」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，已經收過這則的通知對象不再收到 |
| test_reminder_decision.py | test_fourth_unusable_read_does_not_repeat_the_warning | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：讀不到看診進度」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，第 4 次讀不到時不再發 |
| test_reminder_decision.py | test_a_warning_the_cap_stops_is_reported_for_that_recipient_only | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，整個測試 |
| test_reminder_decision.py | test_skipped_reminders_and_organizer_notices_do_not_count_toward_the_cap | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，整個測試 |
| test_reminder_decision.py | test_a_read_run_again_from_the_same_state_owes_the_same | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，整個測試 |
| test_reminder_decision.py | test_valid_read_resets_the_unusable_run_and_equality_is_display_only | backend：目前燈號是 84，頁面沒有看診號碼的清單 | 沒有 Example：讀不到的次數歸零，以及記住這個號碼出現過。屬於「進度通知規則：讀不到看診進度」；沒有已叫最大號可以顯示。屬於「記住已叫最大號與診間狀態」 | 留：等「記住已叫最大號與診間狀態」，沒有已叫最大號可以顯示 |
| test_reminder_decision.py | test_a_read_in_this_session_shows_its_highest_called | 不寫 | 沒有 Example：全部斷言。屬於「記住已叫最大號與診間狀態」 | 留：等「記住已叫最大號與診間狀態」，整個測試 |
| test_reminder_decision.py | test_a_highest_called_from_the_frozen_state_is_not_shown | 不寫 | 沒有 Example：全部斷言。屬於「記住已叫最大號與診間狀態」 | 留：等「記住已叫最大號與診間狀態」，整個測試 |
| test_reminder_decision.py | test_an_understood_page_without_a_number_ends_the_unusable_run | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：讀不到看診進度」 | 刪：改成讀到還沒開始叫號的頁面後不重算次數，Example 失敗 |
| test_reminder_decision.py | test_an_understood_page_keeps_its_highest_called_for_the_organizer | 不寫 | 沒有 Example：全部斷言。屬於「記住已叫最大號與診間狀態」 | 留：等「記住已叫最大號與診間狀態」，整個測試 |
| test_reminder_decision.py | test_a_start_read_ends_the_unusable_run | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：讀不到看診進度」 | 留：等「開始追蹤」「記住已叫最大號與診間狀態」，開始追蹤時讀到後次數從 0 開始，以及顯示已叫最大號 |
| test_reminder_decision.py | test_a_skipped_read_with_a_page_ends_a_run_of_unusable_reads | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：讀不到看診進度」 | 留：等「記住已叫最大號與診間狀態」，目前燈號空白時仍顯示已叫最大號 |
| test_reminder_decision.py | test_a_skipped_read_without_a_page_decides_nothing | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：讀不到看診進度」 | 刪：改成沒有讀取也算讀不到、也算讀到，各自的 Example 失敗 |
| test_reminder_decision.py | test_a_number_not_checked_in_is_told_it_will_be_called_soon | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 刪：改成不通知快叫到了，Example 失敗 |
| test_reminder_decision.py | test_a_first_visit_number_is_not_checked_in_either | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 刪：改成初診不算還沒報到，Example 失敗 |
| test_reminder_decision.py | test_check_in_soon_is_within_10_below_and_passed_is_past_the_number | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 刪：改成差 10 號不算、差 11 號就算、差 1 號不算、超過 1 號不算，Example 每次都失敗 |
| test_reminder_decision.py | test_a_number_the_clinic_has_called_past_is_told_to_check_in_now | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 刪：改成不通知已經叫過，Example 失敗 |
| test_reminder_decision.py | test_each_of_them_is_sent_once_and_a_later_read_sends_the_next | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，每種只發一次 |
| test_reminder_decision.py | test_a_page_frozen_from_an_earlier_session_sends_neither | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 刪：改壞後沒有 Example 失敗，只驗證內部做法：醫院讀取程式不會產生這種讀取結果，叫號前的頁面由 Example 檢查 |
| test_reminder_decision.py | test_no_highest_called_sends_neither | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 刪：改成沒有已叫最大號就用目前燈號，Example 失敗 |
| test_reminder_decision.py | test_a_check_in_order_clinic_gets_neither | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 刪：改壞後沒有 Example 失敗，只驗證內部做法：醫院讀取程式不會產生這種讀取結果，依報到順序看診的診由 Example 檢查 |
| test_reminder_decision.py | test_a_number_the_page_does_not_list_gets_neither | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 刪：改成沒有列出這個號碼也算沒報到，Example 失敗 |
| test_reminder_decision.py | test_a_read_that_lists_no_numbers_gets_neither | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 刪：改成沒有清單也算沒報到，Example 失敗 |
| test_reminder_decision.py | test_being_seen_on_a_number_last_read_as_not_checked_in_sends_one_message | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 刪：改成上次未報到、上次初診時不發，各自的 Example 失敗 |
| test_reminder_decision.py | test_a_later_pass_after_the_being_seen_message_sends_nothing_more | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 刪：改成診間正在叫另算一種，Example 失敗 |
| test_reminder_decision.py | test_being_seen_sends_nothing_without_a_not_checked_in_read_before | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 刪：改成第一次讀到、連續看診、報到過也發，各自的 Example 失敗 |
| test_reminder_decision.py | test_after_the_passed_message_a_later_being_seen_read_sends_nothing | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 刪：改成診間正在叫另算一種，Example 失敗 |
| test_reminder_decision.py | test_being_seen_on_a_checked_in_number_sends_nothing | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 刪：改成報到過也發，Example 失敗 |
| test_reminder_decision.py | test_the_cap_of_8_stops_the_not_checked_in_messages_too | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，整個測試 |
| test_reminder_decision.py | test_a_number_labelled_highest_called_may_have_been_called | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 留：等「記住已叫最大號與診間狀態」，標示的號碼不記成已叫最大號 |
| test_reminder_decision.py | test_the_may_have_been_called_message_needs_every_condition | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 刪：改成不看預計叫號、目前燈號、標示的號碼、有沒有開始叫號、有沒有報到，各自的 Example 失敗；依報到順序看診的診不會產生這種讀取結果 |
| test_reminder_decision.py | test_a_blank_light_after_the_last_call_still_may_have_been_called | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，同一則不再發第二次 |
| test_reminder_decision.py | test_may_have_been_called_is_more_urgent_than_check_in_soon | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，沒有發出的快叫到了算已發過 |
| test_reminder_decision.py | test_after_the_passed_kind_the_label_and_a_later_call_send_nothing | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 刪：改成可能已經叫過另算一種，Example 失敗 |
| test_reminder_decision.py | test_a_read_that_lists_the_number_remembers_its_status | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 刪：改成讀到後不重算次數、忘記出現過、忘記已開始叫號，各自的 Example 失敗 |
| test_reminder_decision.py | test_a_read_that_lists_numbers_without_the_patients_forgets_the_status | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 留：等「自動結束追蹤」，算出這個號碼沒列出幾次 |
| test_reminder_decision.py | test_a_read_that_lists_no_numbers_keeps_the_status | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 刪：改成讀到後不重算次數、忘記出現過、忘記已開始叫號，各自的 Example 失敗 |
| test_reminder_decision.py | test_an_unusable_read_that_lists_numbers_still_records_the_status | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 留：等「判定這次讀到的進度能不能用」，不能用的進度仍記下看診號碼的狀態，並算一次讀不到 |
| test_reminder_decision.py | test_an_unusable_read_of_another_clinic_keeps_the_status | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 留：等「判定這次讀到的進度能不能用」，讀到別的診時不改狀態，並算一次讀不到 |
| test_reminder_decision.py | test_a_failed_read_keeps_the_status | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 刪：改成讀到後不重算次數、忘記出現過、忘記已開始叫號，各自的 Example 失敗 |
| test_reminder_decision.py | test_a_skipped_read_that_lists_numbers_records_the_status | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 刪：改成讀到後不重算次數、忘記出現過、忘記已開始叫號，各自的 Example 失敗 |
| test_reminder_decision.py | test_a_start_read_records_the_status | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 留：等「開始追蹤」，開始追蹤時讀到的狀態也算數 |
| test_reminder_decision.py | test_a_number_not_checked_in_is_told_once_the_clinic_calls_by_check_in_order | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，同一則不再發第二次 |
| test_reminder_decision.py | test_the_check_in_order_reminder_may_come_before_the_clinic_calls | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 刪：改成叫號前不請、沒有清單時不請，各自的 Example 失敗 |
| test_reminder_decision.py | test_the_check_in_order_reminder_is_sent_when_the_page_does_not_list_the_number | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 刪：改成沒有列出這個號碼時不請，Example 失敗 |
| test_reminder_decision.py | test_a_number_already_checked_in_is_not_told_to_check_in | backend：85 號是報到順序 22，診間的報到順序可能是上一診留下的 | 沒有 Example：已報到就不再請家人報到。屬於「進度通知規則：還沒報到的家人」 | 刪：改成已報到也請家人報到，Example 失敗 |
| test_reminder_decision.py | test_a_check_in_order_clinic_never_sends_a_or_b | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 刪：改成也發已經叫過、也發快叫到了，各自的 Example 失敗 |
| test_reminder_decision.py | test_people_ahead_are_the_patients_check_in_minus_the_clinics_position | backend：85 號是報到順序 <順序>，和診間看到的相差 <人數> |  | 刪：改成人數多 1、不寫診間的報到順序，Example 都失敗 |
| test_reminder_decision.py | test_getting_close_and_almost_turn_follow_the_people_ahead | backend：85 號是報到順序 <順序>，和診間看到的只差 <人數>、backend：85 號是報到順序 <順序>，診間已看到報到順序 20 | 沒有 Example：沒有發出的種類算已發過。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，沒有發出的種類算已發過 |
| test_reminder_decision.py | test_a_number_in_the_expected_calls_is_almost_turn_whatever_is_ahead | backend：85 號是報到順序 40，已經列在預計叫號 |  | 刪：改成不看預計叫號，Example 失敗 |
| test_reminder_decision.py | test_a_senior_read_counts_from_the_last_known_check_in_position | backend：85 號是報到順序 32，診間看到報到順序 20 後改叫敬老號 | 沒有 Example：沒有發出的種類算已發過。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，沒有發出的種類算已發過 |
| test_reminder_decision.py | test_a_senior_read_with_no_known_check_in_position_owes_nothing | backend：85 號是報到順序 26，頁面還沒有顯示過診間的報到順序 |  | 刪：改成不知道診間的報到順序也發，Example 失敗 |
| test_reminder_decision.py | test_a_check_in_order_clinic_whose_position_never_moved_sends_nothing | backend：85 號是報到順序 22，診間的報到順序可能是上一診留下的 | 沒有 Example：還不把頁面當成這一診的號碼清單。屬於「自動結束追蹤」 | 留：等「自動結束追蹤」，還不把頁面當成這一診的號碼清單 |
| test_reminder_decision.py | test_a_number_being_seen_in_a_check_in_order_clinic_sends_none | backend：診間正在看 85 號 |  | 刪：改成看診中也發，Example 失敗 |
| test_reminder_decision.py | test_a_patient_ahead_of_the_clinic_is_not_told_a_negative_count | backend：85 號是報到順序 <順序>，診間已看到報到順序 20 | 沒有 Example：已報到通知的文字是「前面約 0 人」。只驗證內部做法：同時符合快輪到了，這則已報到通知不會發出，使用者看不到這段文字 | 刪：改壞後沒有 Example 失敗，只驗證內部做法：檢查的是不會發出的文字 |
| test_reminder_decision.py | test_the_cap_of_8_stops_a_check_in_order_reminder_too | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，整個測試 |
| test_reminder_decision.py | test_a_number_remembered_as_checked_in_is_not_told_to_check_in_by_a_list_card | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 刪：改成忘記報到過，Example 失敗 |
| test_reminder_decision.py | test_a_check_in_is_remembered_after_reads_that_leave_the_number_out | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」 | 留：等「自動結束追蹤」，算出這個號碼沒列出幾次 |
| test_reminder_decision.py | test_nothing_is_sent_before_the_sessions_published_start | backend：還沒到公告的開診時間，85 號是報到順序 25 | 沒有 Example：還沒報到的看診號碼在開診時間前也不發。屬於「進度通知規則：還沒報到的家人」 | 刪：改成開診時間前就請家人報到，Example 失敗 |
| test_reminder_decision.py | test_a_card_not_found_or_matched_twice_warns_on_the_first_read | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：讀不到看診進度」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，同一則不再發第二次 |
| test_reminder_decision.py | test_an_unreadable_source_sends_nothing_before_the_published_start | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：讀不到看診進度」 | 刪：改成開診前也通知、開診前讀不到不計次數，各自的 Example 失敗 |
| test_reminder_decision.py | test_a_source_still_unreadable_at_the_published_start_warns_once_then | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：讀不到看診進度」 | 刪：改成只在剛好第 3 次時通知，Example 失敗 |
| test_reminder_decision.py | test_a_clinic_already_calling_opens_the_gate_before_the_published_start | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：讀不到看診進度」 | 刪：改成忘記已開始叫號，Example 失敗 |
| test_reminder_decision.py | test_a_usable_read_after_the_warning_resumes_reminders_without_a_recovery | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：讀不到看診進度」 | 刪：改成通知過就不再發別的、恢復時也通知，各自的 Example 失敗 |
| test_reminder_decision.py | test_a_number_not_yet_called_past_is_not_reported_as_never_seen | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：讀不到看診進度」 | 刪：改成沒有已叫最大號也算、已叫最大號差 1 號也算，各自的 Example 失敗 |
| test_reminder_decision.py | test_a_number_called_past_that_never_appeared_warns_once | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：讀不到看診進度」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，同一則不再發第二次 |
| test_reminder_decision.py | test_a_number_listed_once_is_never_reported_as_never_seen | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：讀不到看診進度」 | 刪：改成只看這次有沒有出現，Example 失敗 |
| test_reminder_decision.py | test_a_number_the_page_names_outside_its_list_has_appeared | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：讀不到看診進度」 | 刪：改成預計叫號、目前燈號不算出現過，各自的 Example 失敗 |
| test_reminder_decision.py | test_a_read_that_lists_no_numbers_is_no_evidence_of_never_seen | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：讀不到看診進度」 | 刪：改成沒有清單、清單是空的也算沒有出現過，各自的 Example 失敗 |
| test_reminder_decision.py | test_a_highest_called_left_from_an_earlier_session_proves_nothing | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：讀不到看診進度」 | 刪：改壞後沒有 Example 失敗，只驗證內部做法：醫院讀取程式不會產生這種讀取結果，叫號前的頁面由 Example 檢查 |
| test_reminder_decision.py | test_a_blank_page_after_the_calls_still_shows_a_number_never_seen | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：讀不到看診進度」 | 刪：改成目前燈號空白時不通知，Example 失敗 |
| test_reminder_decision.py | test_the_warning_takes_one_of_the_8_messages | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，整個測試 |
| test_reminder_decision.py | test_a_number_read_as_the_highest_called_has_appeared | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：讀不到看診進度」 | 刪：改成已叫最大號不算出現過，Example 失敗 |
| test_reminder_decision.py | test_no_line_message_holds_markup_and_a_line_break_is_a_newline | backend：85 號已報到，前面還有 <人數> 人、backend：85 號已報到，前面只剩 <人數> 人、backend：85 號已報到，前面不到 6 人，還有 <人數> 人、backend：已叫最大號是 27，85 號前面還有 <人數> 人、backend：85 號是報到順序 <順序>，和診間看到的相差 <人數>、backend：85 號是報到順序 <順序>，和診間看到的只差 <人數>、backend：85 號是報到順序 <順序>，診間已看到報到順序 20 | 沒有 Example：其他種類的進度通知與給服務負責人的警示，文字沒有標記與錯誤的換行。屬於「進度通知規則：還沒報到的家人」「進度通知規則：讀不到看診進度」「給服務負責人的 LINE 警示」 | 留：等「給服務負責人的 LINE 警示」，給服務負責人的警示，文字沒有標記與錯誤的換行 |
| test_reminder_decision.py | test_a_queued_message_the_next_read_contradicts_is_cancelled | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，整個測試 |
| test_reminder_decision.py | test_a_queued_message_gives_way_to_a_more_urgent_one | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，整個測試 |
| test_reminder_decision.py | test_a_superseded_message_is_not_queued_again_by_the_next_read | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，整個測試 |
| test_reminder_decision.py | test_a_message_never_requested_takes_the_latest_figures | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，整個測試 |
| test_reminder_decision.py | test_a_queued_checked_in_message_names_the_people_ahead_now | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，整個測試 |
| test_reminder_decision.py | test_a_message_already_requested_keeps_its_text | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，整個測試 |
| test_reminder_decision.py | test_a_queued_passed_message_takes_the_text_the_page_supports | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，整個測試 |
| test_reminder_decision.py | test_a_queued_passed_message_is_cancelled_once_the_patient_checks_in | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，整個測試 |
| test_reminder_decision.py | test_each_recipient_keeps_only_what_the_page_supports | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，整個測試 |
| test_reminder_decision.py | test_a_blank_page_after_the_calls_cancels_check_in_soon_once_passed | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，整個測試 |
| test_reminder_decision.py | test_a_failed_refused_or_missing_read_cancels_nothing | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，整個測試 |
| test_reminder_decision.py | test_a_page_of_another_clinic_cancels_nothing | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，整個測試 |
| test_reminder_decision.py | test_an_old_page_still_cancels | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，整個測試 |
| test_reminder_decision.py | test_a_queued_check_in_order_message_is_cancelled_at_being_seen | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，整個測試 |
| test_reminder_decision.py | test_a_queued_check_in_order_message_takes_the_latest_figures | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，整個測試 |
| test_reminder_decision.py | test_a_page_that_lists_no_numbers_cancels_only_what_it_answers | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，整個測試 |
| test_scheduler_outbox.py | test_duplicate_ticks_reading_the_same_page_create_one_event | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，整個測試 |
| test_scheduler_outbox.py | test_each_reminder_is_sent_once_while_the_queue_moves_up_and_down | backend：85 號已報到，前面還有 <人數> 人、backend：85 號已報到，前面只剩 <人數> 人、backend：85 號已報到，前面不到 6 人，還有 <人數> 人 | 沒有 Example：人數上下變動時，每種只發一次。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，人數上下變動時，每種只發一次 |
| test_scheduler_outbox.py | test_checking_in_with_4_people_ahead_sends_only_the_last_reminder | backend：85 號報到時，前面已經只剩 4 人 | 沒有 Example：沒有發出的兩種算已發過，之後人數變多也不補發。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，沒有發出的兩種算已發過，之後人數變多也不補發 |
| test_scheduler_outbox.py | test_the_current_light_alone_sends_nothing | backend：目前燈號是 84，頁面沒有看診號碼的清單、backend：目前燈號是 84，85 號已報到，前面還有 12 人、backend：目前燈號是 85，85 號還沒報到 |  | 刪：改成沒有列出號碼時依目前燈號發，Example 失敗 |
| test_scheduler_outbox.py | test_a_read_that_lists_no_numbers_sends_nothing_from_people_ahead | backend：目前燈號是 84，頁面沒有看診號碼的清單 |  | 刪：改成沒有列出號碼當成前面 0 人，Example 失敗 |
| test_scheduler_outbox.py | test_a_number_being_seen_gets_none_of_the_checked_in_reminders | backend：85 號看診中，前面有 3 人已報到 |  | 刪：改成看診中也發，Example 失敗 |
| test_scheduler_outbox.py | test_a_number_checked_in_before_the_clinic_calls_is_told_once_it_has | backend：還沒開始叫號，85 號已報到，前面還有 5 人、backend：叫號前 85 號前面有 5 人，開始叫號後有 6 人 | 沒有 Example：沒有發出的已報到通知算已發過。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，沒有發出的已報到通知算已發過 |
| test_scheduler_outbox.py | test_no_reminder_is_sent_while_the_page_is_blank_after_a_call | backend：目前燈號變成空白，85 號前面還有 5 人、backend：目前燈號空白過，恢復後 85 號前面還有 5 人 | 沒有 Example：讀不到一次時不發，這個測試給的空白頁面其實走的是讀不到的路。屬於「進度通知規則：讀不到看診進度」 | 刪：改成目前燈號空白時算讀不到，Example 失敗 |
| test_scheduler_outbox.py | test_the_same_page_read_again_after_an_outage_sends_nothing | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，整個測試 |
| test_tick_read_flow.py | test_a_stale_read_is_stored_stale_and_still_owes_the_checked_in_reminder | backend：院方頁面是 <分鐘> 分鐘前讀到的，85 號前面還有 12 人 | 沒有 Example：記下讀到的是舊的進度，讀不到的次數歸零。屬於「判定這次讀到的進度能不能用」「進度通知規則：讀不到看診進度」 | 留：等「判定這次讀到的進度能不能用」，記下讀到的是舊的進度 |
| test_tick_read_flow.py | test_a_stale_read_ends_a_run_of_failed_reads | backend：院方頁面是 <分鐘> 分鐘前讀到的，85 號前面還有 12 人 | 沒有 Example：舊的進度也讓讀不到的次數歸零。屬於「進度通知規則：讀不到看診進度」 | 刪：改成讀到舊的進度後不重算次數，Example 失敗 |
| test_ntuh_detail_reading.py | test_the_frozen_highest_called_never_looks_like_a_later_block | backend：85 號已報到，前面還有 <人數> 人 | 沒有 Example：上一診留下的已叫最大號不會被當成新的一段看診。屬於「讀取看診進度」 | 留：等「讀取看診進度」，上一診留下的已叫最大號不會被當成新的一段看診 |
| test_ntuh_detail_reading.py | test_a_frozen_check_in_position_owes_nothing_until_it_has_changed | backend：85 號是報到順序 26，頁面還沒有顯示過診間的報到順序、backend：85 號是報到順序 <順序>，診間已看到報到順序 20 | 沒有 Example：上一診留下的報到順序，變過之後才算這一診的。屬於「讀取看診進度」「記住已叫最大號與診間狀態」 | 留：等「讀取看診進度」「記住已叫最大號與診間狀態」，上一診留下的報到順序，變過之後才算這一診的 |
| test_ntuh_detail_reading.py | test_a_page_that_has_not_moved_is_not_a_call_whatever_the_card_shows | backend：還沒開始叫號，85 號已報到，前面還有 5 人、backend：85 號已報到，前面還有 <人數> 人 | 沒有 Example：頁面沒有變過時，不能當成已開始叫號。屬於「讀取看診進度」 | 留：等「讀取看診進度」，頁面沒有變過時，不能當成已開始叫號 |
| test_ntuh_detail_reading.py | test_a_session_reads_and_reminds_the_same_whichever_session_it_is | backend：已叫最大號是 27，85 號前面還有 <人數> 人 | 沒有 Example：上午、下午、夜間讀到的結果相同。屬於「讀取看診進度」 | 留：等「讀取看診進度」，上午、下午、夜間讀到的結果相同 |
| test_ntuh_detail_reading.py | test_a_card_without_a_detail_link_is_read_from_the_list | backend：目前燈號是 84，頁面沒有看診號碼的清單 | 沒有 Example：沒有頁面連結時改讀門診清單。屬於「讀取看診進度」 | 留：等「讀取看診進度」，沒有頁面連結時改讀門診清單 |
| test_ntuh_detail_reading.py | test_a_blank_after_the_clinic_called_is_not_a_failure_and_sends_nothing | backend：目前燈號變成空白，85 號前面還有 5 人 | 沒有 Example：空白不算讀不到，已叫最大號繼續顯示。屬於「判定這次讀到的進度能不能用」「記住已叫最大號與診間狀態」 | 留：等「判定這次讀到的進度能不能用」「記住已叫最大號與診間狀態」，空白不算讀不到，已叫最大號繼續顯示 |
| test_ntuh_detail_reading.py | test_a_check_in_order_clinic_delivers_its_position_and_reminds_from_it | backend：85 號是報到順序 <順序>，診間已看到報到順序 20 | 沒有 Example：先請家人報到。屬於「進度通知規則：還沒報到的家人」；報到順序往前後不重複發。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」；讀出報到順序與號碼。屬於「讀取看診進度」 | 留：等「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」「讀取看診進度」，報到順序往前後不重複發；讀出報到順序與號碼 |
| test_ntuh_detail_reading.py | test_the_reminders_follow_the_detail_page_whatever_the_list_says | backend：已叫最大號是 27，85 號前面還有 <人數> 人、backend：目前燈號是 84，85 號已報到，前面還有 12 人 | 沒有 Example：清單的號碼不影響讀取結果。屬於「讀取看診進度」；每種只發一次。屬於「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「讀取看診進度」「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，清單的號碼不影響讀取結果；每種只發一次 |
| test_ntuh_detail_reading.py | test_a_visit_started_days_ahead_reads_the_detail_page_on_its_day | backend：85 號已報到，前面還有 <人數> 人、backend：85 號已報到，前面只剩 <人數> 人、backend：85 號已報到，前面不到 6 人，還有 <人數> 人 | 沒有 Example：看診當天才讀頁面，以及連結只保留當天。屬於「讀取看診進度」 | 留：等「讀取看診進度」，看診當天才讀頁面，以及連結只保留當天 |
| test_ntuh_read_window.py | test_a_clinic_that_first_calls_late_in_its_session_is_still_followed | backend：85 號已報到，前面還有 <人數> 人 | 沒有 Example：很晚才開始叫號時仍繼續讀取。屬於「讀取看診進度」 | 留：等「讀取看診進度」，很晚才開始叫號時仍繼續讀取 |
| test_ntuh_afternoon_replay.py | test_a_visit_for_the_number_being_seen_in_a_check_in_order_clinic_is_told_nothing | backend：診間正在看 85 號、backend：85 號是報到順序 <順序>，診間已看到報到順序 20 | 沒有 Example：從擷取到的頁面讀出這些資料。屬於「讀取看診進度」；還沒報到的號碼收到請盡早報到。屬於「進度通知規則：還沒報到的家人」 | 留：等「讀取看診進度」，從擷取到的頁面讀出這些資料 |
| test_ntuh_afternoon_replay.py | test_a_read_an_hour_before_the_published_start_is_marked_early | backend：還沒到公告的開診時間，85 號是報到順序 25 | 沒有 Example：讀取程式標出這次讀取早於開診時間。屬於「讀取看診進度」 | 留：等「讀取看診進度」，讀取程式標出這次讀取早於開診時間 |
| test_not_checked_in_flow.py | test_being_seen_with_no_earlier_read_or_after_checking_in_sends_nothing | backend：85 號看診中，前面有 3 人已報到 | 沒有 Example：沒有收到診間正在叫號的通知。屬於「進度通知規則：還沒報到的家人」 | 刪：改成第一次讀到、報到過也發，各自的 Example 失敗 |
| test_number_left_list.py | test_a_checked_in_number_already_told_almost_turn_ends_silently | backend：85 號已報到，前面不到 6 人，還有 <人數> 人 | 沒有 Example：收過快輪到了之後，號碼離開清單就直接結束。屬於「自動結束追蹤」 | 留：等「自動結束追蹤」，收過快輪到了之後，號碼離開清單就直接結束 |
| test_reminder_kinds.py | test_a_number_once_shown_checked_in_is_never_told_to_check_in | 不寫 | 沒有 Example：全部斷言。屬於「進度通知規則：還沒報到的家人」「自動結束追蹤」 | 留：等「自動結束追蹤」，離開清單後結束追蹤 |
| test_start_stop_during_interruption.py | test_after_resume_a_visit_started_while_interrupted_sends_from_a_fresh_read | backend：85 號已報到，前面還有 <人數> 人 | 沒有 Example：恢復發送後，依最新讀到的進度才發。屬於「暫停與恢復發送」 | 留：等「暫停與恢復發送」，恢復發送後，依最新讀到的進度才發 |
| test_local_acceptance.py | test_local_http_acceptance_journey | backend：85 號已報到，前面還有 <人數> 人 | 沒有 Example：從登入、建立草稿、開始追蹤的整段流程，以及同一頁不重複發。屬於「設定者登入與登出」「邀請家人」「建立與修正草稿」「開始追蹤」「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」 | 留：等「設定者登入與登出」「邀請家人」「建立與修正草稿」「開始追蹤」「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」，從登入、建立草稿、開始追蹤的整段流程，以及同一頁不重複發 |
| test_local_acceptance.py | test_local_browser_acceptance_journey | backend：85 號已報到，前面還有 <人數> 人 | 沒有 Example：瀏覽器上從登入、建立草稿到開始追蹤的整段流程。屬於「設定者登入與登出」「邀請家人」「建立與修正草稿」「開始追蹤」「查看追蹤清單」 | 留：等「設定者登入與登出」「邀請家人」「建立與修正草稿」「開始追蹤」「查看追蹤清單」，瀏覽器上從登入、建立草稿到開始追蹤的整段流程 |
| test_rehearsal.py | test_rehearsal_expired_reminder_offers_no_correction | backend：85 號已報到，前面還有 <人數> 人 | 沒有 Example：看診日期已過的卡片不能修正。屬於「自動結束追蹤」「查看追蹤清單」 | 留：等「自動結束追蹤」「查看追蹤清單」，看診日期已過的卡片不能修正 |
