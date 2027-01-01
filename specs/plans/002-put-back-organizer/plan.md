# 規劃：002-put-back-organizer

## Source Code (repository root)

```text
src/
├── worker.py                    # GET /api/organizer/recipients、POST /api/organizer/withdrawn-organizers/{key}/put-back
└── next_is_you/
    ├── organizer_recipient.py   # organizer_key、withdrawn_organizer_list、put_back
    ├── recipient_lifecycle.py   # withdrawn_organizers、put_back_organizer、organizer_signed_in
    └── access.py                # 服務負責人的判斷
frontend/
└── src/
    ├── main.ts                  # membersPanel、加回的點擊處理
    ├── own-record.ts            # withdrawnOrganizerRows、putBackButton、ownRecordNotice 的加回按鈕
    ├── organizer-api.js         # putBackOrganizer
    ├── organizer-errors.js      # 失敗時的文字
    └── style.css                # 已移出的列
migrations/
└── 0014_organizer_recipient.sql # withdrawn_organizers
tests/
├── test_organizer_own_record.py
├── test_organizer_own_record_journey.py
└── test_recipient_lifecycle.py
```
