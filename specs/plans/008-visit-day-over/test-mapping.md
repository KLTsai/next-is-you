# 舊測試對照：自動結束追蹤：看診日期已過

| 測試檔 | 測試名稱 | 去處 | 說明 | 接手結果 |
|---|---|---|---|---|
| test_visit_lifecycle.py | test_the_day_over_end_starts_at_the_cutoff | backend：系統在 23:59 檢查、backend：系統在 23:58:59 檢查 |  | 刪：改成 23:58 或 23:59:30 結束後，去處的 Example 失敗 |
| test_visit_lifecycle.py | test_a_day_over_end_found_late_counts_from_the_visit_days_cutoff | backend：系統隔天 10:00 才檢查 |  | 刪：改成從檢查時間算後，「系統隔天 10:00 才檢查」失敗 |
| test_visit_lifecycle.py | test_the_day_over_end_leaves_a_visit_that_is_not_active | backend：看診號碼 90 還沒開始追蹤、backend：小美停止時還有進度通知沒有結果，到 23:59 追蹤仍是停止中、backend：看診號碼 85 在 21:00 就已經停止並結束 |  | 刪：草稿、停止中、已結束三種狀態各自改壞後，對應的 Example 都失敗 |
| test_visit_lifecycle.py | test_the_day_over_end_rejects_a_naive_time_and_writes_nothing | 不寫 | 沒有 Example：時間沒有時區就拒絕。只驗證內部做法：時間都由產品自己產生，一定帶時區 | 刪：只驗證內部做法，產品不會傳沒有時區的時間 |
| test_visit_lifecycle.py | test_ending_a_visit_cancels_its_pending_and_unknown_reminders | backend：23:58 準備好的進度通知還沒送出、backend：23:54 送出的進度通知，LINE 沒有回覆是否收到，原本 23:59 會重送 | 沒有 Example：取消時記下原因。屬於「傳送與重試 LINE 通知」 | 留：等「傳送與重試 LINE 通知」，取消的進度通知記下原因 |
| test_visit_lifecycle.py | test_ending_a_visit_records_when_each_reminder_was_cancelled | 不寫 | 沒有 Example：取消時記下時間。屬於「傳送與重試 LINE 通知」 | 留：等「傳送與重試 LINE 通知」，取消的進度通知記下時間 |
| test_visit_lifecycle.py | test_a_visit_is_deleted_48_hours_after_it_ended_for_every_reason | backend：系統在 23:59 檢查 | 沒有 Example：到了刪除時間真的刪除。屬於「刪除過期資料」 | 留：等「刪除過期資料」，到了刪除時間真的刪除 |
| test_visit_lifecycle_callers.py | test_every_day_over_call_site_ends_through_the_end_step | backend：系統在 23:59 檢查、backend：系統在 23:58 開始檢查，<時刻>到了 23:59 | 沒有 Example：結束後發送紀錄仍然一致，下一次檢查不會暫停發送。屬於「暫停與恢復發送」 | 留：等「暫停與恢復發送」，結束後發送紀錄仍然一致，下一次檢查不會暫停發送 |
| test_persistence.py | test_cutoff_is_based_on_taipei_2359_and_retains_terminal_data_48_hours | backend：系統在 23:59 檢查、backend：系統在 23:58:59 檢查 | 沒有 Example：48 小時後刪除。屬於「刪除過期資料」 | 留：等「刪除過期資料」，48 小時後刪除 |
| test_persistence.py | test_cleanup_does_not_delete_a_terminal_visit_with_an_inflight_event | 不寫 | 沒有 Example：還在送出時不刪除。屬於「刪除過期資料」 | 留：等「刪除過期資料」，還在送出時不刪除 |
| test_scheduler_outbox.py | test_taipei_cutoff_blocks_new_request_at_and_after_boundary | backend：系統在 23:58:59 檢查、backend：23:58 準備好的進度通知還沒送出 |  | 刪：改成 23:58 或 23:59:30 結束後，去處的 Example 失敗 |
| test_scheduler_outbox.py | test_cutoff_rechecked_after_durable_pre_request_work | backend：系統在 23:58 開始檢查，<時刻>到了 23:59 | 沒有 Example：沒有送出的那一則不算一次嘗試，以及當下就結束而不是下一分鐘。只驗證內部做法：追蹤已經結束不會再送，結束時間一樣是 23:59 | 刪：拿掉送出前的 23:59 檢查後，「向 LINE 送出前一刻」失敗；其餘只驗證內部做法 |
| test_send_record_failed_step.py | test_tick_fails_after_ending_a_visit_whose_day_is_over | 不寫 | 沒有 Example：這次檢查在結束追蹤後中斷，之後發送紀錄仍然一致，不會暫停發送。屬於「暫停與恢復發送」 | 留：等「暫停與恢復發送」，檢查中斷後發送紀錄仍然一致 |
| test_send_record_failed_step.py | test_tick_fails_after_ending_a_visit_between_reads | 不寫 | 沒有 Example：這次檢查在結束追蹤後中斷，之後發送紀錄仍然一致，不會暫停發送。屬於「暫停與恢復發送」 | 留：等「暫停與恢復發送」，檢查中斷後發送紀錄仍然一致 |
| test_send_record_failed_step.py | test_tick_fails_after_ending_a_visit_instead_of_sending | backend：系統在 23:58 開始檢查，<時刻>到了 23:59 | 沒有 Example：這次檢查在結束追蹤後中斷，之後發送紀錄仍然一致，不會暫停發送。屬於「暫停與恢復發送」 | 留：等「暫停與恢復發送」，檢查中斷後發送紀錄仍然一致 |
| test_send_record_failed_step.py | test_tick_fails_while_abandoning_an_attempt_at_the_cutoff | backend：系統在 23:58 開始檢查，<時刻>到了 23:59 | 沒有 Example：這次檢查在結束追蹤後中斷，之後發送紀錄仍然一致，不會暫停發送。屬於「暫停與恢復發送」 | 留：等「暫停與恢復發送」，檢查中斷後發送紀錄仍然一致 |
| test_ntuh_read_window.py | test_a_visit_whose_clinic_never_called_ends_at_the_end_of_the_day | backend：系統在 23:59 檢查、backend：頁面一直顯示還沒叫號，檢查到 17:00 | 第二個 Example 在「自動結束追蹤：門診一小時沒有變化」 | 刪：改成沒叫號也會因為沒有變化而結束後，「頁面一直顯示還沒叫號，檢查到 17:00」失敗；改成 23:59:30 才結束後，「系統在 23:59 檢查」失敗 |
| visit-state.test.js | an ended visit says why it ended, in the organizer's words | 不寫 | 沒有 Example：每種結束原因在畫面上的文字。屬於「查看追蹤清單」 | 刪：改成每種原因說同一句後，第二個 Example 失敗；由設定者停止的文字由第一個證明 |
| test_rehearsal.py | test_rehearsal_expired_reminder_offers_no_correction | backend：系統隔天 10:00 才檢查 | 沒有 Example：看診日期已過的卡片不能修正。屬於「查看追蹤清單」 | 刪：在已結束的卡片加上按鈕後，第一個 Example 失敗；改成已結束還有動作後，第二個失敗 |
