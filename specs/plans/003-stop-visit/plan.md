# 規劃：003-stop-visit

## Source Code (repository root)

```text
src/
├── worker.py                    # POST /api/organizer/visits/{visit_id}/stop、_stop_answer
└── next_is_you/
    ├── send_gate.py             # stop_visit、_send_record_write
    ├── visit_lifecycle.py       # stop、request_stop_during_send、finalize_stops、may_still_send
    ├── scheduler.py             # run_lifecycle
    └── persistence.py           # recover_in_flight_events
frontend/
├── src/
│   ├── main.ts                  # stopRowMarkup、停止的點擊處理、takeVisits、offersStop
│   ├── two-press.ts             # createTwoPress
│   ├── visits-poller.js         # 停止中的自動更新
│   ├── organizer-api.js         # stopVisit
│   └── refusal-texts.js         # END_REASON_TEXTS
└── test/
    └── organizer-api.test.js
tests/
├── test_stop_routes.py
├── test_visit_lifecycle.py
├── test_visit_lifecycle_callers.py
├── test_scheduler_outbox.py
├── test_start_stop_during_interruption.py
├── test_send_record_failed_step.py
├── test_organizer_page.py
└── test_rehearsal.py
```
