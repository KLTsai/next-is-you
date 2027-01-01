# 規劃：012-correct-draft

## Source Code (repository root)

```text
src/
├── worker.py                 # GET .../correction、PATCH /api/organizer/visits/{visit_id}
└── next_is_you/
    ├── send_gate.py          # update_draft
    ├── persistence.py        # update_draft、correct_clinic
    └── visit_lifecycle.py    # can_correct
frontend/src/
├── main.ts                   # 「修正草稿」、取消修正、送出表單、blockNavigationWithUnsavedChanges
├── setup-form.js             # hasUnsavedChanges
└── organizer-api.js          # getVisitCorrection、updateVisit
tests/
├── test_attention_reasons_repository.py
├── test_clinic_to_be_chosen.py
├── test_organizer_api.py
├── test_organizer_page.py
├── test_visit_lifecycle_callers.py
└── ../frontend/test/setup-form.test.js
```
