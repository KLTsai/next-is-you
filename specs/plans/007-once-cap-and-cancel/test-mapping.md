# 舊測試對照：進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知

| 測試檔 | 測試名稱 | 去處 | 說明 | 接手結果 |
|---|---|---|---|---|
| test_reminder_decision.py | test_only_the_most_urgent_is_sent_and_the_others_count_as_sent | backend：前面 4 人時只通知快輪到了，之後前面變成 12 人、backend：前面 4 人時只通知快輪到了，之後前面變成 7 人 |  | 刪：改成沒有發出的種類之後可以補發，Example 失敗 |
| test_reminder_decision.py | test_each_reminder_is_sent_once_and_a_later_rise_does_not_re_arm_it | backend：通知過可以往診間走，前面從 8 人變多到 12 人，再剩 7 人、backend：通知過快輪到了，前面從 5 人變多到 9 人，再剩 4 人、backend：前面 4 人時只通知快輪到了，之後前面變成 7 人 |  | 刪：改成同一種可以再發、沒有發出的種類之後可以補發，各自的 Example 失敗 |
| test_reminder_decision.py | test_getting_close_comes_at_8_people_ahead_and_almost_turn_at_5 | backend：通知過可以往診間走，前面從 8 人變多到 12 人，再剩 7 人、backend：通知過快輪到了，前面從 5 人變多到 9 人，再剩 4 人 |  | 刪：改成同一種可以再發，Example 失敗 |
| test_reminder_decision.py | test_getting_close_and_almost_turn_follow_the_people_ahead | backend：前面 4 人時只通知快輪到了，之後前面變成 12 人、backend：前面 6 人時只通知可以往診間走，之後前面變成 12 人 |  | 刪：改成沒有發出的種類之後可以補發，Example 失敗 |
| test_reminder_decision.py | test_a_senior_read_counts_from_the_last_known_check_in_position | backend：前面 4 人時只通知快輪到了，之後前面變成 12 人 |  | 刪：改成沒有發出的種類之後可以補發，Example 失敗 |
| test_reminder_decision.py | test_may_have_been_called_is_more_urgent_than_check_in_soon | backend：只通知可能已經叫過，之後頁面不再標示 85 號，已叫最大號是 80 |  | 刪：改成沒有發出的種類之後可以補發，Example 失敗 |
| test_reminder_decision.py | test_each_of_them_is_sent_once_and_a_later_read_sends_the_next | backend：通知過快叫到了，已叫最大號從 80 變成 84、backend：通知過已經叫過，已叫最大號從 86 變成 87 |  | 刪：改成同一種可以再發，Example 失敗 |
| test_reminder_decision.py | test_a_blank_light_after_the_last_call_still_may_have_been_called | backend：通知過可能已經叫過，頁面仍把 85 標示成已叫最大號 |  | 刪：改成同一種可以再發，Example 失敗 |
| test_reminder_decision.py | test_a_number_not_checked_in_is_told_once_the_clinic_calls_by_check_in_order | backend：依報到順序看診，通知過盡早報到，85 號仍未報到 |  | 刪：改成同一種可以再發，Example 失敗 |
| test_reminder_decision.py | test_a_number_called_past_that_never_appeared_warns_once | backend：因 85 號沒有出現過而通知過無法取得進度，已叫最大號從 86 變成 87 |  | 刪：改成同一種可以再發，Example 失敗 |
| test_reminder_decision.py | test_a_card_not_found_or_matched_twice_warns_on_the_first_read | backend：通知過無法取得進度，名單上仍找不到此診 |  | 刪：改成同一種可以再發，Example 失敗 |
| test_reminder_decision.py | test_fourth_unusable_read_does_not_repeat_the_warning | backend：通知過無法取得進度，第 4 次仍讀不到 |  | 刪：改成同一種可以再發，Example 失敗 |
| test_reminder_decision.py | test_third_unusable_read_owes_one_warning_to_those_not_yet_warned | backend：有兩位通知對象，連續第 3 次讀不到院方頁面、backend：媽媽已收到 8 則，爸爸還沒收過，連續第 3 次讀不到院方頁面 |  | 刪：改成有一位收過就都不發、只發給第一位，各自的 Example 失敗 |
| test_reminder_decision.py | test_a_recipient_already_told_is_not_told_again_while_another_is | backend：媽媽已收到 8 則，爸爸還沒收過，連續第 3 次讀不到院方頁面、backend：通知過已報到，前面從 12 人變成 11 人 |  | 刪：改成有一位收過就都不發、同一種可以再發，各自的 Example 失敗 |
| test_reminder_decision.py | test_a_recipient_at_the_cap_of_8_gets_no_reminder_and_is_reported | backend：媽媽已收到 8 則，85 號未報到，已叫最大號是 84、backend：媽媽已收到 8 則，爸爸還沒收過，85 號未報到，已叫最大號是 84 | 沒有 Example：回報哪位通知對象已達 8 則的上限。屬於「處理需要處理的事項」 | 留：等「處理需要處理的事項」，回報哪位通知對象已達 8 則的上限 |
| test_reminder_decision.py | test_a_warning_the_cap_stops_is_reported_for_that_recipient_only | backend：媽媽已收到 8 則，爸爸還沒收過，連續第 3 次讀不到院方頁面 | 沒有 Example：回報哪位通知對象已達 8 則的上限。屬於「處理需要處理的事項」 | 留：等「處理需要處理的事項」，回報哪位通知對象已達 8 則的上限 |
| test_reminder_decision.py | test_skipped_reminders_and_organizer_notices_do_not_count_toward_the_cap | backend：兩人都收到 6 則，再收到 1 則而另 1 種沒有發出，之後已報到，前面還有 8 人 | 沒有 Example：給設定者的通知不算進 8 則。屬於「給設定者的 LINE 通知」 | 留：等「給設定者的 LINE 通知」，給設定者的通知不算進 8 則 |
| test_reminder_decision.py | test_a_read_run_again_from_the_same_state_owes_the_same | 不寫 | 沒有 Example：同樣的輸入算兩次。只驗證內部做法 | 刪：只驗證內部做法：同樣的輸入算兩次得到同樣的結果 |
| test_reminder_decision.py | test_the_cap_of_8_stops_the_not_checked_in_messages_too | backend：媽媽已收到 8 則，85 號未報到，已叫最大號是 84 | 沒有 Example：回報哪位通知對象已達 8 則的上限。屬於「處理需要處理的事項」 | 留：等「處理需要處理的事項」，回報哪位通知對象已達 8 則的上限 |
| test_reminder_decision.py | test_the_cap_of_8_stops_a_check_in_order_reminder_too | 不寫 | 沒有 Example：回報哪位通知對象已達 8 則的上限。屬於「處理需要處理的事項」 | 留：等「處理需要處理的事項」，回報哪位通知對象已達 8 則的上限 |
| test_reminder_decision.py | test_the_warning_takes_one_of_the_8_messages | backend：媽媽已收到 7 則，連續第 3 次讀不到後收到第 8 則，之後已叫最大號是 84 | 沒有 Example：回報哪位通知對象已達 8 則的上限。屬於「處理需要處理的事項」 | 留：等「處理需要處理的事項」，回報哪位通知對象已達 8 則的上限 |
| test_reminder_decision.py | test_a_queued_message_the_next_read_contradicts_is_cancelled | backend：快叫到了還沒送出，已叫最大號就從 84 變成 86 |  | 刪：改成不取消和最新進度不符的，Example 失敗 |
| test_reminder_decision.py | test_a_queued_message_gives_way_to_a_more_urgent_one | backend：已報到還沒送出，前面就從 12 人剩 4 人 |  | 刪：改成不取消被取代的，Example 失敗 |
| test_reminder_decision.py | test_a_superseded_message_is_not_queued_again_by_the_next_read | backend：已報到還沒送出就改發快輪到了，之後前面仍是 4 人 |  | 刪：改成被取代的可以再發，Example 失敗 |
| test_reminder_decision.py | test_a_message_never_requested_takes_the_latest_figures | backend：已報到還沒送出，前面從 12 人變成 10 人、backend：依報到順序看診，快輪到了還沒送出，診間的報到順序從 8 變成 10 |  | 刪：改成不更新還沒送出的內容，Example 失敗 |
| test_reminder_decision.py | test_a_queued_checked_in_message_names_the_people_ahead_now | backend：已報到還沒送出，前面從 12 人變成 10 人 |  | 刪：改成不更新還沒送出的內容，Example 失敗 |
| test_reminder_decision.py | test_a_message_already_requested_keeps_its_text | backend：已報到沒有回覆，前面從 12 人變成 10 人 |  | 刪：改成連送出過的也更新內容，Example 失敗 |
| test_reminder_decision.py | test_a_queued_passed_message_takes_the_text_the_page_supports | backend：已經叫過還沒送出，85 號就開始看診、backend：已經叫過還沒送出，頁面就只剩把 85 標示成已叫最大號、backend：診間正在叫還沒送出，下一次讀到仍是看診中、backend：診間正在叫還沒送出，就變回未報到，已叫最大號是 86 |  | 刪：改成不更新還沒送出的內容、仍在看診時取消診間正在叫，各自的 Example 失敗 |
| test_reminder_decision.py | test_a_queued_passed_message_is_cancelled_once_the_patient_checks_in | backend：已經叫過還沒送出，85 號就已報到，前面還有 12 人 |  | 刪：改成不取消和最新進度不符的，Example 失敗 |
| test_reminder_decision.py | test_each_recipient_keeps_only_what_the_page_supports | backend：快叫到了還沒送出，已叫最大號就從 84 變成 86 |  | 刪：改成只取消第一位通知對象的，Example 失敗 |
| test_reminder_decision.py | test_a_blank_page_after_the_calls_cancels_check_in_soon_once_passed | backend：快叫到了還沒送出，目前燈號就變成空白，已叫最大號是 86 |  | 刪：改成目前燈號空白時不取消，Example 失敗 |
| test_reminder_decision.py | test_a_failed_refused_or_missing_read_cancels_nothing | backend：快輪到了還沒送出，接著讀不到院方頁面、backend：快輪到了還沒送出，接著還不到讀取時間 |  | 刪：改成讀不到、沒有讀取時也取消，各自的 Example 失敗 |
| test_reminder_decision.py | test_a_page_of_another_clinic_cancels_nothing | 不寫 | 沒有 Example：讀到別的診時不取消。屬於「判定這次讀到的進度能不能用」 | 留：等「判定這次讀到的進度能不能用」，讀到別的診時不取消 |
| test_reminder_decision.py | test_an_old_page_still_cancels | backend：快叫到了還沒送出，就讀到 30 分鐘前的頁面，已叫最大號是 86 |  | 刪：改成舊的進度不取消，Example 失敗 |
| test_reminder_decision.py | test_a_queued_check_in_order_message_is_cancelled_at_being_seen | backend：依報到順序看診，快輪到了還沒送出，85 號就已經在看診 |  | 刪：改成依報到順序看診的診不取消，Example 失敗 |
| test_reminder_decision.py | test_a_queued_check_in_order_message_takes_the_latest_figures | backend：依報到順序看診，快輪到了還沒送出，診間的報到順序從 8 變成 10 |  | 刪：改成不更新還沒送出的內容，Example 失敗 |
| test_reminder_decision.py | test_a_page_that_lists_no_numbers_cancels_only_what_it_answers | backend：快輪到了還沒送出，接著讀到沒有看診號碼清單的頁面、backend：無法取得進度還沒送出，就讀到沒有看診號碼清單的頁面 |  | 刪：改成沒有清單時全部取消、全部不取消，各自的 Example 失敗 |
| test_scheduler_outbox.py | test_duplicate_ticks_reading_the_same_page_create_one_event | backend：通知過已報到，前面從 12 人變成 11 人、backend：通知過已報到，中斷讀取後又讀到相同的進度 |  | 刪：改成同一種可以再發，Example 失敗 |
| test_scheduler_outbox.py | test_each_reminder_is_sent_once_while_the_queue_moves_up_and_down | backend：通知過已報到，前面從 12 人變成 11 人、backend：通知過可以往診間走，前面從 8 人變多到 12 人，再剩 7 人、backend：通知過快輪到了，前面從 5 人變多到 9 人，再剩 4 人 |  | 刪：改成同一種可以再發，Example 失敗 |
| test_scheduler_outbox.py | test_checking_in_with_4_people_ahead_sends_only_the_last_reminder | backend：前面 4 人時只通知快輪到了，之後前面變成 12 人、backend：前面 4 人時只通知快輪到了，之後前面變成 7 人 |  | 刪：改成沒有發出的種類之後可以補發，Example 失敗 |
| test_scheduler_outbox.py | test_a_number_checked_in_before_the_clinic_calls_is_told_once_it_has | backend：前面 6 人時只通知可以往診間走，之後前面變成 12 人 |  | 刪：改成沒有發出的種類之後可以補發，Example 失敗 |
| test_scheduler_outbox.py | test_the_same_page_read_again_after_an_outage_sends_nothing | backend：通知過已報到，中斷讀取後又讀到相同的進度 |  | 刪：改成同一種可以再發，Example 失敗 |
| test_scheduler_outbox.py | test_the_cap_of_8_holds_and_survives_a_restart | backend：媽媽已收到 8 則，85 號未報到，已叫最大號是 84 | 沒有 Example：資料庫自己也拒絕第 9 則，重新啟動後仍有效 | 留：不轉成 BDD |
| test_scheduler_outbox.py | test_each_recipient_is_capped_independently | backend：媽媽已收到 8 則，爸爸還沒收過，85 號未報到，已叫最大號是 84 |  | 刪：改成所有通知對象合計 8 則，Example 失敗 |
| test_scheduler_outbox.py | test_an_unsent_earlier_reminder_is_cancelled_for_a_more_urgent_one | backend：已報到沒有回覆，前面從 12 人剩 4 人 |  | 刪：改成不取消被取代的，Example 失敗 |
| test_scheduler_outbox.py | test_unavailable_alert_is_created_once_on_third_bad_read | backend：通知過無法取得進度，第 4 次仍讀不到 |  | 刪：改成同一種可以再發，Example 失敗 |
| test_scheduler_outbox.py | test_an_alarm_delivered_twice_sends_nothing_twice | 不寫 | 沒有 Example：同一分鐘的檢查被觸發兩次時只發一次。屬於「每分鐘的檢查」 | 留：等「每分鐘的檢查」，同一分鐘的檢查被觸發兩次時只發一次 |
| test_tick_read_flow.py | test_three_failed_reads_in_a_row_queue_one_unavailable_message_per_recipient | backend：有兩位通知對象，連續第 3 次讀不到院方頁面、backend：通知過無法取得進度，第 4 次仍讀不到 |  | 刪：改成只發給第一位、同一種可以再發，各自的 Example 失敗 |
| test_not_checked_in_flow.py | test_the_soon_and_passed_messages_each_go_out_once_as_the_clinic_calls_on | backend：通知過快叫到了，已叫最大號從 80 變成 84、backend：通知過已經叫過，已叫最大號從 86 變成 87 |  | 刪：改成同一種可以再發，Example 失敗 |
| test_may_have_been_called_replay.py | test_a_call_between_two_reads_is_told_to_each_recipient_once | backend：通知過可能已經叫過，頁面仍把 85 標示成已叫最大號 | 沒有 Example：從擷取到的頁面讀出標示的號碼。屬於「讀取看診進度」 | 留：等「讀取看診進度」，從擷取到的頁面讀出標示的號碼 |
| test_ntuh_detail_reading.py | test_the_reminders_follow_the_detail_page_whatever_the_list_says | backend：通知過可以往診間走，前面從 8 人變多到 12 人，再剩 7 人、backend：通知過快輪到了，前面從 5 人變多到 9 人，再剩 4 人 | 沒有 Example：清單的號碼不影響讀取結果。屬於「讀取看診進度」 | 留：等「讀取看診進度」，清單的號碼不影響讀取結果 |
| test_ntuh_detail_reading.py | test_a_check_in_order_clinic_delivers_its_position_and_reminds_from_it | backend：依報到順序看診，通知過快輪到了，診間的報到順序往前後變動 | 沒有 Example：讀出報到順序與號碼。屬於「讀取看診進度」 | 留：等「讀取看診進度」，讀出報到順序與號碼 |
| test_ntuh_detail_reading.py | test_three_failed_detail_reads_send_one_unavailable_message | backend：通知過無法取得進度，第 4 次仍讀不到 | 沒有 Example：醫院網站回錯誤時算讀不到。屬於「讀取看診進度」 | 留：等「讀取看診進度」，醫院網站回錯誤時算讀不到 |
| test_visit_day_matching.py | test_an_unlisted_card_counts_as_unusable_once_the_session_has_started | backend：通知過無法取得進度，名單上仍找不到此診 | 沒有 Example：從院方名單讀出找不到門診。屬於「讀取看診進度」 | 留：等「讀取看診進度」，從院方名單讀出找不到門診 |
| test_visit_day_matching.py | test_two_cards_that_could_match_warn_from_the_published_start | 不寫 | 沒有 Example：從院方名單讀出兩個符合的門診。屬於「讀取看診進度」 | 留：等「讀取看診進度」，從院方名單讀出兩個符合的門診 |
| test_local_acceptance.py | test_local_http_acceptance_journey | backend：通知過已報到，前面從 12 人變成 11 人 | 沒有 Example：從登入、建立草稿、開始追蹤的整段流程。屬於「設定者登入與登出」「邀請家人」「建立與修正草稿」「開始追蹤」 | 留：等「設定者登入與登出」「邀請家人」「建立與修正草稿」「開始追蹤」，從登入、建立草稿、開始追蹤的整段流程 |
| test_cancel_unsupported_messages.py | test_after_an_interruption_only_the_passed_message_is_sent | backend：快叫到了還沒送出，已叫最大號就從 84 變成 86 |  | 刪：改成不取消和最新進度不符的，Example 失敗 |
| test_cancel_unsupported_messages.py | test_a_queued_unavailable_message_is_not_sent_once_the_page_is_back | backend：無法取得進度還沒送出，就讀到 85 號未報到 |  | 刪：改成不取消和最新進度不符的，Example 失敗 |
| test_cancel_unsupported_messages.py | test_an_unavailable_message_cancelled_before_any_request_is_sent_later | backend：無法取得進度還沒送出就取消，之後又連續第 3 次讀不到院方頁面 |  | 刪：改成取消後都不能再發，Example 失敗 |
| test_cancel_unsupported_messages.py | test_an_unavailable_message_cancelled_after_a_request_is_not_sent_again | backend：無法取得進度沒有回覆就取消，之後又連續第 3 次讀不到院方頁面、backend：無法取得進度沒有回覆，之後讀到 85 號未報到 |  | 刪：改成取消後都可以再發、不取消送出過的，各自的 Example 失敗 |
| test_cancel_unsupported_messages.py | test_only_a_requested_cancelled_message_counts_toward_the_cap | backend：兩人都收到 7 則，快叫到了還沒送出，已叫最大號就變成 86、backend：兩人都收到 7 則，快叫到了送出後沒有回覆，已叫最大號變成 86 |  | 刪：改成還沒送出的也算進 8 則、送出過的不算，各自的 Example 失敗 |
| test_cancel_unsupported_messages.py | test_a_cancelled_retry_is_not_retried_counts_and_raises_no_reason | backend：快叫到了沒有回覆，已叫最大號從 84 變成 86 | 沒有 Example：取消重送不算送不出去，不需要設定者處理。屬於「處理需要處理的事項」 | 留：等「處理需要處理的事項」，取消重送不算送不出去，不需要設定者處理 |
| test_cancel_unsupported_messages.py | test_a_cancellation_is_recorded_with_its_cause_and_time_and_not_shown | backend：已經叫過還沒送出，85 號就已報到，前面還有 12 人 | 沒有 Example：追蹤卡片不計入取消的通知，並記下取消的原因與時間。屬於「查看追蹤清單」 | 留：等「查看追蹤清單」，追蹤卡片不計入取消的通知，並記下取消的原因與時間 |
| test_cancel_unsupported_messages.py | test_a_cancellation_or_new_figures_do_not_interrupt_sending | backend：快叫到了沒有回覆，已叫最大號從 84 變成 86 | 沒有 Example：取消不會讓發送暫停。屬於「暫停與恢復發送」 | 留：等「暫停與恢復發送」，取消不會讓發送暫停 |
| test_cancel_unsupported_messages.py | test_a_queued_message_goes_out_with_the_latest_figures | backend：已報到還沒送出，前面從 12 人變成 10 人 | 沒有 Example：更新內容不會讓發送暫停。屬於「暫停與恢復發送」 | 留：等「暫停與恢復發送」，更新內容不會讓發送暫停 |
| test_cancel_unsupported_messages.py | test_the_migration_keeps_every_reminder_and_frees_only_unrequested_ones | 不寫 | 沒有 Example：資料庫遷移 | 留：不轉成 BDD |
| test_reminder_kinds.py | test_the_ninth_reminder_is_refused_for_that_recipient_only | backend：媽媽已收到 8 則，85 號未報到，已叫最大號是 84、backend：媽媽已收到 8 則，爸爸還沒收過，85 號未報到，已叫最大號是 84 |  | 刪：改成上限 9 則、所有通知對象合計 8 則，各自的 Example 失敗 |
| test_reminder_kinds.py | test_a_second_reminder_of_one_kind_is_refused | backend：通知過已報到，前面從 12 人變成 11 人 | 沒有 Example：資料庫自己也拒絕同一種的第二則 | 留：不轉成 BDD |
| test_reminder_kinds.py | test_skipped_reminders_hold_their_kind_and_never_count_or_send | backend：前面 4 人時只通知快輪到了，之後前面變成 12 人、backend：兩人都收到 6 則，再收到 1 則而另 1 種沒有發出，之後已報到，前面還有 8 人 | 沒有 Example：追蹤卡片不計入沒有發出的通知。屬於「查看追蹤清單」 | 留：等「查看追蹤清單」，追蹤卡片不計入沒有發出的通知 |
| test_reminder_kinds.py | test_at_the_cap_a_skipped_reminder_is_still_stored | 不寫 | 沒有 Example：收滿後仍存下沒有發出的種類。只驗證內部做法 | 刪：只驗證內部做法：收滿 8 則後不會再發，沒有發出的有沒有存下來，家人看不出來 |
| test_reminder_kinds.py | test_a_skipped_reminder_stays_skipped_and_no_other_outcome_becomes_it | 不寫 | 沒有 Example：資料庫自己拒絕改變沒有發出的紀錄 | 留：不轉成 BDD |
| test_reminder_kinds.py | test_the_schema_refuses_the_ninth_and_an_unknown_kind | 不寫 | 沒有 Example：資料庫自己拒絕第 9 則與不認得的種類 | 留：不轉成 BDD |
| test_reminder_kinds.py | test_organizer_notices_leave_the_whole_cap_to_reminders | 不寫 | 沒有 Example：給設定者的通知不算進 8 則。屬於「給設定者的 LINE 通知」 | 留：等「給設定者的 LINE 通知」，給設定者的通知不算進 8 則 |
| test_reminder_kinds.py | test_a_retry_under_the_same_key_never_counts_again | 不寫 | 沒有 Example：重送不會重複計算則數。屬於「傳送與重試 LINE 通知」 | 留：等「傳送與重試 LINE 通知」，重送不會重複計算則數 |
| test_reminder_kinds.py | test_a_decision_commits_its_reminders_and_memory_together | 不寫 | 沒有 Example：通知與記住的狀態一起存下來。屬於「每分鐘的檢查」 | 留：等「每分鐘的檢查」，通知與記住的狀態一起存下來 |
| test_reminder_kinds.py | test_a_tick_cut_off_before_its_commit_stores_each_reminder_once | 不寫 | 沒有 Example：檢查中途斷線後重跑，不漏也不重複。屬於「每分鐘的檢查」 | 留：等「每分鐘的檢查」，檢查中途斷線後重跑，不漏也不重複 |
| test_reminder_kinds.py | test_a_capped_unavailable_message_does_not_fail_the_tick_for_others | backend：媽媽已收到 8 則，爸爸還沒收過，連續第 3 次讀不到院方頁面 |  | 刪：改成所有通知對象合計 8 則，Example 失敗 |
| test_reminder_kinds.py | test_the_tick_plan_names_the_recipient_the_cap_blocked | 不寫 | 沒有 Example：回報哪位通知對象已達 8 則的上限。屬於「處理需要處理的事項」 | 留：等「處理需要處理的事項」，回報哪位通知對象已達 8 則的上限 |
| test_resend_after_return.py | test_every_other_reminder_still_holds_its_kind | 不寫 | 沒有 Example：退回草稿再開始後，哪些通知不再發。屬於「門診確認看不成時退回草稿」 | 留：等「門診確認看不成時退回草稿」，退回草稿再開始後，哪些通知不再發 |
