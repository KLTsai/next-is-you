# 規劃：009-number-left-list

## Source Code (repository root)

```text
src/next_is_you/
├── reminder_decision.py   # LEFT_LIST_READS、_listed_absent_reads、_left_list、_is_of_this_session
├── reminder_text.py       # 兩種離開名單的文字
├── visit_lifecycle.py     # number_left_list、FINAL_MESSAGE_KINDS、may_still_send
└── persistence.py         # commit_reminders
tests/
├── test_number_left_list.py
├── test_reminder_decision.py
└── test_reminder_kinds.py
```
