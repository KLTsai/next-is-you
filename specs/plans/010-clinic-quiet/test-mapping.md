# 舊測試對照：自動結束追蹤：門診一小時沒有變化

| 測試檔 | 測試名稱 | 去處 | 說明 | 接手結果 |
|---|---|---|---|---|
| test_clinic_quiet.py | test_60_minutes_with_no_change_ends_the_visit_and_stops_the_reads | backend：14:02 開始叫號後頁面沒有變化，檢查到 15:02、backend：14:02 開始叫號後頁面沒有變化，檢查到 15:01、backend：15:02 結束後，系統繼續檢查到 16:30 |  | 刪：改成 61 分鐘後，「14:02 開始叫號後頁面沒有變化，檢查到 15:02」失敗 |
| test_clinic_quiet.py | test_a_clinic_that_has_not_called_is_never_ended | backend：頁面一直顯示還沒叫號，檢查到 17:00 |  | 刪：改成沒叫號也會結束後，這個 Example 失敗 |
| test_clinic_quiet.py | test_a_page_frozen_from_an_earlier_session_never_ends_the_visit | backend：第一次讀取就顯示叫過號，之後沒有變化，檢查到 17:00 |  | 刪：改成有目前燈號就當成已開始叫號後，這個 Example 失敗 |
| test_clinic_quiet.py | test_a_change_in_one_thing_alone_restarts_the_count | backend：14:40 只有<項目>變了，檢查到 15:39、backend：14:40 只有<項目>變了，檢查到 15:40 |  | 刪：每一項各自改成不算變化後，這一項的 Example 都失敗 |
| test_clinic_quiet.py | test_unreadable_reads_never_end_the_visit_and_an_unchanged_page_does | backend：14:10 起醫院網站沒有回應，檢查到 15:29、backend：14:10 到 15:29 醫院網站沒有回應，恢復後頁面沒有變化 |  | 刪：改成讀不到也會結束、或讀不到就重新計算後，去處的 Example 各自失敗 |
| test_clinic_quiet.py | test_a_page_that_changed_during_an_outage_restarts_the_count | backend：14:10 到 15:29 醫院網站沒有回應，恢復後目前燈號變了，檢查到 16:25、backend：14:10 到 15:29 醫院網站沒有回應，恢復後目前燈號變了，檢查到 16:45 |  | 刪：改成目前燈號不算變化後，去處的 Example 失敗 |
| test_clinic_quiet.py | test_an_unchanged_page_after_a_short_outage_still_waits_out_the_hour | backend：14:03 到 14:20 醫院網站沒有回應，恢復後頁面沒有變化，檢查到 15:01 |  | 刪：改成 59 分鐘後，這個 Example 失敗 |
| test_clinic_quiet.py | test_lost_clinic_memory_needs_a_new_call_and_then_a_new_hour | backend：14:31 失去門診資料，之後頁面沒有變化，檢查到 16:00、backend：14:31 失去門診資料，16:01 目前燈號變了，檢查到 17:00、backend：14:31 失去門診資料，16:01 目前燈號變了，檢查到 17:02 |  | 刪：改成有目前燈號就當成已開始叫號後，去處的 Example 失敗 |
| test_clinic_quiet.py | test_the_end_cancels_every_unsettled_reminder_and_sends_none | backend：14:02 送出的進度通知沒有回覆，15:10 才再檢查 | 沒有 Example：取消時記下原因。屬於「傳送與重試 LINE 通知」 | 留：等「傳送與重試 LINE 通知」，取消的進度通知記下原因 |
| test_clinic_quiet.py | test_a_number_gone_on_the_same_read_ends_with_number_left_list | backend：名單少了 28 號之後沒有變化，第 2 次讀到時已過 60 分鐘 | 離開名單的通知由「自動結束追蹤：看診號碼離開候診名單」證明 | 刪：改成以門診沒有變化為準後，這個 Example 失敗 |
| test_clinic_quiet.py | test_the_visit_and_its_data_are_deleted_48_hours_after_it_ended | backend：14:02 開始叫號後頁面沒有變化，檢查到 15:02 | 沒有 Example：到了刪除時間真的刪除。屬於「刪除過期資料」 | 留：等「刪除過期資料」，到了刪除時間真的刪除 |
| test_clinic_quiet.py | test_a_reader_that_already_decided_still_ends_the_visit | backend：15:02 要結束時資料沒有存成功，檢查到 15:05 |  | 刪：改成判斷過就不再結束後，這個 Example 失敗 |
| test_clinic_quiet.py | test_an_end_reason_with_no_end_step_fails_and_leaves_the_visit_running | 不寫 | 沒有 Example：沒有對應結束步驟的原因會失敗。只驗證內部做法：產品只會判斷出離開名單與門診沒有變化兩種 | 刪：只驗證內部做法，產品不會判斷出沒有對應步驟的原因 |
| test_clinic_quiet.py | test_a_quiet_clinic_is_not_read_again_and_answers_start_as_ended | 不寫 | 沒有 Example：開始時讀到一小時沒有變化，當成門診已結束。屬於「開始追蹤」 | 留：等「開始追蹤」，開始時讀到一小時沒有變化，當成門診已結束 |
| test_clinic_quiet.py | test_start_on_a_clinic_decided_as_ended_is_refused_as_looking_ended | 不寫 | 沒有 Example：門診看起來已結束時不能開始。屬於「開始追蹤」 | 留：等「開始追蹤」，門診看起來已結束時不能開始 |
| test_clinic_quiet.py | test_start_whose_own_read_finds_the_clinic_quiet_is_refused_the_same | 不寫 | 沒有 Example：門診看起來已結束時不能開始。屬於「開始追蹤」 | 留：等「開始追蹤」，門診看起來已結束時不能開始 |
| test_clinic_quiet.py | test_start_on_a_blank_clinic_not_yet_decided_as_ended_is_accepted | 不寫 | 沒有 Example：目前燈號空白但還沒判斷結束時可以開始。屬於「開始追蹤」 | 留：等「開始追蹤」，目前燈號空白但還沒判斷結束時可以開始 |
| test_clinic_quiet.py | test_a_page_that_stood_still_for_40_minutes_and_moved_records_40 | 不寫 | 沒有 Example：結束時記下門診多久沒有變化。屬於「門診最長沒有變化的紀錄」 | 留：等「門診最長沒有變化的紀錄」，結束時記下門診多久沒有變化 |
| test_clinic_quiet.py | test_a_visit_records_only_what_happened_during_it | 不寫 | 沒有 Example：結束時記下門診多久沒有變化。屬於「門診最長沒有變化的紀錄」 | 留：等「門診最長沒有變化的紀錄」，只記追蹤期間的時間 |
| test_clinic_quiet.py | test_time_the_page_could_not_be_read_is_not_counted_as_standing_still | 不寫 | 沒有 Example：結束時記下門診多久沒有變化。屬於「門診最長沒有變化的紀錄」 | 留：等「門診最長沒有變化的紀錄」，讀不到的時間不算 |
| test_clinic_quiet.py | test_the_record_outlives_the_visit_and_names_no_one | 不寫 | 沒有 Example：結束時記下門診多久沒有變化。屬於「門診最長沒有變化的紀錄」 | 留：等「門診最長沒有變化的紀錄」，追蹤刪除後紀錄仍在，而且認不出是誰 |
| test_clinic_quiet.py | test_a_visit_ended_at_its_days_cutoff_keeps_its_record | 不寫 | 沒有 Example：結束時記下門診多久沒有變化。屬於「門診最長沒有變化的紀錄」 | 留：等「門診最長沒有變化的紀錄」，看診日期已過時也留下紀錄 |
| test_clinic_quiet.py | test_a_visit_whose_clinic_never_called_records_nothing | 不寫 | 沒有 Example：結束時記下門診多久沒有變化。屬於「門診最長沒有變化的紀錄」 | 留：等「門診最長沒有變化的紀錄」，沒有開始叫號就不留紀錄 |
| test_clinic_quiet.py | test_writing_the_record_causes_no_send_interruption_on_the_next_tick | 不寫 | 沒有 Example：結束時記下門診多久沒有變化。屬於「門診最長沒有變化的紀錄」 | 留：等「門診最長沒有變化的紀錄」，寫入紀錄不會造成暫停發送 |
| test_clinic_memory.py | test_the_longest_no_change_stretch_is_one_the_page_moved_after | 不寫 | 沒有 Example：全部斷言。屬於「門診最長沒有變化的紀錄」 | 留：等「門診最長沒有變化的紀錄」，之後有變化的那一段才算 |
| test_clinic_memory.py | test_a_stretch_running_when_a_visit_starts_counts_from_its_start | 不寫 | 沒有 Example：全部斷言。屬於「門診最長沒有變化的紀錄」 | 留：等「門診最長沒有變化的紀錄」，從追蹤開始才算 |
| test_clinic_memory.py | test_stillness_before_the_first_call_is_not_counted | 不寫 | 沒有 Example：全部斷言。屬於「門診最長沒有變化的紀錄」 | 留：等「門診最長沒有變化的紀錄」，開始叫號前不算 |
| test_clinic_memory.py | test_the_time_around_a_failed_read_is_not_standing_still | 不寫 | 沒有 Example：全部斷言。屬於「門診最長沒有變化的紀錄」 | 留：等「門診最長沒有變化的紀錄」，讀取失敗前後不算 |
| test_clinic_memory.py | test_more_than_10_minutes_with_no_read_is_not_standing_still | 不寫 | 沒有 Example：全部斷言。屬於「門診最長沒有變化的紀錄」 | 留：等「門診最長沒有變化的紀錄」，超過 10 分鐘沒有讀取就不算 |
| test_ntuh_reader.py | test_a_list_read_never_decides_the_clinic_ended | 不寫 | 沒有 Example：門診名單沒有號碼時算讀不到，也不結束追蹤。屬於「讀取看診進度」 | 留：等「讀取看診進度」，門診名單沒有號碼時算讀不到，也不結束追蹤 |
| test_ntuh_reader.py | test_blank_list_reads_count_as_unusable_reads_and_never_end_the_clinic | 不寫 | 沒有 Example：門診名單沒有號碼時算讀不到，也不結束追蹤。屬於「讀取看診進度」 | 留：等「讀取看診進度」，門診名單沒有號碼時算讀不到，也不結束追蹤 |
| visit-state.test.js | an ended visit says why it ended, in the organizer's words | 不寫 | 沒有 Example：每種結束原因在畫面上的文字。屬於「查看追蹤清單」 | 刪：改成每種原因說同一句後，第二個 Example 失敗；由設定者停止的文字由第一個證明 |
