# 舊測試對照：從通知名單移除

| 測試檔 | 測試名稱 | 去處 | 說明 | 接手結果 |
|---|---|---|---|---|
| test_recipient_removal_journeys.py | test_removing_a_recipient_from_a_visit_takes_the_name_off_the_card | 不寫 | 沒有 Example：移除的是一筆追蹤的通知對象，走另一個操作。屬於「移除單筆追蹤的通知對象」 | 留：等「移除單筆追蹤的通知對象」，整個測試 |
| test_recipient_removal_journeys.py | test_a_stopping_visit_offers_removal_for_every_recipient_but_the_last | 不寫 | 沒有 Example：移除的是一筆追蹤的通知對象，走另一個操作。屬於「移除單筆追蹤的通知對象」 | 留：等「移除單筆追蹤的通知對象」，整個測試 |
| test_recipient_removal_journeys.py | test_removing_a_recipient_who_is_already_gone_from_a_visit_is_done | 不寫 | 沒有 Example：移除的是一筆追蹤的通知對象，走另一個操作。屬於「移除單筆追蹤的通知對象」 | 留：等「移除單筆追蹤的通知對象」，整個測試 |
| test_recipient_removal_journeys.py | test_removing_what_became_the_last_recipient_reads_the_state_changed_text | 不寫 | 沒有 Example：移除的是一筆追蹤的通知對象，走另一個操作。屬於「移除單筆追蹤的通知對象」 | 留：等「移除單筆追蹤的通知對象」，整個測試 |
| test_recipient_removal_journeys.py | test_a_removal_that_failed_shows_only_its_failure_where_it_can_be_read | 不寫 | 沒有 Example：移除的是一筆追蹤的通知對象，走另一個操作。屬於「移除單筆追蹤的通知對象」 | 留：等「移除單筆追蹤的通知對象」，整個測試 |
| test_recipient_removal_journeys.py | test_removing_someone_from_the_recipient_list_takes_them_off_the_list | frontend：名單上有媽媽和爸爸，小美移除媽媽、frontend：小美移除媽媽、backend：小美移除名單上的媽媽 | 沒有 Example：名單依名稱排序 (Second family 在前)。名單怎麼列出屬於「邀請家人」 | 留：等「邀請家人」，名單依名稱排序 (顛倒排序後只有舊測試失敗) |
| test_recipient_removal_journeys.py | test_removing_someone_already_off_the_recipient_list_is_done | frontend：媽媽已在另一個分頁被移除，這一頁還沒更新、backend：媽媽已經被移除過一次 |  | 刪：改成不在名單回 404、拿掉完成提示、移除後不重讀，Example 都失敗 |
| test_recipient_removal_journeys.py | test_the_organizers_own_entry_leaves_the_list_also_when_it_is_already_gone | frontend：名單上有兩位家人和小美自己、backend：小美自己也在通知名單上、backend：媽媽已經被移除過一次 | 名單依名稱排序的斷言屬於「邀請家人」 | 留：等「邀請家人」，名單依名稱排序，設定者排在前面 (顛倒排序後只有舊測試失敗) |
| test_organizer_recipient.py | test_an_organizer_removing_themselves_stays_off_after_signing_in_again | backend：小美自己也在通知名單上、backend：媽媽已經被移除過一次、backend：小美移除自己後重新登入、backend：小美自己和爸爸同在草稿、追蹤中各一筆追蹤、backend：小美自己有一則已送達的進度通知 |  | 刪：改成不能移除設定者、不記住移出的設定者、不刪設定者的紀錄、不在名單回 404，Example 都失敗 |
| test_organizer_recipient.py | test_the_roster_marks_the_organizer_by_role_and_a_namesake_is_a_family_member | 不寫 | 沒有 Example：斷言是名單資料用角色標出設定者，同名的家人不算。屬於「設定者自己也收通知」 | 留：等「設定者自己也收通知」，名單資料用角色標出設定者 |
| test_organizer_recipient.py | test_a_reminder_goes_only_to_the_recipients_added_to_the_visit | 不寫 | 沒有 Example：斷言是設定者有紀錄但沒被選進追蹤時收不到進度通知，沒有移除。屬於「設定者自己也收通知」 | 留：等「設定者自己也收通知」，沒被選進追蹤的設定者收不到進度通知 |
| test_organizer_roster_journey.py | test_the_roster_shows_the_organizer_by_role_and_a_namesake_as_family | frontend：名單上有兩位家人和小美自己、backend：小美移除自己後重新登入 | 沒有 Example：顯示名稱是「設定者」的家人仍照家人列出。屬於「設定者自己也收通知」 | 留：等「設定者自己也收通知」「邀請家人」，稱呼是 `設定者` 的家人照家人列出，以及名單順序 |
| test_line_identity_routes.py | test_organizer_can_withdraw_recipient_from_roster_and_block_future_sends | backend：小美移除名單上的媽媽、backend：媽媽已經被移除過一次、backend：媽媽已經收過一則進度通知、backend：媽媽有一則已送達的進度通知 | 沒有 Example：不在名單的帳號與缺 CSRF 得到 403 (屬於「操作權限與被拒絕時的說明」)；移除後的 ID 不能建立草稿 (屬於「建立草稿」) | 留：等「操作權限與被拒絕時的說明」，不在名單的帳號與缺 CSRF 得到 403 |
| test_line_identity_routes.py | test_withdrawal_revokes_recipient_session_authority | backend：小妹用邀請加入後被移除、backend：媽媽已經收過一則進度通知、backend：媽媽有一則已送達的進度通知 | 沒有 Example：家人用 /api/recipient/withdraw 退出得到 204。屬於「家人自行退出」(地圖決定刪除，不反推) | 留：等「家人自行退出」，`/api/recipient/withdraw` 回 204 (改壞這條路由後 Example 全部通過)；這列決定刪除，重構移除路由時一起刪 |
| test_line_identity_routes.py | test_server_side_roles_and_selection_require_active_enrollment_and_consent | 不寫 | 沒有 Example：斷言是誰能建立草稿、能選誰，沒有移除。屬於「建立草稿」 | 留：等「操作權限與被拒絕時的說明」，家人不能建立草稿 |
| test_recipient_withdrawal_race.py | test_opt_in_landing_right_after_the_withdraw_update_cannot_undo_it | backend：小美移除小妹時，小妹在原本登入的頁面又按了確認加入、backend：媽媽已經收過一則進度通知、backend：媽媽有一則已送達的進度通知、backend：媽媽被移除後，追蹤到了該發進度通知的時候 | 沒有 Example：停用和刪除是同一批寫入，確認加入插不進中間。只驗證內部做法，移除仍然生效由第一個 Example 證明；家人自行退出的路由屬於「家人自行退出」 | 留：等「家人自行退出」，`/api/recipient/withdraw` 回 204 (改壞這條路由後 Example 全部通過)；這列決定刪除，重構移除路由時一起刪 |
| test_recipient_withdrawal_race.py | test_opt_in_landing_between_statements_cannot_revive_a_withdrawn_recipient | 不寫 | 沒有 Example：停用但還沒刪除的紀錄收到兩個同時的確認加入，都得到 409。只驗證內部做法：現在的移除一批寫完停用與刪除，產品做不出這個狀態 | 刪：測試直接寫出「停用但還沒刪除」的狀態，現在的移除做不出來；開放這件事時要寫的規則已記進地圖 |
| test_recipient_lifecycle.py | test_withdrawing_erases_the_recipient_and_a_second_withdrawal_does_nothing | backend：媽媽已經收過一則進度通知、backend：媽媽有一則已送達的進度通知、backend：媽媽已經被移除過一次 |  | 刪：家人紀錄不刪時 Example 失敗；第二次回傳 False 是內部回傳值，HTTP 路由不讀它 |
| test_recipient_lifecycle.py | test_withdrawing_a_family_member_keeps_no_trace_of_their_line_id | backend：媽媽已經收過一則進度通知、backend：媽媽有一則已送達的進度通知 |  | 刪：改成把家人的 LINE ID 記進 `withdrawn_organizers`，Example 失敗 |
| test_recipient_lifecycle.py | test_an_organizer_who_withdrew_stays_withdrawn_after_later_sign_ins | backend：小美移除自己後重新登入、backend：小美自己有一則已送達的進度通知 |  | 刪：改成不記住移出的設定者、不刪設定者的紀錄，Example 失敗 |
| test_recipient_lifecycle.py | test_an_organizer_withdrawal_with_a_send_in_flight_is_not_undone_by_sign_in | backend：小美移除自己後重新登入、backend：給媽媽的進度通知正在送出 | 沒有 Example：送出中移除後紀錄先停用不刪。只驗證內部做法：經過服務的移除會等送出有結果，使用者看到的仍是移除完成、重新登入不回名單 | 刪：測試直接寫出「停用但還沒刪除」的狀態，現在的移除做不出來；開放這件事時要寫的規則已記進地圖 |
| test_recipient_lifecycle.py | test_an_organizer_put_back_while_a_send_is_in_flight_gets_a_new_record_later | 不寫 | 沒有 Example：屬於「放回被移除的設定者」 | 刪：接手「放回被移除的設定者」時已刪除 |
| test_recipient_lifecycle.py | test_a_pending_invitee_cannot_be_withdrawn_and_is_erased_after_the_limit | backend：小妹還在同意頁，小美對小妹送出移除 | 沒有 Example：超過時限的受邀者被清掉。屬於「同意接收通知」 | 留：等「同意接收通知」，超過時限的受邀者被清掉 |
| test_recipient_lifecycle.py | test_a_withdrawn_recipient_cannot_opt_back_in_and_is_erased_by_the_next_sweep | backend：小妹用邀請加入後被移除 | 沒有 Example：停用但還沒刪除的紀錄由下一次清理刪掉。只驗證內部做法：現在的移除當下就刪除，產品做不出這個狀態 | 刪：測試直接寫出「停用但還沒刪除」的狀態，現在的移除做不出來；開放這件事時要寫的規則已記進地圖 |
| test_recipient_lifecycle.py | test_erasing_settled_withdrawals_leaves_pending_invitees_and_recipients | 不寫 | 沒有 Example：清理只刪已移除的紀錄。只驗證內部做法 (清理的挑選條件)；受邀者仍能加入、其他人仍收進度通知是別的測試驗的結果 | 刪：改成清理連受邀者或已加入的人一起刪，Example 失敗 |
| test_recipient_lifecycle.py | test_a_recipient_is_never_erased_as_a_lapsed_pending_invitee | 不寫 | 沒有 Example：斷言是清理逾時受邀者時不動已加入的人。屬於「同意接收通知」 | 留：等「同意接收通知」，清理逾時受邀者不動已加入的人 |
| test_recipient_lifecycle.py | test_a_recipient_or_withdrawal_refuses_a_new_invitation_but_a_pending_invitee_takes_it | 不寫 | 沒有 Example：斷言是已加入的人不能再用新邀請，受邀中的人可以。屬於「同意接收通知」 | 留：等「同意接收通知」，誰能再用新邀請 |
| test_pending_invitee.py | test_withdrawing_someone_else_leaves_an_invitee_on_the_consent_page | backend：小妹還在同意頁，小美移除媽媽 |  | 刪：改成移除時清掉受邀者，Example 失敗 |
| test_persistence.py | test_withdrawal_disables_recipient_then_erases_after_inflight_send_settles | backend：媽媽已經收過一則進度通知、backend：媽媽有一則已送達的進度通知、backend：給媽媽的進度通知正在送出 | 沒有 Example：送出中的紀錄先停用、有結果後才由清理刪除。只驗證內部做法：經過服務的移除會先等送出有結果 | 刪：測試直接寫出「停用但還沒刪除」的狀態，現在的移除做不出來；開放這件事時要寫的規則已記進地圖 |
| test_persistence.py | test_start_requires_an_active_selected_recipient | 不寫 | 沒有 Example：斷言是沒有可收 LINE 通知的通知對象時不能開始。屬於「開始追蹤」 | 留：等「開始追蹤」，沒有通知對象不能開始 |
| test_persistence.py | test_removal_stops_future_membership_but_keeps_recent_event_audit | 不寫 | 沒有 Example：移除的是一筆追蹤的通知對象，走另一個操作。屬於「移除單筆追蹤的通知對象」 | 留：等「移除單筆追蹤的通知對象」，整個測試 |
| test_scheduler_outbox.py | test_withdrawal_waits_for_active_request_then_erases_identity_and_events | backend：給媽媽的進度通知正在送出、backend：媽媽已經收過一則進度通知、backend：媽媽有一則已送達的進度通知、backend：媽媽被移除後，追蹤到了該發進度通知的時候 |  | 刪：改成不等送出中的請求、不刪紀錄，Example 失敗 |
| test_scheduler_outbox.py | test_withdrawal_wins_ordering_and_no_request_begins_after_close | backend：媽媽被移除後，追蹤到了該發進度通知的時候 |  | 刪：改成移除什麼都不做，Example 失敗 |
| test_scheduler_outbox.py | test_visit_recipient_removal_cannot_remove_the_last_recipient | 不寫 | 沒有 Example：移除的是一筆追蹤的通知對象，走另一個操作。屬於「移除單筆追蹤的通知對象」 | 留：等「移除單筆追蹤的通知對象」，整個測試 |
| test_scheduler_outbox.py | test_removing_a_recipient_keeps_another_selected_recipient | 不寫 | 沒有 Example：移除的是一筆追蹤的通知對象，走另一個操作。屬於「移除單筆追蹤的通知對象」 | 留：等「移除單筆追蹤的通知對象」，整個測試 |
| test_scheduler_outbox.py | test_visit_recipient_removal_cannot_block_the_only_recipient | 不寫 | 沒有 Example：移除的是一筆追蹤的通知對象，走另一個操作。屬於「移除單筆追蹤的通知對象」 | 留：等「移除單筆追蹤的通知對象」，整個測試 |
| test_scheduler_outbox.py | test_removal_waits_for_draft_update_and_wins_roster_ordering | 不寫 | 沒有 Example：移除的是一筆追蹤的通知對象，走另一個操作。屬於「移除單筆追蹤的通知對象」 | 留：等「移除單筆追蹤的通知對象」，整個測試 |
| test_send_record_failed_step.py | test_withdrawal_that_fails_at_the_erase_leaves_the_recipient_untouched | backend：寫入資料失敗，媽媽在通知名單上、backend：寫入資料失敗，媽媽是一筆草稿的通知對象 | 沒有 Example：失敗後發送沒有變成暫停。屬於「暫停與恢復發送」 | 留：等「暫停與恢復發送」，失敗後發送沒有變成暫停 |
| test_send_record_failed_step.py | test_withdrawal_fails_after_recovering_an_interrupted_send | backend：寫入資料失敗，媽媽在通知名單上、backend：寫入資料失敗，媽媽是一筆草稿的通知對象 | 沒有 Example：移除失敗後，先前中斷的進度通知仍用同一把重試鍵重送 (屬於「傳送與重試 LINE 通知」)，發送沒有變成暫停 (屬於「暫停與恢復發送」) | 留：等「傳送與重試 LINE 通知」「暫停與恢復發送」，中斷的進度通知用同一把重試鍵重送、發送沒有變成暫停 |
| test_send_record_failed_step.py | test_tick_fails_after_erasing_settled_withdrawals | backend：媽媽已經收過一則進度通知、backend：媽媽有一則已送達的進度通知 | 沒有 Example：下一次檢查在清理中途失敗後，發送沒有變成暫停。屬於「暫停與恢復發送」 | 留：等「暫停與恢復發送」，下一次檢查中途失敗後發送沒有暫停 |
| test_send_record_failed_step.py | test_tick_fails_after_ending_a_visit_whose_day_is_over | 不寫 | 沒有 Example：失敗點是清理已移除紀錄的寫入，斷言是追蹤照常結束、發送沒有暫停。屬於「暫停與恢復發送」 | 留：等「暫停與恢復發送」，清理寫入失敗時追蹤照常結束、發送不暫停 |
| test_send_record_failed_step.py | test_recipient_removal_fails_after_removing_the_recipient | 不寫 | 沒有 Example：移除的是一筆追蹤的通知對象，走另一個操作。屬於「移除單筆追蹤的通知對象」 | 留：等「移除單筆追蹤的通知對象」，整個測試 |
| test_send_record_failed_step.py | test_recipient_removal_fails_after_recovering_an_interrupted_send | 不寫 | 沒有 Example：移除的是一筆追蹤的通知對象，走另一個操作。屬於「移除單筆追蹤的通知對象」 | 留：等「移除單筆追蹤的通知對象」，整個測試 |
| test_send_record_guard.py | test_an_action_goes_ahead_on_a_send_record_that_no_longer_matches | backend：LINE 通知被手動暫停發送、backend：小美移除名單上的媽媽、backend：資料在系統外被改過，系統還沒發現 | 沒有 Example：發送紀錄和資料對不上時，這次操作之後發送被中斷 (屬於「暫停與恢復發送」)。參數裡的停止、單筆移除、設定者登入屬於各自的功能 | 留：等「暫停與恢復發送」「移除單筆追蹤的通知對象」「設定者登入與登出」，紀錄對不上時發送被中斷，以及單筆移除、設定者登入兩個參數 |
| test_send_record_guard.py | test_an_action_writes_the_send_record_inside_the_guard | 不寫 | 沒有 Example：寫入前後各檢查一次發送紀錄。只驗證內部做法，使用者看得到的中斷屬於「暫停與恢復發送」 | 留：等「暫停與恢復發送」「移除單筆追蹤的通知對象」「設定者登入與登出」，每個操作寫入前後各檢查一次發送紀錄 |
| test_organizer_error_codes.py | test_removing_someone_who_is_not_on_the_recipient_list_answers_done | backend：小美移除一個從來沒有在名單上的對象 |  | 刪：改成不在名單回 404，Example 失敗 |
| test_organizer_error_codes.py | test_removal_from_the_recipient_list_answers_service_unavailable_without_the_gate | 不寫 | 沒有 Example：每個需要發送閘門的操作都回同一個 503。屬於「操作權限與被拒絕時的說明」 | 留：等「操作權限與被拒絕時的說明」，沒有發送閘門回 503 |
| test_organizer_error_codes.py | test_the_wrong_method_on_a_live_api_route_answers_405_not_404 | 不寫 | 沒有 Example：斷言是用錯方法得到 405，畫面不會發出這種要求。屬於「操作權限與被拒絕時的說明」 | 留：等「操作權限與被拒絕時的說明」，用錯方法回 405 |
| test_organizer_error_codes.py | test_a_domain_refusal_answers_its_catalog_code | 不寫 | 沒有 Example：建立草稿選到不能收通知的人得到 ineligible_recipients (屬於「建立草稿」)，對不存在的追蹤做單筆移除得到 visit_not_found (屬於「移除單筆追蹤的通知對象」)，其他參數屬於各自的追蹤操作 | 留：等「開始追蹤」「移除單筆追蹤的通知對象」，開始已經不存在的追蹤、移除它的通知對象時的說明代碼 |
| test_request_errors.py | test_each_access_refusal_answers_its_request_error_code_and_status | 不寫 | 沒有 Example：讀名單的權限拒絕和其他操作相同。屬於「操作權限與被拒絕時的說明」 | 留：等「操作權限與被拒絕時的說明」，整個測試 |
| test_request_errors.py | test_the_three_403_causes_answer_three_different_codes | 不寫 | 沒有 Example：屬於「操作權限與被拒絕時的說明」 | 留：等「操作權限與被拒絕時的說明」，整個測試 |
| test_organizer_own_record.py | test_the_captain_puts_back_themselves_and_another_organizer | backend：小美自己也在通知名單上、backend：設定者小華在通知名單上，由小美移出 | 沒有 Example：自己移出後名單資料的 own_record 是 withdrawn (屬於「設定者自己也收通知」)；只有服務負責人看得到可放回的人、放回、放回後登入重新出現、紀錄不印出 LINE ID (屬於「放回被移除的設定者」) | 留：等「設定者自己也收通知」，`own_record` 是 `withdrawn`、登入時服務紀錄不印出 LINE ID |
| test_organizer_own_record.py | test_an_organizer_who_is_not_the_captain_cannot_put_anyone_back | 不寫 | 沒有 Example：移除只是這個測試的前置步驟。屬於「放回被移除的設定者」 | 刪：接手「放回被移除的設定者」時已刪除 |
| test_organizer_own_record_journey.py | test_an_organizer_off_the_list_who_is_not_the_captain_is_given_no_action | 不寫 | 沒有 Example：斷言是移出後的提示文字，而且沒有加回按鈕。屬於「設定者自己也收通知」 | 留：等「設定者自己也收通知」，移出後的提示文字 |
| test_organizer_own_record_journey.py | test_the_captain_puts_themselves_back_with_pending_and_failure_shown | 不寫 | 沒有 Example：加回屬於「放回被移除的設定者」，移出提示的文字屬於「設定者自己也收通知」 | 留：等「設定者自己也收通知」，移出提示的文字 |
| test_organizer_notice.py | test_an_organizer_who_cannot_be_sent_to_reads_it_on_the_page_only | 不寫 | 沒有 Example：被移出名單的設定者只在卡片上看到需要處理的事項，不收 LINE。屬於「給設定者的 LINE 通知」 | 留：等「給設定者的 LINE 通知」，整個測試 |
| test_organizer_notice.py | test_an_organizer_taken_off_a_visit_is_not_told_a_second_time | 不寫 | 沒有 Example：移除的是一筆追蹤的通知對象。屬於「給設定者的 LINE 通知」 | 留：等「給設定者的 LINE 通知」，整個測試 |
| test_visit_lifecycle.py | test_a_recipient_can_be_removed_while_another_remains | 不寫 | 沒有 Example：移除的是一筆追蹤的通知對象，走另一個操作。屬於「移除單筆追蹤的通知對象」 | 留：等「移除單筆追蹤的通知對象」，整個測試 |
| test_visit_lifecycle.py | test_removing_the_last_recipient_is_not_allowed_and_writes_nothing | 不寫 | 沒有 Example：移除的是一筆追蹤的通知對象，走另一個操作。屬於「移除單筆追蹤的通知對象」 | 留：等「移除單筆追蹤的通知對象」，整個測試 |
| test_visit_lifecycle.py | test_removing_someone_not_on_the_visit_is_done_and_writes_nothing | 不寫 | 沒有 Example：移除的是一筆追蹤的通知對象，走另一個操作。屬於「移除單筆追蹤的通知對象」 | 留：等「移除單筆追蹤的通知對象」，整個測試 |
| test_visit_lifecycle.py | test_removing_from_a_visit_that_is_not_there_is_not_found | 不寫 | 沒有 Example：移除的是一筆追蹤的通知對象，走另一個操作。屬於「移除單筆追蹤的通知對象」 | 留：等「移除單筆追蹤的通知對象」，整個測試 |
| test_visit_lifecycle.py | test_a_refused_removal_state_is_not_allowed_and_writes_nothing | 不寫 | 沒有 Example：移除的是一筆追蹤的通知對象，走另一個操作。屬於「移除單筆追蹤的通知對象」 | 留：等「移除單筆追蹤的通知對象」，整個測試 |
| test_visit_lifecycle_callers.py | test_the_gate_and_the_removal_route_follow_the_removal_rule | 不寫 | 沒有 Example：移除的是一筆追蹤的通知對象，走另一個操作。屬於「移除單筆追蹤的通知對象」 | 留：等「移除單筆追蹤的通知對象」，整個測試 |
| test_visit_lifecycle_callers.py | test_removing_a_recipient_at_the_organizer_path_takes_them_off_the_visit | 不寫 | 沒有 Example：移除的是一筆追蹤的通知對象，走另一個操作。屬於「移除單筆追蹤的通知對象」 | 留：等「移除單筆追蹤的通知對象」，整個測試 |
| test_visit_lifecycle_callers.py | test_removing_a_recipient_twice_answers_done_both_times | 不寫 | 沒有 Example：移除的是一筆追蹤的通知對象，走另一個操作。屬於「移除單筆追蹤的通知對象」 | 留：等「移除單筆追蹤的通知對象」，整個測試 |
| test_visit_lifecycle_callers.py | test_removing_someone_who_was_never_on_the_visit_answers_done | 不寫 | 沒有 Example：移除的是一筆追蹤的通知對象，走另一個操作。屬於「移除單筆追蹤的通知對象」 | 留：等「移除單筆追蹤的通知對象」，整個測試 |
| test_visit_lifecycle_callers.py | test_removing_the_last_recipient_answers_visit_action_not_allowed | 不寫 | 沒有 Example：移除的是一筆追蹤的通知對象，走另一個操作。屬於「移除單筆追蹤的通知對象」 | 留：等「移除單筆追蹤的通知對象」，整個測試 |
| test_visit_lifecycle_callers.py | test_removing_from_an_unknown_visit_answers_visit_not_found | 不寫 | 沒有 Example：移除的是一筆追蹤的通知對象，走另一個操作。屬於「移除單筆追蹤的通知對象」 | 留：等「移除單筆追蹤的通知對象」，整個測試 |
| test_visit_lifecycle_callers.py | test_the_removal_route_answers_an_outcome_delivered_as_a_plain_string | 不寫 | 沒有 Example：移除的是一筆追蹤的通知對象，走另一個操作。屬於「移除單筆追蹤的通知對象」 | 留：等「移除單筆追蹤的通知對象」，整個測試 |
| test_visit_lifecycle_callers.py | test_removing_a_recipient_from_an_ended_visit_is_refused_with_no_write | 不寫 | 沒有 Example：移除的是一筆追蹤的通知對象，走另一個操作。屬於「移除單筆追蹤的通知對象」 | 留：等「移除單筆追蹤的通知對象」，整個測試 |
| test_worker_draft_rpc.py | test_wrangler_recipient_removal_crosses_real_worker_durable_object_binding | 不寫 | 沒有 Example：移除的是一筆追蹤的通知對象，走另一個操作。屬於「移除單筆追蹤的通知對象」 | 留：等「移除單筆追蹤的通知對象」，整個測試 |
| test_line_delivery_problems.py | test_a_removed_recipient_is_no_longer_named | 不寫 | 沒有 Example：移除的是一筆追蹤的通知對象，走另一個操作。屬於「移除單筆追蹤的通知對象」 | 留：等「移除單筆追蹤的通知對象」，整個測試 |
| test_rehearsal.py | test_rehearsal_started_reminder_keeps_its_last_recipient | 不寫 | 沒有 Example：斷言是單筆追蹤的最後一位通知對象不能移除。屬於「移除單筆追蹤的通知對象」 | 留：等「移除單筆追蹤的通知對象」，整個測試 |
| test_reminder_kinds.py | test_a_removed_recipient_gets_no_reminder | backend：媽媽被移除後，追蹤到了該發進度通知的時候 |  | 刪：測試直接寫出「停用但還沒刪除」的狀態，現在的移除做不出來；開放這件事時要寫的規則已記進地圖 |
| test_schema.py | test_withdrawing_recipient_cascades_identity_linked_events | backend：媽媽已經收過一則進度通知、backend：媽媽有一則已送達的進度通知 | 沒有 Example：資料表的連帶刪除本身。這個檔案在地圖上留在 pytest | 留：不轉成 BDD |
| test_d1_store.py | test_d1_store_uses_bound_prepared_statements_and_reads_results | 不寫 | 沒有 Example：資料庫轉接層回報更新筆數與讀回資料。只驗證內部做法，recipients 只是範例資料 | 留：等「刪除過期資料」，資料庫轉接層回報的更新筆數與讀回的資料 (筆數改壞後 Example 全部通過) |
| test_d1_store.py | test_d1_store_batches_statements_and_reports_each_change_count | 不寫 | 沒有 Example：資料庫轉接層整批執行並回報每句的筆數。只驗證內部做法 | 留：等「刪除過期資料」，整批寫入回報每一句的筆數 (刪除筆數改壞後 Example 全部通過) |
| test_held_cleanup.py | test_send_hold_tick_reports_and_logs_what_it_cleaned_up | 不寫 | 沒有 Example：斷言是暫停中檢查回報與記錄的清理筆數。屬於「刪除過期資料」 | 留：等「刪除過期資料」，暫停中檢查回報的清理筆數 |
| test_start_match_outcomes.py | test_only_a_matched_start_clears_a_confirmed_mismatch | 不寫 | 沒有 Example：移除只是讓開始追蹤沒有通知對象的前置步驟。屬於「開始追蹤」 | 留：等「開始追蹤」，整個測試 |
| test_recipient_consent_journeys.py | test_a_refusal_with_a_code_reads_the_text_for_that_code | 不寫 | 沒有 Example：斷言是同意頁對每種拒絕顯示的文字。屬於「同意接收通知」 | 留：等「同意接收通知」，同意頁的拒絕文字 |
| test_organizer_api.py | test_organizer_reads_eligible_roster_and_creates_draft_with_auth_and_csrf | 不寫 | 沒有 Example：名單資料只列能收通知的人與欄位 (屬於「同意接收通知」「設定者自己也收通知」)，未登入與缺 CSRF 被拒 (屬於「操作權限與被拒絕時的說明」)，其餘屬於「修正草稿」「查看追蹤清單」 | 留：等「同意接收通知」「設定者自己也收通知」「操作權限與被拒絕時的說明」，名單的欄位、權限拒絕，以及夾帶其他欄位被拒絕 |
| test_local_acceptance.py | test_local_http_acceptance_journey | 不寫 | 沒有 Example：名單資料列出兩位家人 (屬於「邀請家人」)，其餘屬於「修正草稿」「開始追蹤」「停止追蹤」與進度通知功能，沒有移除 | 留：等「邀請家人」「設定者自己也收通知」「選擇門診」「開始追蹤」，名單、門診清單與開始追蹤，整條本機流程 |
| test_organizer_page.py | test_a_running_visit_is_named_with_the_agreed_words_through_its_stop | 不寫 | 沒有 Example：「通知名單」標題只斷言維持一行。屬於「查看追蹤清單」 | 刪：改成標題或按鈕換行後，第一個 Example 失敗；用詞與停止的結果由其他 Example 證明 |
| test_organizer_page.py | test_the_dashboard_fits_the_screen_width_with_no_clipped_control | 不寫 | 沒有 Example：斷言是整頁在手機寬度不橫向捲動、沒有被切掉的控制項，包含通知名單區塊。屬於「查看追蹤清單」 | 刪：把卡片改寬後，Example 失敗；電腦與手機的畫面都會執行 |
| organizer-api.test.js | member withdrawal uses the organizer removal route with CSRF | frontend：小美移除媽媽 | 沒有 Example：路徑裡的 ID 有編碼 (只驗證內部做法)；帶 CSRF 標頭 (屬於「操作權限與被拒絕時的說明」) | 刪：拿掉 CSRF 後前端 Example 失敗；ID 編碼只是內部做法 (ID 只含網址安全字元) |
| organizer-api.test.js | GET clients use the approved organizer list routes and response envelopes | frontend：名單上有兩位家人和小美自己 | 沒有 Example：讀名單與追蹤清單用的路徑、方法、標頭與外層欄位。只驗證內部做法，改壞時名單讀不出來由這個 Example 發現；追蹤清單部分屬於「查看追蹤清單」 | 刪：讀名單或讀追蹤清單的路徑錯了，兩個 Example 的畫面都讀不出來 |
| organizer-api.test.js | recipient removal uses the existing ordered route with CSRF | 不寫 | 沒有 Example：移除的是一筆追蹤的通知對象，走另一個操作。屬於「移除單筆追蹤的通知對象」 | 留：等「移除單筆追蹤的通知對象」，整個測試 |
| visit-state.test.js | Start can only be requested for a complete draft and a selected recipient | 不寫 | 沒有 Example：屬於「開始追蹤」 | 留：等「開始追蹤」，整個測試 |
