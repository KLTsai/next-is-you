# 規劃：001-remove-from-recipient-list

## Source Code (repository root)

```text
src/
├── worker.py                    # GET /api/organizer/recipients、POST /api/organizer/recipients/{recipient_id}/withdraw
└── next_is_you/
    ├── send_gate.py             # withdraw_recipient
    ├── recipient_lifecycle.py   # withdraw、erase_settled_withdrawals、organizer_signed_in
    └── persistence.py           # eligible_recipients
frontend/
├── src/
│   ├── main.ts                  # membersPanel、移除的點擊處理、recipientChoices
│   ├── organizer-api.js         # withdrawMember
│   └── organizer-errors.js      # 失敗時的文字
└── test/
    └── organizer-api.test.js
migrations/                      # recipients 連帶刪除追蹤的通知對象與發送紀錄
tests/
├── test_recipient_removal_journeys.py
├── test_recipient_lifecycle.py
├── test_recipient_withdrawal_race.py
├── test_organizer_recipient.py
├── test_line_identity_routes.py
├── test_scheduler_outbox.py
└── test_send_record_failed_step.py
```
