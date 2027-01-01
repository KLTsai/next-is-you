# 規劃：014-refresh-visit-list

## Source Code (repository root)

```text
frontend/src/
├── main.ts                   # pollVisits、repaintInBackground、captureFieldFocus、restoreFieldFocus、endComposition
└── visits-poller.js          # createVisitsPoller
tests/
├── test_background_repaint.py
├── test_organizer_page.py
├── test_visits_polling.py
└── ../frontend/test/visits-poller.test.js
```
