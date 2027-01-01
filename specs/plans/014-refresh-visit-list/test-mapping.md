# 舊測試對照：自動更新追蹤清單

| 測試檔 | 測試名稱 | 去處 | 說明 | 接手結果 |
|---|---|---|---|---|
| test_visits_polling.py | test_a_stuck_stopping_visit_is_polled_after_2_4_8_16_32_60_60_seconds_with_one_request_each | frontend：看診號碼 85 一直停止中，小美停留 182 秒 |  | 刪：改掉任何一段間隔，或多讀一份名單後，Example 失敗 |
| test_visits_polling.py | test_an_open_page_with_a_stuck_stopping_visit_makes_at_most_1500_requests_in_a_day | frontend：看診號碼 85 一直停止中，小美停留 182 秒 |  | 刪：間隔固定在 60 秒時，一天最多 1440 次加上開頭幾次；改短最長的間隔後，Example 失敗 |
| test_visits_polling.py | test_pressing_stop_starts_the_waits_again_at_2_seconds | frontend：看診號碼 85 已停止中 14 秒，小美再停止看診號碼 86 |  | 刪：改成不重新開始後，Example 失敗 |
| test_visits_polling.py | test_during_a_send_interruption_every_wait_is_60_seconds | frontend：看診號碼 85 停止中，LINE 通知已暫停發送，小美停留 180 秒 |  | 刪：改成照平常的間隔後，Example 失敗 |
| test_visits_polling.py | test_the_paused_state_arrives_with_the_visits_list_and_costs_no_request | frontend：看診號碼 85 停止中，LINE 通知在第 2 秒更新前暫停發送 | 沒有 Example：按下暫停的標示後打開說明，恢復發送後標示消失。屬於「暫停與恢復發送」 | 留：等「暫停與恢復發送」，按下暫停的標示後打開說明，恢復發送後標示消失 |
| test_visits_polling.py | test_a_hidden_page_sends_nothing_and_polls_at_once_when_shown_again | frontend：看診號碼 85 停止中，小美切到其他分頁 600 秒、frontend：看診號碼 85 停止中，離開的時候停止完成 |  | 刪：改成看不到時也更新，或回來時再等一段時間後，對應的 Example 各自失敗 |
| test_visits_polling.py | test_a_failed_poll_shows_the_notice_the_waits_go_on_and_the_next_success_clears_it | frontend：看診號碼 85 停止中，服務讀不到追蹤清單 6 秒、frontend：看診號碼 85 停止中，第 2 秒更新失敗，第 6 秒恢復 |  | 刪：改成不說明、失敗後不再更新、清掉卡片、留著舊說明後，對應的 Example 各自失敗 |
| test_visits_polling.py | test_a_background_poll_answering_401_signs_the_page_out | frontend：看診號碼 85 停止中，登入在第 2 秒更新前過期 |  | 刪：改成不回到登入畫面，或繼續更新後，Example 失敗 |
| test_visits_polling.py | test_shown_again_after_a_family_member_was_removed_elsewhere_the_list_drops_them | frontend：看診號碼 85 追蹤中，離開的時候爸爸被移出通知名單 |  | 刪：改成只有停止中時才在回來時更新後，Example 失敗 |
| test_visits_polling.py | test_shown_again_while_typing_chinese_keeps_the_text_and_the_caret | frontend：稱呼用注音打到一半、frontend：稱呼打了小妹，輸入位置在第 1 個字後面、frontend：更新等候時，小美選好了媽 |  | 刪：改成選字時照樣更新、輸入位置跳到最後、選好後不更新後，對應的 Example 各自失敗 |
| visits-poller.test.js | while a visit stays stopping the waits are 2, 4, 8, 16, 32, then 60 seconds | frontend：看診號碼 85 一直停止中，小美停留 182 秒 |  | 刪：改掉任何一段間隔後，Example 失敗 |
| visits-poller.test.js | no timer runs while no visit is stopping | frontend：看診號碼 85 追蹤中，小美停留 600 秒 |  | 刪：改成一律自動更新後，Example 失敗 |
| visits-poller.test.js | a stopping visit that finished ends the polling and resets the waits | frontend：看診號碼 85 停止中，第 2 秒更新時已經結束、frontend：看診號碼 85 停止 30 秒後結束，小華再停止看診號碼 86 |  | 刪：改成結束後繼續更新後，第一個 Example 失敗；改成結束後不重新計算間隔後，第二個失敗 |
| visits-poller.test.js | pressing Stop starts again at 2 seconds | frontend：看診號碼 85 已停止中 14 秒，小美再停止看診號碼 86 |  | 刪：改成不重新開始後，Example 失敗 |
| visits-poller.test.js | during a send interruption every wait is 60 seconds | frontend：看診號碼 85 停止中，LINE 通知已暫停發送，小美停留 180 秒 |  | 刪：改成照平常的間隔後，Example 失敗 |
| visits-poller.test.js | a hidden page does not poll, and polls at once when shown again | frontend：看診號碼 85 停止中，小美切到其他分頁 600 秒、frontend：看診號碼 85 停止中，離開的時候停止完成 |  | 刪：改成看不到時也更新，或回來時再等一段時間後，對應的 Example 各自失敗 |
| visits-poller.test.js | shown again without a stopping visit still polls once, and then stays quiet | frontend：看診號碼 85 追蹤中，離開的時候爸爸被移出通知名單、frontend：看診號碼 85 追蹤中，小美停留 600 秒 |  | 刪：改成只有停止中時才在回來時更新，或一律自動更新後，對應的 Example 各自失敗 |
| visits-poller.test.js | a page that opens hidden does not start a timer | frontend：看診號碼 85 停止中，頁面在背景分頁打開 600 秒 |  | 刪：改成不看頁面是否看得到後，Example 失敗 |
| visits-poller.test.js | one poll at a time: shown again during a poll adds none | frontend：第 2 秒的更新還沒有結果，小美離開又回到頁面 |  | 刪：改成可以同時送出兩次後，Example 失敗 |
| visits-poller.test.js | a failed poll keeps the waits going and the next success ends them | frontend：看診號碼 85 停止中，服務讀不到追蹤清單 6 秒、frontend：看診號碼 85 停止中，第 2 秒更新失敗，第 6 秒恢復 |  | 刪：改成失敗後不再更新後，Example 失敗 |
| visits-poller.test.js | at most 1,500 polls in 24 hours while a visit stays stopping | frontend：看診號碼 85 一直停止中，小美停留 182 秒 |  | 刪：間隔固定在 60 秒時，一天最多 1440 次加上開頭幾次；改短最長的間隔後，Example 失敗 |
| test_background_repaint.py | test_calendar_stays_open_while_a_visit_is_stopping | frontend：看診日期的月曆打開著 |  | 刪：改成月曆打開時照樣更新後，Example 失敗 |
| test_background_repaint.py | test_calendar_stays_open_when_the_visit_finishes_stopping | frontend：看診日期的月曆打開著、frontend：更新等候時，小美關上看診日期的月曆 |  | 刪：改成月曆打開時照樣更新，或關上後不更新後，對應的 Example 各自失敗 |
| test_background_repaint.py | test_calendar_stays_open_when_the_clinics_arrive | 不寫 | 沒有 Example：門診名單讀完時，不關掉打開的月曆。屬於「選擇門診」 | 留：等「選擇門診」，門診名單讀完時，不關掉打開的月曆 |
| test_background_repaint.py | test_half_typed_date_is_kept_while_a_visit_is_stopping | frontend：看診號碼 85 一直停止中，看診日期先打了 0020，過 6 秒再打 260929 |  | 刪：改成每次都重畫後，Example 失敗 |
| test_background_repaint.py | test_last_part_of_a_date_can_be_typed | 不寫 | 沒有 Example：打完日期觸發讀取門診名單時，還能打完最後一段。屬於「選擇門診」 | 留：等「選擇門診」，打完日期觸發讀取門診名單時，還能打完最後一段 |
| test_background_repaint.py | test_number_typed_while_the_clinics_load_is_kept | 不寫 | 沒有 Example：正在讀門診名單時打的看診號碼不會不見。屬於「選擇門診」 | 留：等「選擇門診」，正在讀門診名單時打的看診號碼不會不見 |
| test_background_repaint.py | test_dropdown_stays_open_while_a_visit_is_stopping | frontend：科別的選單打開著 |  | 刪：改成選單打開時照樣更新後，Example 失敗 |
| test_background_repaint.py | test_running_visit_card_tells_why_the_source_is_unavailable | frontend：看診號碼 82 的門診還沒開始叫號、frontend：讀取看診號碼 82 的看診進度時逾時、frontend：看診號碼 82 的看診進度已經過期 | 沒有 Example：還沒檢查過時說來源暫不可用。是已知問題，記在地圖 (#489) | 刪：拿掉原因後，三個 Example 都失敗 |
| test_organizer_page.py | test_slow_scrolling_with_a_focused_field_is_never_pulled_back | frontend：鍵盤停在看診日期，畫面已往下捲到看不到它、frontend：鍵盤停在稱呼，畫面已往下捲到看不到它、frontend：鍵盤停在科別，畫面已往下捲到看不到它 |  | 刪：改成更新時捲回欄位後，對應的 Example 失敗 |
| test_organizer_page.py | test_a_focused_field_that_is_off_screen_does_not_move_the_page | frontend：鍵盤停在看診日期，畫面已往下捲到看不到它、frontend：鍵盤停在稱呼，畫面已往下捲到看不到它、frontend：鍵盤停在科別，畫面已往下捲到看不到它 |  | 刪：改成更新時捲回欄位後，對應的 Example 失敗 |
| test_organizer_page.py | test_typing_across_repaints_keeps_every_character_and_the_caret | frontend：稱呼打了小妹，輸入位置在第 1 個字後面、frontend：看診號碼打了 12345，輸入位置在第 2 個數字後面 |  | 刪：改成更新後失去焦點，或輸入位置跳到最後後，兩個 Example 都失敗 |
| test_organizer_page.py | test_a_word_being_composed_keeps_its_candidates_across_polls | frontend：稱呼用注音打到一半、frontend：更新等候時，小美選好了媽 |  | 刪：改成選字時照樣更新，或選好後不更新後，對應的 Example 各自失敗 |
| test_organizer_page.py | test_choices_survive_repaints | frontend：表單已填好看診號碼 90 的新草稿 |  | 刪：改成更新時不記住表單後，Example 失敗 |
| test_organizer_page.py | test_a_doctor_chosen_from_the_published_clinics_survives_repaints | frontend：表單已填好看診號碼 90 的新草稿 |  | 刪：改成更新時不記住表單後，Example 失敗 |
| test_organizer_page.py | test_the_confirm_step_keeps_its_focus_through_a_background_repaint | frontend：小美被詢問是否確定停止看診號碼 86 |  | 刪：改成更新後詢問消失，或失去焦點後，Example 失敗 |
| test_organizer_page.py | test_stopping_a_running_visit_follows_it_until_it_has_stopped | frontend：看診號碼 85 停止中，服務讀不到追蹤清單 6 秒、frontend：看診號碼 85 停止中，第 2 秒更新失敗，第 6 秒恢復、frontend：表單已填好看診號碼 90 的新草稿、frontend：看診號碼 85 停止中，LINE 收下進度通知 |  | 刪：改成不說明更新失敗、更新時清掉表單後，對應的 Example 各自失敗；停止的結果由最後一個證明 |
| test_organizer_page.py | test_a_stop_that_finishes_leaves_the_outcome_of_a_later_action | frontend：停止看診號碼 85 之後，小美儲存草稿失敗 |  | 刪：改成更新時清掉結果後，Example 失敗 |
| test_rehearsal.py | test_rehearsal_stop_shows_stopping_while_fake_line_request_is_in_flight | frontend：看診號碼 85 停止中，服務讀不到追蹤清單，小美按下重新整理、backend：小美停止時，LINE 還沒回覆一則進度通知、backend：小美停止後，LINE 才收下那則進度通知、frontend：小美確定停止時，一則進度通知正在送出 |  | 刪：改成按下更新失敗時不說會自動重試後，第一個 Example 失敗；停止中的其餘行為由「停止追蹤」的 Example 證明 |
| test_member_label_typing.py | test_rehearsal_member_label_typed_by_the_organizer_is_not_cleared | 不寫 | 沒有 Example：複製連結後的文字恢復時，不清掉下一位的稱呼。屬於「邀請家人」 | 留：等「邀請家人」，複製連結後的文字恢復時，不清掉下一位的稱呼 |
| test_member_label_typing.py | test_rehearsal_member_label_survives_refresh_and_follows_the_invitation_result | frontend：稱呼打了小妹，輸入位置在第 1 個字後面 | 沒有 Example：邀請失敗時留著稱呼，成功後清空。屬於「邀請家人」 | 留：等「邀請家人」，邀請失敗時留著稱呼，成功後清空 |
