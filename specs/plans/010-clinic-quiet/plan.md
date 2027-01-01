# 規劃：010-clinic-quiet

## Source Code (repository root)

```text
src/next_is_you/
├── clinic_memory.py       # QUIET_AFTER、ClinicMemory.quiet、PageFacts.key
├── ntuh_reader.py         # 判斷沒有變化後不再讀取
├── reminder_decision.py   # ends_visit 是 CLINIC_QUIET
├── visit_lifecycle.py     # clinic_quiet
└── persistence.py         # commit_reminders
tests/
├── test_clinic_memory.py
├── test_clinic_quiet.py
└── fixtures/hospitals/ntuh_captures/   # 眼科 07 診的真實頁面
```
