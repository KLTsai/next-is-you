# 規劃：013-view-visit-list

## Source Code (repository root)

```text
src/
├── worker.py                 # GET /api/organizer/visits
└── next_is_you/
    ├── visit_view.py         # organizer_visit_view
    ├── persistence.py        # organizer_visits
    ├── progress_links.py     # progress_link
    └── visit_lifecycle.py    # offered_actions
frontend/
├── index.html                # 頁尾的說明
└── src/
    ├── main.ts               # renderDashboard、visitCard、endedCard、endedSectionMarkup、loadDashboard
    ├── dashboard-projection.js   # projectDashboardVisits
    ├── visit-state.js        # 來源狀態、結束原因與清除時間的文字
    ├── source-link.js        # sourceLinkMarkup
    ├── organizer-api.js      # listVisits
    └── style.css             # 卡片標題、通知對象與寬度
tests/
├── test_visit_view.py
├── test_organizer_api.py
├── test_organizer_page.py
└── ../frontend/test/visit-state.test.js
```
