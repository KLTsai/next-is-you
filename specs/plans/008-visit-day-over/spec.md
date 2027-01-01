# 行為依據：自動結束追蹤：看診日期已過

- 基準版本：`0a0adc9`

每條 `Rule` 從哪裡來。有決策紀錄的不用再問；只有測試或程式佐證、可疑，而且會影響使用者的，才問使用者。

`visit_lifecycle.py`、`scheduler.py`、`send_gate.py` 在 `src/next_is_you/`。測試名稱所在的檔案見 `test-mapping.md`。

## 後端

| Rule | 誰決定的 | 哪個測試或程式證實 |
|---|---|---|
| 到了看診日的 23:59，追蹤中的追蹤必須結束 | #251、`docs/END-REASONS.md` | `test_the_day_over_end_starts_at_the_cutoff` |
| 看診日的 23:59 之前，追蹤不能因為日期而結束 | `docs/END-REASONS.md` | `test_the_day_over_end_starts_at_the_cutoff`、`test_taipei_cutoff_blocks_new_request_at_and_after_boundary` |
| 過了看診日才檢查到時，結束時間必須仍是看診日的 23:59 | `docs/END-REASONS.md` | `test_a_day_over_end_found_late_counts_from_the_visit_days_cutoff` |
| 到了看診日的 23:59，不能再向 LINE 送出進度通知 | #169 (服務負責人 2026-11-25：23:59 照舊放棄還沒送出的進度通知)、#361 | `test_every_day_over_call_site_ends_through_the_end_step`、`test_cutoff_rechecked_after_durable_pre_request_work`；結果不明與傳送中斷的兩種**只有程式**：`visit_lifecycle.py` 的 `_end` |
| 看診日期已過時，不能結束草稿 | `docs/END-REASONS.md` (草稿不會結束) | `test_the_day_over_end_leaves_a_visit_that_is_not_active` |
| 設定者已經停止的追蹤，不能改成因為看診日期已過而結束 | ADR 0009 (`stopping` 只由停止完成) | `test_the_day_over_end_leaves_a_visit_that_is_not_active` |
| LINE 通知暫停發送中，看診日期已過的追蹤不能結束 | `docs/END-REASONS.md` | **只有程式**：`send_gate.py` 暫停中不跑結束的步驟 |
| 看診日期在暫停發送中過去時，恢復發送後必須結束追蹤 | `docs/END-REASONS.md` | **只有程式**：`visit_lifecycle.py` 的 `end_day_over_visits` |
