# 舊測試對照：停止追蹤

| 測試檔 | 測試名稱 | 去處 | 說明 | 接手結果 |
|---|---|---|---|---|
| test_stop_routes.py | test_a_stopped_visit_answers_stopped | backend：看診號碼 85 還沒發過任何 LINE 通知 |  | 刪：改成停止後不結束，Example 失敗 |
| test_stop_routes.py | test_a_stop_during_a_send_answers_stopping | backend：小美停止時，LINE 還沒回覆一則進度通知 |  | 刪：改成傳送中停止就回已結束，Example 失敗 |
| test_stop_routes.py | test_a_stop_during_a_send_on_a_changed_send_record_answers_stopping | backend：資料在系統外被改過，LINE 還沒回覆一則進度通知、backend：小美停止後，LINE 收下進度通知時已經暫停發送 | 沒有 Example：停止當下就查得到暫停的原因。屬於「暫停與恢復發送」 | 留：等「暫停與恢復發送」，停止當下就發現發送紀錄對不上而暫停發送 |
| test_stop_routes.py | test_an_unknown_visit_answers_404 | backend：看診號碼 85 結束滿 48 小時，已經刪除 |  | 刪：改成找不到的追蹤回 409，或回已結束，Example 都失敗 |
| test_stop_routes.py | test_a_draft_answers_409 | backend：看診號碼 90 還沒開始追蹤 |  | 刪：改成草稿也能停止，Example 失敗 |
| test_visit_lifecycle.py | test_stop_ends_a_running_visit_with_no_send_in_flight | backend：看診號碼 85 還沒發過任何 LINE 通知 | 沒有 Example：資料庫記下的結束時間。只驗證內部做法：沒有任何畫面或規則讀它，使用者看得到的刪除時間已由 Example 證明 | 刪：改成停止後不結束、寫錯結束原因、刪除時間少一小時，Example 都失敗 |
| test_visit_lifecycle.py | test_stop_with_a_send_in_flight_waits_in_stopping | backend：小美停止時，LINE 還沒回覆一則進度通知 | 沒有 Example：`VisitLifecycle.stop` 自己再檢查一次有沒有傳送。只驗證內部做法：發送閘門在它之前已經處理傳送中的停止 | 刪：改成傳送中停止就回已結束、傳送中停止不改狀態，Example 都失敗 |
| test_visit_lifecycle.py | test_stop_again_on_a_stopping_visit_ends_it_once_the_send_settled | backend：小美又停止一次 | 沒有 Example：資料庫記下的結束時間。只驗證內部做法：沒有任何畫面或規則讀它，使用者看得到的刪除時間已由 Example 證明 | 刪：改成停止中的再停止被拒絕，Example 失敗 |
| test_visit_lifecycle.py | test_stop_again_with_the_send_still_in_flight_writes_nothing | backend：小美已經停止過看診號碼 85，LINE 還沒回覆 | 沒有 Example：`VisitLifecycle.stop` 自己再檢查一次有沒有傳送。只驗證內部做法：發送閘門在它之前已經處理傳送中的停止 | 刪：改成傳送中的停止只接受追蹤中，Example 失敗 |
| test_visit_lifecycle.py | test_a_repeated_stop_answers_ended_and_writes_nothing | backend：看診號碼 85 已因看診日期已過而結束 |  | 刪：改成停止會改寫已結束的追蹤、已結束的再停止被拒絕，Example 都失敗 |
| test_visit_lifecycle.py | test_stop_of_a_draft_is_refused_and_writes_nothing | backend：看診號碼 90 還沒開始追蹤 |  | 刪：改成草稿也能停止，Example 失敗 |
| test_visit_lifecycle.py | test_stop_of_a_day_over_visit_answers_ended_and_keeps_its_reason | backend：看診號碼 85 已因看診日期已過而結束 |  | 刪：改成停止會改寫已結束的追蹤，Example 失敗 |
| test_visit_lifecycle.py | test_stop_of_an_unknown_visit_answers_nothing | backend：看診號碼 85 結束滿 48 小時，已經刪除 |  | 刪：改成找不到的追蹤回已結束，Example 失敗 |
| test_visit_lifecycle.py | test_stop_rejects_a_naive_time_and_writes_nothing | 不寫 | 沒有 Example：沒有時區的時間會出錯，也不改資料。只驗證內部做法：時間由服務自己產生，使用者送不出來 | 刪：只驗證內部做法，時間由服務自己產生 |
| test_visit_lifecycle.py | test_stop_during_a_send_closes_the_visit_to_new_sends | backend：小美停止時，LINE 還沒回覆一則進度通知、backend：小美已經停止過看診號碼 85，LINE 還沒回覆 |  | 刪：改成傳送中停止不改狀態、傳送中的停止只接受追蹤中，Example 都失敗 |
| test_visit_lifecycle.py | test_stop_during_a_send_is_refused_without_one_and_writes_nothing | 不寫 | 沒有 Example：沒有傳送時，`request_stop_during_send` 不改資料。只驗證內部做法：發送閘門先確認有這筆追蹤的傳送才呼叫它，拿掉這個檢查後每個 Example 的結果都相同 | 刪：只驗證內部做法，發送閘門先確認過有傳送 |
| test_visit_lifecycle.py | test_stop_during_a_send_is_refused_once_a_stopping_visits_send_settled | 不寫 | 沒有 Example：沒有傳送時，`request_stop_during_send` 不改資料。只驗證內部做法：發送閘門先確認有這筆追蹤的傳送才呼叫它，拿掉這個檢查後每個 Example 的結果都相同 | 刪：只驗證內部做法，發送閘門先確認過有傳送 |
| test_visit_lifecycle.py | test_finalizing_a_stop_ends_the_visit_once_its_send_settles | backend：小美停止後，LINE 才收下那則進度通知、backend：小美停止後，系統才處理完傳送到一半中斷的進度通知 | 沒有 Example：資料庫記下的結束時間。只驗證內部做法：沒有任何畫面或規則讀它，使用者看得到的刪除時間已由 Example 證明 | 刪：改成傳送完不結束停止、寫錯結束原因、刪除時間少一小時，Example 都失敗 |
| test_visit_lifecycle.py | test_finalizing_a_stop_waits_for_the_send_and_writes_nothing | backend：小美停止時，LINE 還沒回覆一則進度通知 | 沒有 Example：還在傳送時，結束停止的步驟不改資料。只驗證內部做法：發送閘門一次只做一件事，走到這一步時傳送已經有結果 | 刪：只驗證內部做法，檢查先處理完傳送才結束停止 |
| test_visit_lifecycle.py | test_finalizing_leaves_a_visit_that_is_not_stopping | backend：看診號碼 90 還是草稿，小美停止看診號碼 85 後，系統又檢查一次、backend：看診號碼 85 已因看診日期已過而結束 |  | 刪：改成檢查時把草稿結束、把沒停止的也結束、改寫已結束的原因，Example 都失敗 |
| test_visit_lifecycle.py | test_a_stop_rule_without_active_leaves_a_running_visit | 不寫 | 沒有 Example：把 `STOP_ACCEPTS` 改掉後停止跟著改變。只驗證內部做法：檢查的是規則只寫在一處，使用者看得到的規則由其他 Example 證明 | 刪：只驗證內部做法，測試改寫了程式的常數 |
| test_visit_lifecycle.py | test_ending_a_visit_cancels_its_pending_and_unknown_reminders | backend：上一則進度通知沒有得到 LINE 的確認，原本會重送、backend：小美停止時，兩位通知對象中還有一位的進度通知沒送出 | 沒有 Example：取消時記下原因 (屬於「傳送與重試 LINE 通知」)；看診日期已過時的取消 (屬於「自動結束追蹤」) | 留：等「傳送與重試 LINE 通知」，取消的進度通知記下原因 |
| test_visit_lifecycle.py | test_ending_a_visit_records_when_each_reminder_was_cancelled | 不寫 | 沒有 Example：取消時記下時間 (屬於「傳送與重試 LINE 通知」)；看診日期已過時的取消 (屬於「自動結束追蹤」) | 留：等「傳送與重試 LINE 通知」，取消的進度通知記下時間 |
| test_visit_lifecycle.py | test_a_stop_waiting_for_a_send_cancels_nothing_until_the_visit_ends | backend：小美停止時，兩位通知對象中還有一位的進度通知沒送出 | 沒有 Example：停止中先不取消，結束時才記下取消與原因。屬於「傳送與重試 LINE 通知」 | 留：等「傳送與重試 LINE 通知」，停止中不取消進度通知，結束時才取消並記下原因 |
| test_visit_lifecycle.py | test_another_visits_reminders_are_not_cancelled | 不寫 | 沒有 Example：其他追蹤的進度通知不被取消。屬於「傳送與重試 LINE 通知」 | 留：等「傳送與重試 LINE 通知」，其他追蹤的進度通知不被取消 |
| test_visit_lifecycle.py | test_an_ended_visit_is_deleted_once_its_48_hours_run_out | 不寫 | 沒有 Example：斷言是已結束的追蹤什麼時候刪除。屬於「刪除過期資料」 | 留：等「刪除過期資料」，整個測試 |
| test_visit_lifecycle.py | test_an_ended_visit_with_a_send_in_flight_is_kept | 不寫 | 沒有 Example：斷言是已結束的追蹤什麼時候刪除。屬於「刪除過期資料」 | 留：等「刪除過期資料」，整個測試 |
| test_visit_lifecycle.py | test_the_ended_deletion_never_takes_a_visit_that_has_not_ended | 不寫 | 沒有 Example：斷言是已結束的追蹤什麼時候刪除。屬於「刪除過期資料」 | 留：等「刪除過期資料」，整個測試 |
| test_visit_lifecycle.py | test_a_visit_is_deleted_48_hours_after_it_ended_for_every_reason | 不寫 | 沒有 Example：斷言是已結束的追蹤什麼時候刪除。屬於「刪除過期資料」 | 留：等「刪除過期資料」，整個測試 |
| test_visit_lifecycle_callers.py | test_the_gate_and_the_stop_route_follow_the_stop_rule | backend：看診號碼 85 已因看診日期已過而結束 | 沒有 Example：把 `STOP_ACCEPTS` 改掉後，發送閘門與路由都跟著改變。只驗證內部做法：檢查的是規則只寫在一處 | 刪：改成已結束的再停止被拒絕，Example 失敗 |
| test_visit_lifecycle_callers.py | test_a_stop_ends_through_the_end_step | backend：看診號碼 85 還沒發過任何 LINE 通知 | 沒有 Example：停止後發送紀錄對得上，下一次檢查沒有暫停發送。屬於「暫停與恢復發送」 | 留：等「暫停與恢復發送」，停止後發送紀錄已儲存，下一次檢查沒有暫停發送 |
| test_visit_lifecycle_callers.py | test_a_stop_during_a_send_ends_through_the_end_step_once_it_settles | backend：小美停止時，LINE 還沒回覆一則進度通知、backend：小美停止後，LINE 才收下那則進度通知 | 沒有 Example：停止後發送紀錄對得上，下一次檢查沒有暫停發送。屬於「暫停與恢復發送」 | 留：等「暫停與恢復發送」，傳送中停止後發送紀錄已儲存，下一次檢查沒有暫停發送 (改成不儲存後只有舊測試失敗) |
| test_visit_lifecycle_callers.py | test_the_legacy_visit_routes_are_gone | 不寫 | 沒有 Example：舊的停止與移除路由回 404。屬於「操作權限與被拒絕時的說明」 | 留：等「操作權限與被拒絕時的說明」，舊的停止與移除路由回 404 |
| test_visit_lifecycle_callers.py | test_an_ended_visit_is_never_reopened_for_correction | 不寫 | 沒有 Example：已結束的追蹤不能修正。屬於「修正草稿」 | 刪：改成已結束可以開啟或儲存修正後，兩個 Example 各自失敗；兩種結束原因走同一個檢查 |
| test_visit_lifecycle_callers.py | test_removing_a_recipient_from_an_ended_visit_is_refused_with_no_write | 不寫 | 沒有 Example：移除的是一筆追蹤的通知對象，走另一個操作。屬於「移除單筆追蹤的通知對象」 | 留：等「移除單筆追蹤的通知對象」，整個測試 |
| test_persistence.py | test_stop_waits_for_inflight_send_before_terminal_retention_clock | backend：小美停止時，LINE 還沒回覆一則進度通知、backend：小美停止後，LINE 才收下那則進度通知 | 沒有 Example：剛好滿 48 小時才刪除 (屬於「刪除過期資料」)；停止中的追蹤不能開始 (屬於「開始追蹤」) | 留：等「刪除過期資料」「開始追蹤」，剛好滿 48 小時才刪除，停止中的追蹤不能開始 |
| test_persistence.py | test_stop_rejects_naive_timestamp_without_changing_visit_state | 不寫 | 沒有 Example：沒有時區的時間會出錯，也不改資料。只驗證內部做法：時間由服務自己產生，使用者送不出來 | 刪：只驗證內部做法，時間由服務自己產生 |
| test_scheduler_outbox.py | test_stop_transitions_to_stopping_during_active_request_and_blocks_later_sends | backend：小美停止時，LINE 還沒回覆一則進度通知、backend：小美已經停止過看診號碼 85，LINE 還沒回覆、backend：小美停止後，LINE 才收下那則進度通知、backend：小美停止時，兩位通知對象中還有一位的進度通知沒送出 |  | 刪：改成傳送中停止就回已結束、傳送中的停止只接受追蹤中、傳送完不結束停止、停止中仍送出等待中的進度通知，Example 都失敗 |
| test_scheduler_outbox.py | test_close_wins_ordering_and_no_request_begins_after_close | backend：小美停止後，追蹤到了該發進度通知的時候 |  | 刪：改成停止後不結束、結束後仍發新的進度通知，Example 都失敗 |
| test_scheduler_outbox.py | test_alarm_with_a_stopping_visit_keeps_the_one_minute_cadence | 不寫 | 沒有 Example：有停止中的追蹤時每分鐘檢查一次。屬於「每分鐘的檢查」 | 留：等「每分鐘的檢查」，有停止中的追蹤時每分鐘檢查一次 |
| test_scheduler_outbox.py | test_start_gate_requires_fresh_exact_trusted_observation_and_freezes_roster | 不寫 | 沒有 Example：停止只是這個測試的前置步驟。屬於「開始追蹤」 | 留：等「開始追蹤」，整個測試 |
| test_scheduler_outbox.py | test_a_change_to_a_finished_visits_history_still_holds_sending | 不寫 | 沒有 Example：停止只是這個測試的前置步驟。屬於「暫停與恢復發送」 | 留：等「暫停與恢復發送」，整個測試 |
| test_scheduler_outbox.py | test_a_finished_visit_restored_to_active_still_holds_sending | 不寫 | 沒有 Example：停止只是這個測試的前置步驟。屬於「暫停與恢復發送」 | 留：等「暫停與恢復發送」，整個測試 |
| test_start_stop_during_interruption.py | test_stop_under_an_interruption_ends_the_visit_for_good | backend：LINE 通知被手動暫停發送、backend：資料在系統外被改過，系統還沒發現、backend：小美在 LINE 通知暫停發送時停止，之後恢復發送 |  | 刪：改成暫停發送時不能停止、資料對不上時不能停止、結束後仍發新的進度通知，Example 都失敗 |
| test_start_stop_during_interruption.py | test_stop_with_a_message_left_in_flight_ends_the_visit_after_resume | backend：一則進度通知傳送到一半中斷，還不知道 LINE 有沒有收到、backend：小美停止後，系統才處理完傳送到一半中斷的進度通知、backend：一則進度通知傳送到一半中斷，原本會重送、backend：小美停止後，LINE 收下進度通知時已經暫停發送 | 沒有 Example：傳送結果沒有存下來時暫停發送。屬於「暫停與恢復發送」 | 留：等「暫停與恢復發送」，傳送結果沒存下來時暫停發送 |
| test_start_stop_during_interruption.py | test_start_under_an_interruption_runs_the_visit_and_sends_nothing | 不寫 | 沒有 Example：斷言是暫停發送中開始追蹤。屬於「開始追蹤」「暫停與恢復發送」 | 留：等「開始追蹤」「暫停與恢復發送」，整個測試 |
| test_start_stop_during_interruption.py | test_after_resume_a_visit_started_while_interrupted_sends_from_a_fresh_read | 不寫 | 沒有 Example：斷言是暫停發送中開始追蹤。屬於「開始追蹤」「暫停與恢復發送」 | 留：等「開始追蹤」「暫停與恢復發送」，整個測試 |
| test_send_record_failed_step.py | test_stop_fails_after_closing_the_visit | backend：小美停止後沒有再做任何事、backend：小美又停止一次 | 沒有 Example：下一次檢查沒有因此暫停發送。屬於「暫停與恢復發送」 | 留：等「暫停與恢復發送」，停止只儲存到一半後，下一次檢查沒有暫停發送 |
| test_send_record_failed_step.py | test_tick_fails_after_finishing_a_stop | backend：小美停止後，系統才處理完傳送到一半中斷的進度通知 | 沒有 Example：檢查中途失敗後，發送沒有暫停。屬於「暫停與恢復發送」 | 留：等「暫停與恢復發送」，結束停止後檢查中途失敗，發送沒有暫停 |
| test_send_record_failed_step.py | test_stop_fails_after_recovering_an_interrupted_send | 不寫 | 沒有 Example：沒有停止成功時，中斷的進度通知照常重送 (屬於「傳送與重試 LINE 通知」)，發送沒有暫停 (屬於「暫停與恢復發送」) | 留：等「傳送與重試 LINE 通知」「暫停與恢復發送」，中斷的進度通知照常重送，發送沒有暫停 |
| test_send_record_failed_step.py | test_a_refused_stop_that_recovered_an_interrupted_send | 不寫 | 沒有 Example：沒有停止成功時，中斷的進度通知照常重送 (屬於「傳送與重試 LINE 通知」)，發送沒有暫停 (屬於「暫停與恢復發送」) | 留：等「傳送與重試 LINE 通知」「暫停與恢復發送」，中斷的進度通知照常重送，發送沒有暫停 |
| test_send_record_failed_step.py | test_outside_change_before_an_organizer_action_interrupts | 不寫 | 沒有 Example：停止當下就發現資料對不上而暫停發送。屬於「暫停與恢復發送」 | 留：等「暫停與恢復發送」，整個測試 |
| test_send_record_failed_step.py | test_start_fails_after_starting_the_visit | 不寫 | 沒有 Example：停止只是這個測試的前置步驟。屬於「開始追蹤」 | 留：等「開始追蹤」，整個測試 |
| test_send_record_failed_step.py | test_outside_change_before_a_start_lets_it_run_and_interrupts | 不寫 | 沒有 Example：停止只是這個測試的前置步驟。屬於「開始追蹤」「暫停與恢復發送」 | 留：等「開始追蹤」「暫停與恢復發送」，整個測試 |
| test_send_record_guard.py | test_a_stop_during_a_send_checks_and_saves_around_its_write | 不寫 | 沒有 Example：寫入前後各檢查一次發送紀錄。使用者看得到的暫停屬於「暫停與恢復發送」 | 留：等「暫停與恢復發送」，傳送中停止時，寫入前後各檢查一次發送紀錄 |
| test_send_record_guard.py | test_a_refused_stop_still_interrupts_on_a_send_record_changed_outside | backend：看診號碼 90 還沒開始追蹤、backend：看診號碼 85 結束滿 48 小時，已經刪除 | 沒有 Example：停止被拒絕時，仍發現資料對不上而暫停發送。屬於「暫停與恢復發送」 | 留：等「暫停與恢復發送」，停止被拒絕時仍發現資料對不上而暫停發送 |
| test_send_record_guard.py | test_an_action_goes_ahead_on_a_send_record_that_no_longer_matches | backend：資料在系統外被改過，系統還沒發現 | 沒有 Example：紀錄對不上時，這次操作之後發送被中斷 (屬於「暫停與恢復發送」)。參數裡的單筆移除、設定者登入屬於各自的功能 | 留：等「暫停與恢復發送」「移除單筆追蹤的通知對象」「設定者登入與登出」，紀錄對不上時發送被中斷，以及單筆移除、設定者登入兩個參數 |
| test_send_record_guard.py | test_an_action_writes_the_send_record_inside_the_guard | 不寫 | 沒有 Example：寫入前後各檢查一次發送紀錄。使用者看得到的中斷屬於「暫停與恢復發送」，單筆移除、設定者登入屬於各自的功能 | 留：等「暫停與恢復發送」「移除單筆追蹤的通知對象」「設定者登入與登出」，每個操作寫入前後各檢查一次發送紀錄 |
| test_captain_alert.py | test_a_stop_during_a_send_and_the_tick_interrupt_together_and_alert_once | 不寫 | 沒有 Example：停止和檢查同時發現異常時只警示一次。屬於「給服務負責人的 LINE 警示」 | 留：等「給服務負責人的 LINE 警示」，停止和檢查同時發現異常時只警示一次 |
| test_d1_query_budget.py | test_a_tick_with_a_stop_pressed_during_a_send_stays_within_the_limit | backend：小美停止時，LINE 還沒回覆一則進度通知、backend：小美停止後，LINE 才收下那則進度通知 | 沒有 Example：一次檢查的查詢次數不超過平台限制。屬於「每分鐘的檢查」 | 留：等「每分鐘的檢查」，傳送中停止時，一次檢查的查詢次數不超過平台限制 |
| test_current_number_only.py | test_stop_after_start_behaves_as_it_does_for_any_hospital | backend：看診號碼 85 還沒發過任何 LINE 通知 | 沒有 Example：醫院只公布目前號碼時照常停止，而且不讀取醫院。屬於「追蹤只公布目前號碼的醫院」 | 留：等「追蹤只公布目前號碼的醫院」，只公布目前號碼的醫院也照常停止，而且不讀取醫院 |
| test_send_gate_refusals.py | test_a_refused_stop_answers_a_plain_string_code | backend：看診號碼 90 還沒開始追蹤 | 沒有 Example：拒絕的代碼是一般字串。只有正式執行環境才會出問題，屬於「操作權限與被拒絕時的說明」 | 留：等「操作權限與被拒絕時的說明」，拒絕的代碼是一般字串，在正式執行環境才傳得回來 |
| test_send_gate_refusals.py | test_a_code_outside_the_catalog_raises_instead_of_leaving_the_gate | 不寫 | 沒有 Example：不在清單上的代碼不會傳到畫面。屬於「操作權限與被拒絕時的說明」 | 留：等「操作權限與被拒絕時的說明」，不在清單上的代碼不會傳到畫面 |
| test_one_running_visit.py | test_start_succeeds_after_the_running_visit_is_stopped | 不寫 | 沒有 Example：停止後才能開始另一筆。屬於「開始追蹤」 | 留：等「開始追蹤」，停止後才能開始另一筆 |
| test_one_running_visit.py | test_start_is_refused_while_another_visit_is_running | 不寫 | 沒有 Example：停止中的追蹤還佔住執行名額。屬於「開始追蹤」 | 留：等「開始追蹤」，停止中的追蹤還佔住執行名額 |
| test_line_delivery_problems.py | test_ending_the_visit_clears_the_delivery_reason_but_not_the_limit | 不寫 | 沒有 Example：結束時清掉哪些需要處理的事項。屬於「處理需要處理的事項」 | 留：等「處理需要處理的事項」，結束時清掉哪些需要處理的事項 |
| test_line_delivery_problems.py | test_the_status_keeps_the_limit_after_its_visit_is_deleted | 不寫 | 沒有 Example：追蹤刪除後仍記得 LINE 本月額度用完。屬於「處理需要處理的事項」 | 留：等「處理需要處理的事項」，追蹤刪除後仍記得 LINE 本月額度用完 |
| test_held_cleanup.py | test_send_hold_tick_deletes_expired_draft_and_stopped_visit | 不寫 | 沒有 Example：停止只是準備資料，斷言是刪除。屬於「刪除過期資料」 | 留：等「刪除過期資料」，整個測試 |
| test_held_cleanup.py | test_second_send_hold_tick_after_a_deletion_is_not_a_ledger_mismatch | 不寫 | 沒有 Example：停止只是準備資料，斷言是刪除。屬於「刪除過期資料」 | 留：等「刪除過期資料」，整個測試 |
| test_held_cleanup.py | test_recovery_hold_tick_deletes_only_expired_drafts | 不寫 | 沒有 Example：停止只是準備資料，斷言是刪除。屬於「刪除過期資料」 | 留：等「刪除過期資料」，整個測試 |
| test_held_cleanup.py | test_send_hold_tick_reports_and_logs_what_it_cleaned_up | 不寫 | 沒有 Example：停止只是準備資料，斷言是刪除。屬於「刪除過期資料」 | 留：等「刪除過期資料」，整個測試 |
| test_clinic_quiet.py | test_start_whose_own_read_finds_the_clinic_quiet_is_refused_the_same | 不寫 | 沒有 Example：停止只是這個測試的前置步驟。屬於「開始追蹤」 | 留：等「開始追蹤」，整個測試 |
| test_clinic_quiet.py | test_start_on_a_blank_clinic_not_yet_decided_as_ended_is_accepted | 不寫 | 沒有 Example：停止只是這個測試的前置步驟。屬於「開始追蹤」 | 留：等「開始追蹤」，整個測試 |
| test_clinic_quiet.py | test_a_visit_records_only_what_happened_during_it | 不寫 | 沒有 Example：結束時記下門診多久沒有變化。屬於「自動結束追蹤」 | 留：等「門診最長沒有變化的紀錄」，只記追蹤期間的時間 |
| test_clinic_quiet.py | test_time_the_page_could_not_be_read_is_not_counted_as_standing_still | 不寫 | 沒有 Example：結束時記下門診多久沒有變化。屬於「自動結束追蹤」 | 留：等「門診最長沒有變化的紀錄」，讀不到的時間不算 |
| test_clinic_quiet.py | test_the_record_outlives_the_visit_and_names_no_one | 不寫 | 沒有 Example：結束時記下門診多久沒有變化。屬於「自動結束追蹤」 | 留：等「門診最長沒有變化的紀錄」，追蹤刪除後紀錄仍在，而且認不出是誰 |
| test_clinic_quiet.py | test_a_visit_whose_clinic_never_called_records_nothing | 不寫 | 沒有 Example：結束時記下門診多久沒有變化。屬於「自動結束追蹤」 | 留：等「門診最長沒有變化的紀錄」，沒有開始叫號就不留紀錄 |
| test_duplicate_and_stale_visits.py | test_a_second_visit_of_an_open_one_is_refused_with_its_identity | 不寫 | 沒有 Example：停止中的追蹤仍擋住相同的草稿。屬於「拒絕重複與過期的草稿」 | 留：等「拒絕重複與過期的草稿」，停止中的追蹤仍擋住相同的草稿 |
| test_duplicate_and_stale_visits.py | test_an_ended_visit_never_blocks | 不寫 | 沒有 Example：已結束的追蹤不擋住相同的草稿。屬於「拒絕重複與過期的草稿」 | 留：等「拒絕重複與過期的草稿」，已結束的追蹤不擋住相同的草稿 |
| test_live_switch.py | test_resume_on_a_live_environment_carries_on_only_running_visits | backend：小美在 LINE 通知暫停發送時停止，之後恢復發送 | 沒有 Example：開通的環境恢復後，只有追蹤中的追蹤繼續讀取與發送。屬於「開通前不讀取也不發送」 | 留：等「開通前不讀取也不發送」，恢復後只繼續追蹤中的追蹤 |
| test_reading_stop.py | test_after_a_refused_read_no_read_requests_the_hospital_until_cleared | 不寫 | 沒有 Example：停止只是這個測試的前置步驟。屬於「暫停讀取醫院」 | 留：等「暫停讀取醫院」，整個測試 |
| test_attention_reason_journeys.py | test_a_running_visit_returned_to_draft_is_corrected_and_started_again | 不寫 | 沒有 Example：「停止追蹤」按鈕只用來確認追蹤中。屬於「門診確認看不成時退回草稿」 | 留：等「門診確認看不成時退回草稿」，整個測試 |
| test_attention_reason_journeys.py | test_a_visit_returned_for_a_moved_doctor_names_the_room_until_restarted | 不寫 | 沒有 Example：「停止追蹤」按鈕只用來確認追蹤中。屬於「看診當天核對門診與改診間通知」 | 留：等「看診當天核對門診與改診間通知」，整個測試 |
| test_visit_view.py | test_a_row_becomes_the_item_the_organizer_page_reads | 不寫 | 沒有 Example：斷言是清單的資料格式。屬於「查看追蹤清單」 | 刪：拿掉網址、號碼、時間、門診的稱呼或傳送結果後，對應的 Example 各自失敗；其餘是資料格式，只驗證內部做法 |
| test_organizer_error_codes.py | test_the_wrong_method_on_a_live_api_route_answers_405_not_404 | 不寫 | 沒有 Example：用錯方法回 405。屬於「操作權限與被拒絕時的說明」 | 留：等「操作權限與被拒絕時的說明」，用錯方法回 405 |
| test_organizer_error_codes.py | test_a_domain_refusal_answers_its_catalog_code | backend：看診號碼 85 結束滿 48 小時，已經刪除 | 沒有 Example：其他操作的參數屬於「修正草稿」「移除單筆追蹤的通知對象」「開始追蹤」 | 留：等「開始追蹤」「移除單筆追蹤的通知對象」，開始已經不存在的追蹤、移除它的通知對象時的說明代碼 |
| test_organizer_page.py | test_one_press_on_stop_sends_nothing_and_cancel_goes_back | frontend：小美按一次停止追蹤、frontend：小美沒有選擇，直接按 Enter、frontend：小美還沒選擇，先更新了叫號追蹤的資料、frontend：小美在詢問時選擇取消 |  | 刪：改成沒有確認的說明、按 Enter 會停止、更新資料後不再詢問、取消後仍在詢問，Example 都失敗 |
| test_organizer_page.py | test_a_quick_double_press_on_stop_sends_nothing | frontend：小美按得太快，連按了兩下 |  | 刪：改成不用等就算第二次按，Example 失敗 |
| test_organizer_page.py | test_a_confirmed_stop_sends_once_and_shows_that_it_is_pending | frontend：小美確定停止後，服務還沒回覆、frontend：服務還沒回覆，小美先更新了叫號追蹤的資料、frontend：小美在詢問時選擇確定停止 |  | 刪：改成沒有顯示正在處理、處理中還能再送、停止送出兩次、停止後不讀清單，Example 都失敗 |
| test_organizer_page.py | test_a_stop_that_fails_says_so_on_its_card_and_can_be_pressed_again | frontend：服務暫時無法處理停止、frontend：停止失敗過一次，服務已恢復 | 沒有 Example：失敗時的文字。使用者 2026-12-29 決定文字之後再改 | 刪：改成失敗不提示、失敗後不能再按，Example 都失敗 |
| test_organizer_page.py | test_the_confirm_step_goes_when_the_visit_stops_running_meanwhile | frontend：小美還沒選擇，看診日期已過 |  | 刪：改成詢問時結束了還能確定、卡片的原因寫錯，Example 都失敗 |
| test_organizer_page.py | test_stop_on_a_visit_the_day_already_ended_names_the_day_over | frontend：小美確定停止前，看診日期已過 |  | 刪：改成上方訊息不看真正原因、卡片的原因寫錯，Example 都失敗 |
| test_organizer_page.py | test_a_pending_stop_request_says_so_and_ignores_repeat_presses | frontend：小美確定停止後，服務還沒回覆、frontend：服務還沒回覆，小美先更新了叫號追蹤的資料 |  | 刪：改成處理中不標停止中、更新資料後忘記正在處理、處理中還能再送，Example 都失敗 |
| test_organizer_page.py | test_a_running_visit_is_named_with_the_agreed_words_through_its_stop | frontend：小美打開叫號追蹤頁面、frontend：小美在詢問時選擇確定停止 | 沒有 Example：「叫號追蹤」「進行中」「通知名單」標題，以及按鈕與說明的版面。屬於「查看追蹤清單」 | 刪：改成標題或按鈕換行後，第一個 Example 失敗；用詞與停止的結果由其他 Example 證明 |
| test_organizer_page.py | test_the_confirm_step_keeps_its_focus_through_a_background_repaint | 不寫 | 沒有 Example：背景更新畫面時保留焦點。屬於「自動更新追蹤清單」 | 刪：改成更新後詢問消失，或失去焦點後，Example 失敗 |
| test_organizer_page.py | test_stopping_a_running_visit_follows_it_until_it_has_stopped | frontend：小美確定停止時，一則進度通知正在送出、frontend：看診號碼 85 停止中，LINE 收下進度通知 | 沒有 Example：更新失敗時的說明、保留表單內容、停止的結果留在上方。屬於「自動更新追蹤清單」 | 刪：改成不說明更新失敗、更新時清掉表單後，對應的 Example 各自失敗；停止的結果由最後一個證明 |
| test_organizer_page.py | test_a_stop_that_finishes_leaves_the_outcome_of_a_later_action | 不寫 | 沒有 Example：背景更新時保留後來操作的結果。屬於「自動更新追蹤清單」 | 刪：改成更新時清掉結果後，Example 失敗 |
| test_organizer_page.py | test_ended_visits_sit_in_their_own_section_and_collapse_to_a_count | 不寫 | 沒有 Example：已結束區塊的收合與刪除時間。屬於「查看追蹤清單」 | 刪：改成一開始收合、按了沒有反應、更新後又展開後，對應的 Example 各自失敗 |
| test_organizer_page.py | test_every_card_offers_only_its_own_actions | 不寫 | 沒有 Example：每種卡片有哪些按鈕。屬於「查看追蹤清單」 | 留：等「處理需要處理的事項」，已結束的卡片仍可以按知道了，不再列出額度的問題 |
| test_organizer_page.py | test_an_ended_visit_offers_no_correction | 不寫 | 沒有 Example：已結束的追蹤不能修正。屬於「修正草稿」 | 刪：在已結束的卡片加上修正的按鈕後，Example 失敗 |
| test_organizer_page.py | test_choices_survive_repaints | 不寫 | 沒有 Example：停止中只用來讓畫面持續更新。屬於「自動更新追蹤清單」 | 刪：改成更新時不記住表單後，Example 失敗 |
| test_organizer_page.py | test_a_pending_start_check_says_so_and_ignores_repeat_presses | 不寫 | 沒有 Example：停止中只用來讓畫面持續更新。屬於「開始追蹤」 | 留：等「開始追蹤」，整個測試 |
| test_organizer_page.py | test_a_pending_invitation_says_so_and_ignores_repeat_presses | 不寫 | 沒有 Example：停止中只用來讓畫面持續更新。屬於「邀請家人」 | 留：等「邀請家人」，整個測試 |
| test_organizer_page.py | test_an_unreachable_service_is_said_in_the_picker_and_what_was_typed_stays | 不寫 | 沒有 Example：停止中只用來讓畫面持續更新。屬於「選擇門診」 | 留：等「選擇門診」，整個測試 |
| test_organizer_page.py | test_the_dashboard_fits_the_screen_width_with_no_clipped_control | 不寫 | 沒有 Example：停止只用來收尾，斷言是畫面寬度。屬於「查看追蹤清單」 | 刪：把卡片改寬後，Example 失敗；電腦與手機的畫面都會執行 |
| test_background_repaint.py | test_visit_that_finishes_stopping_is_shown_without_a_reload | frontend：看診號碼 85 停止中，LINE 收下進度通知 |  | 刪：改成停止中不自動更新，Example 失敗 |
| test_background_repaint.py | test_calendar_stays_open_when_the_visit_finishes_stopping | 不寫 | 沒有 Example：背景更新時不關掉打開的選單。屬於「自動更新追蹤清單」 | 刪：改成月曆打開時照樣更新，或關上後不更新後，對應的 Example 各自失敗 |
| test_background_repaint.py | test_calendar_stays_open_while_a_visit_is_stopping | 不寫 | 沒有 Example：背景更新時不關掉打開的選單。屬於「自動更新追蹤清單」 | 刪：改成月曆打開時照樣更新後，Example 失敗 |
| test_background_repaint.py | test_dropdown_stays_open_while_a_visit_is_stopping | 不寫 | 沒有 Example：背景更新時不關掉打開的選單。屬於「自動更新追蹤清單」 | 刪：改成選單打開時照樣更新後，Example 失敗 |
| test_visits_polling.py | test_a_stuck_stopping_visit_is_polled_after_2_4_8_16_32_60_60_seconds_with_one_request_each | 不寫 | 沒有 Example：停止中多久更新一次畫面。屬於「自動更新追蹤清單」 | 刪：改掉任何一段間隔，或多讀一份名單後，Example 失敗 |
| test_visits_polling.py | test_an_open_page_with_a_stuck_stopping_visit_makes_at_most_1500_requests_in_a_day | 不寫 | 沒有 Example：停止中一天最多讀取幾次。屬於「自動更新追蹤清單」 | 刪：間隔固定在 60 秒時，一天最多 1440 次加上開頭幾次；改短最長的間隔後，Example 失敗 |
| test_visits_polling.py | test_pressing_stop_starts_the_waits_again_at_2_seconds | 不寫 | 沒有 Example：再停止另一筆時重新從 2 秒開始更新。屬於「自動更新追蹤清單」 | 刪：改成不重新開始後，Example 失敗 |
| test_visits_polling.py | test_during_a_send_interruption_every_wait_is_60_seconds | 不寫 | 沒有 Example：暫停發送中每 60 秒更新一次。屬於「自動更新追蹤清單」 | 刪：改成照平常的間隔後，Example 失敗 |
| test_visits_polling.py | test_the_paused_state_arrives_with_the_visits_list_and_costs_no_request | 不寫 | 沒有 Example：暫停發送的狀態隨清單更新。屬於「自動更新追蹤清單」 | 留：等「暫停與恢復發送」，按下暫停的標示後打開說明，恢復發送後標示消失 |
| test_visits_polling.py | test_a_background_poll_answering_401_signs_the_page_out | 不寫 | 沒有 Example：背景更新時登入過期。屬於「自動更新追蹤清單」 | 刪：改成不回到登入畫面，或繼續更新後，Example 失敗 |
| test_send_interruption_page.py | test_during_an_interruption_each_card_keeps_exactly_one_sentence | 不寫 | 沒有 Example：暫停發送中每張卡片的說明。屬於「暫停與恢復發送」 | 留：等「暫停與恢復發送」，暫停發送中每張卡片的說明 |
| test_send_interruption_page.py | test_a_stop_during_an_interruption_says_it_has_stopped_not_that_it_waits | frontend：小美確定停止時，一則進度通知正在送出 | 沒有 Example：暫停發送中，停止中卡片與頁首的說明。屬於「暫停與恢復發送」 | 留：等「暫停與恢復發送」，暫停發送中，停止中卡片與頁首的說明 |
| test_send_interruption_page.py | test_the_open_panel_keeps_focus_and_scroll_through_refreshes_and_polls | 不寫 | 沒有 Example：停止中只用來讓畫面持續更新。屬於「暫停與恢復發送」 | 留：等「暫停與恢復發送」，整個測試 |
| test_organizer_action_error_journeys.py | test_a_stop_on_a_visit_whose_state_changed_reads_the_state_changed_text | 不寫 | 沒有 Example：狀態已經變了而被拒絕時的說明與樣式。屬於「操作權限與被拒絕時的說明」 | 留：等「操作權限與被拒絕時的說明」，狀態已經變了而被拒絕時的說明與樣式 |
| test_rehearsal.py | test_rehearsal_stop_shows_stopping_while_fake_line_request_is_in_flight | backend：小美停止時，LINE 還沒回覆一則進度通知、backend：小美停止後，LINE 才收下那則進度通知、frontend：小美確定停止時，一則進度通知正在送出 | 沒有 Example：更新失敗時說會自動重試。屬於「自動更新追蹤清單」 | 刪：改成按下更新失敗時不說會自動重試後，「自動更新追蹤清單」的 Example 失敗；停止中的其餘行為由「停止追蹤」的 Example 證明 |
| test_rehearsal.py | test_rehearsal_promotes_started_drafts_to_running_reminders_and_stops_them | frontend：小美在詢問時選擇確定停止 | 沒有 Example：建立草稿並開始追蹤。屬於「建立草稿」「開始追蹤」 | 留：等「開始追蹤」，開始追蹤後，草稿移到進行中 |
| test_rehearsal.py | test_rehearsal_ui_retains_drafts_and_deduplicates_after_process_restart | frontend：小美在詢問時選擇確定停止 | 沒有 Example：重新啟動後草稿還在、不重複發送。屬於「修正草稿」「開始追蹤」「傳送與重試 LINE 通知」 | 留：等「開始追蹤」「傳送與重試 LINE 通知」，服務重新啟動後草稿還在，開始後不重複發送 |
| test_rehearsal.py | test_rehearsal_failed_start_explains_reason_on_the_draft_card_and_aligns_fields | 不寫 | 沒有 Example：開始失敗時的說明與表單版面。屬於「修正草稿」「開始追蹤」 | 留：等「選擇門診」「開始追蹤」，開始失敗時的說明，以及科別與看診日期對齊 |
| test_local_acceptance.py | test_local_http_acceptance_journey | 不寫 | 沒有 Example：名單、建立草稿與開始追蹤。屬於「邀請家人」「建立草稿」「開始追蹤」 | 留：等「邀請家人」「設定者自己也收通知」「選擇門診」「開始追蹤」，名單、門診清單與開始追蹤，整條本機流程 |
| test_local_acceptance.py | test_local_browser_acceptance_journey | 不寫 | 沒有 Example：名單、建立草稿與開始追蹤。屬於「邀請家人」「建立草稿」「開始追蹤」 | 留：等「設定者登入與登出」「邀請家人」「選擇門診」「開始追蹤」，門診名單與開始追蹤，整條瀏覽器流程 |
| test_refusal_catalog.py | test_the_catalog_holds_the_end_reasons_that_have_a_sentence | 不寫 | 只檢查原始碼的寫法，不執行產品行為 | 留：不轉成 BDD |
| test_refusal_catalog.py | test_the_lifecycle_ends_visits_only_with_catalog_end_reasons | 不寫 | 只檢查原始碼的寫法，不執行產品行為 | 留：不轉成 BDD |
| test_visit_ended_migration.py | test_every_stopped_and_expired_row_becomes_ended_with_its_reason | 不寫 | 只檢查資料庫遷移 | 留：不轉成 BDD |
| organizer-api.test.js | draft create, edit, Start, and Stop use approved routes and CSRF | frontend：小美在詢問時選擇確定停止 | 沒有 Example：建立、修正草稿與開始追蹤。屬於「建立草稿」「開始追蹤」 | 留：等「開始追蹤」，開始追蹤送到正確的路由，並帶著畫面看到的版本 |
| visit-state.test.js | an ended visit says why it ended, in the organizer's words | frontend：小美在詢問時選擇確定停止、frontend：小美還沒選擇，看診日期已過 | 沒有 Example：還在追蹤中時沒有結束原因的文字。屬於「自動結束追蹤」 | 刪：改成每種原因說同一句後，第二個 Example 失敗；由設定者停止的文字由第一個證明 |
| visit-state.test.js | source availability and lifecycle state remain distinct in the UI | 不寫 | 沒有 Example：每種狀態的名稱。屬於「查看追蹤清單」 | 刪：把來源狀態的文字互換後，對應的 Example 失敗 |
| dashboard-projection.test.js | running and ended visits are listed apart, drafts in neither | 不寫 | 沒有 Example：停止中列在進行中。屬於「查看追蹤清單」 | 刪：改成停止中列在已結束，或已結束列在進行中後，Example 失敗 |
| visits-poller.test.js | while a visit stays stopping the waits are 2, 4, 8, 16, 32, then 60 seconds | 不寫 | 沒有 Example：停止中多久更新一次畫面。屬於「自動更新追蹤清單」 | 刪：改掉任何一段間隔後，Example 失敗 |
| visits-poller.test.js | no timer runs while no visit is stopping | 不寫 | 沒有 Example：停止中多久更新一次畫面。屬於「自動更新追蹤清單」 | 刪：改成一律自動更新後，Example 失敗 |
| visits-poller.test.js | a stopping visit that finished ends the polling and resets the waits | 不寫 | 沒有 Example：停止中多久更新一次畫面。屬於「自動更新追蹤清單」 | 刪：改成結束後繼續更新後，第一個 Example 失敗；改成結束後不重新計算間隔後，第二個失敗 |
| visits-poller.test.js | pressing Stop starts again at 2 seconds | 不寫 | 沒有 Example：停止中多久更新一次畫面。屬於「自動更新追蹤清單」 | 刪：改成不重新開始後，Example 失敗 |
| visits-poller.test.js | shown again without a stopping visit still polls once, and then stays quiet | 不寫 | 沒有 Example：停止中多久更新一次畫面。屬於「自動更新追蹤清單」 | 刪：改成只有停止中時才在回來時更新，或一律自動更新後，對應的 Example 各自失敗 |
| visits-poller.test.js | at most 1,500 polls in 24 hours while a visit stays stopping | 不寫 | 沒有 Example：停止中多久更新一次畫面。屬於「自動更新追蹤清單」 | 刪：間隔固定在 60 秒時，一天最多 1440 次加上開頭幾次；改短最長的間隔後，Example 失敗 |
| refusal-texts.test.js | a refused Start while another visit runs tells the organizer to stop it first | 不寫 | 沒有 Example：斷言是開始被拒絕時的文字。屬於「開始追蹤」 | 留：等「開始追蹤」，整個測試 |
| test_visit_lifecycle.py | test_start_is_refused_outside_draft_and_writes_nothing | 不寫 | 沒有 Example：停止中的追蹤不能開始。屬於「開始追蹤」 | 留：等「開始追蹤」，停止中的追蹤不能開始 |
| test_visit_lifecycle.py | test_the_day_over_end_leaves_a_visit_that_is_not_active | 不寫 | 沒有 Example：看診日期已過時不動停止中的追蹤。屬於「自動結束追蹤」 | 刪：草稿、停止中、已結束三種狀態各自改壞後，對應的 Example 都失敗 |
| test_send_record_failed_step.py | test_tick_fails_after_deleting_an_ended_visit | 不寫 | 沒有 Example：停止只是準備資料。刪除屬於「刪除過期資料」，發送沒有暫停屬於「暫停與恢復發送」 | 留：等「刪除過期資料」「暫停與恢復發送」，刪除後檢查中途失敗，發送沒有暫停 |
| test_visits_polling.py | test_a_hidden_page_sends_nothing_and_polls_at_once_when_shown_again | 不寫 | 沒有 Example：頁面隱藏時不更新，再打開時立刻更新。屬於「自動更新追蹤清單」 | 刪：改成看不到時也更新，或回來時再等一段時間後，對應的 Example 各自失敗 |
| test_visits_polling.py | test_a_failed_poll_shows_the_notice_the_waits_go_on_and_the_next_success_clears_it | 不寫 | 沒有 Example：更新失敗時的說明。屬於「自動更新追蹤清單」 | 刪：改成不說明、失敗後不再更新、清掉卡片、留著舊說明後，對應的 Example 各自失敗 |
| test_visits_polling.py | test_shown_again_while_typing_chinese_keeps_the_text_and_the_caret | 不寫 | 沒有 Example：背景更新時保留輸入中的文字。屬於「自動更新追蹤清單」 | 刪：改成選字時照樣更新、輸入位置跳到最後、選好後不更新後，對應的 Example 各自失敗 |
