# 舊測試對照：自動結束追蹤：看診號碼離開候診名單

| 測試檔 | 測試名稱 | 去處 | 說明 | 接手結果 |
|---|---|---|---|---|
| test_number_left_list.py | test_two_reads_without_the_number_send_one_message_and_end_the_visit | backend：85 號已報到，前面還有 12 人，之後連續 2 次名單只有 90 號、backend：85 號從來沒有報到，離開名單前是<狀態>、backend：85 號未報到，之後第 1 次名單只有 90 號 |  | 刪：改成 1 次或 3 次才結束、兩種文字互換後，去處的 Example 失敗 |
| test_number_left_list.py | test_a_checked_in_number_already_told_almost_turn_ends_silently | backend：兩人都收到過快輪到了 |  | 刪：改成收到過快輪到了也通知後，「兩人都收到過快輪到了」失敗 |
| test_number_left_list.py | test_one_absent_read_does_not_end_the_visit | backend：85 號未報到，之後第 1 次名單只有 90 號、backend：名單少了 85 號 1 次後又列出，接著再少 1 次 |  | 刪：改成又列出時不重新計算後，「名單少了 85 號 1 次後又列出，接著再少 1 次」失敗 |
| test_number_left_list.py | test_a_read_that_proves_nothing_never_counts_as_absent | backend：名單少了 85 號 1 次後，讀到沒有看診號碼清單的頁面、backend：85 號未報到，還沒開始叫號，連續 2 次名單只有 90 號、backend：名單少了 85 號 1 次後，讀到系統看不懂的情況 |  | 刪：三種讀取各自改成算沒有列出後，對應的 Example 都失敗 |
| test_number_left_list.py | test_a_number_never_listed_is_not_reported_as_gone | backend：一開始就連續 2 次名單只有 90 號 |  | 刪：改成沒有列出過也計算後，「一開始就連續 2 次名單只有 90 號」失敗 |
| test_number_left_list.py | test_a_skipped_read_of_this_session_can_end_the_visit | backend：依報到順序看診，85 號已報到，之後連續 2 次名單沒有 85 號、backend：85 號已報到，之後目前燈號空白，連續 2 次名單只有 90 號 |  | 刪：改成這兩種頁面都不計算後，去處的 Example 失敗 |
| test_number_left_list.py | test_the_visit_and_its_data_are_deleted_48_hours_after_it_ended | backend：85 號未報到，之後連續 2 次名單只有 90 號 | 沒有 Example：到了刪除時間真的刪除。屬於「刪除過期資料」 | 留：等「刪除過期資料」，到了刪除時間真的刪除 |
| test_number_left_list.py | test_ending_cancels_every_other_unsettled_reminder_with_the_end_reason | backend：快輪到了沒有回覆，之後連續 2 次名單只有 90 號、backend：無法取得進度沒有回覆，接著名單第 2 次只有 90 號 | 沒有 Example：取消時記下原因。屬於「傳送與重試 LINE 通知」 | 留：等「傳送與重試 LINE 通知」，取消的進度通知記下原因 |
| test_number_left_list.py | test_the_final_message_is_retried_with_its_key_after_the_visit_ended | backend：結束時送出的通知沒有回覆，看診日還沒過 | 沒有 Example：重送用同一把重送鑰匙、每次重送的間隔與嘗試次數。屬於「傳送與重試 LINE 通知」 | 留：等「傳送與重試 LINE 通知」，重送用同一把鑰匙、間隔與嘗試次數 |
| test_number_left_list.py | test_an_owed_final_message_is_given_up_at_the_cutoff | backend：結束時送出的通知沒有回覆，到了 23:59 | 沒有 Example：取消時記下原因。屬於「傳送與重試 LINE 通知」 | 留：等「傳送與重試 LINE 通知」，取消的離開名單通知記下原因 |
| test_number_left_list.py | test_the_visit_is_not_deleted_while_its_final_message_is_unsettled | 不寫 | 沒有 Example：還有通知沒有結果時不刪除。屬於「刪除過期資料」 | 留：等「刪除過期資料」，還有離開名單的通知沒有結果時不刪除 |
| test_number_left_list.py | test_one_fetch_handed_out_twice_is_one_read | backend：名單少了 85 號 1 次後，又拿到同一次讀取的結果 |  | 刪：改成同一次讀取也計算後，「名單少了 85 號 1 次後，又拿到同一次讀取的結果」失敗 |
| test_reminder_decision.py | test_a_read_that_lists_numbers_without_the_patients_forgets_the_status | backend：85 號未報到，之後連續 2 次名單只有 90 號 | 沒有 Example：全部的記憶內容。其餘屬於進度通知規則，已由那些功能接手 | 刪：沒列出幾次由「85 號未報到，之後連續 2 次名單只有 90 號」接手，其餘斷言在進度通知規則的功能已接手 |
| test_reminder_decision.py | test_a_check_in_order_clinic_whose_position_never_moved_sends_nothing | backend：依報到順序看診，還不能確定已開始叫號，連續 2 次名單沒有 85 號 |  | 刪：改成還不能確定開始叫號也計算後，這個 Example 失敗 |
| test_reminder_decision.py | test_a_check_in_is_remembered_after_reads_that_leave_the_number_out | backend：依報到順序看診，85 號已報到，之後連續 2 次名單沒有 85 號 | 沒有 Example：第 3 次之後繼續累加。只驗證內部做法：第 2 次就已經結束追蹤 | 刪：沒列出幾次由「依報到順序看診，85 號已報到，之後連續 2 次名單沒有 85 號」接手，其餘斷言在進度通知規則的功能已接手 |
| test_reminder_kinds.py | test_a_number_once_shown_checked_in_is_never_told_to_check_in | backend：依報到順序看診，85 號已報到，之後連續 2 次名單沒有 85 號、backend：結束時送出的通知，LINE 都已收下、backend：兩人都收到過快輪到了 |  | 刪：改成不結束、或收到過快輪到了也通知後，去處的 Example 失敗 |
| visit-state.test.js | an ended visit says why it ended, in the organizer's words | 不寫 | 沒有 Example：每種結束原因在畫面上的文字。屬於「查看追蹤清單」 | 刪：改成每種原因說同一句後，第二個 Example 失敗；由設定者停止的文字由第一個證明 |
