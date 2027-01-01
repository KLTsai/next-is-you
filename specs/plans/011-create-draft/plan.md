# 規劃：011-create-draft

## Source Code (repository root)

```text
src/
├── worker.py                 # POST /api/organizer/visits、_draft_input、_visit_input
└── next_is_you/
    └── persistence.py        # create_organizer_draft、add_recipient
frontend/src/
├── main.ts                   # formMarkup、recipientChoices、readForm、validateForm、送出表單
├── setup-form.js             # setupFormErrors
├── style.css                 # 鍵盤外框
└── organizer-api.js          # createVisit
tests/
├── test_organizer_api.py
├── test_organizer_error_codes.py
├── test_organizer_page.py
└── ../frontend/test/setup-form.test.js
```
