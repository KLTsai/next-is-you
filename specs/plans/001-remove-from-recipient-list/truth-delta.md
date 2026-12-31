# Truth 改動紀錄：001-remove-from-recipient-list

**對照基準**: `864117d`

## /technical-research

**狀態**: 尚未執行

| 動作 | 部位 | 改動摘要 | 原因 |
|---|---|---|---|

## /integration-plan

**狀態**: 尚未執行

| 動作 | 部位 | 改動摘要 | 原因 |
|---|---|---|---|

## /api-plan

**狀態**: 尚未執行

| 動作 | 部位 | 改動摘要 | 原因 |
|---|---|---|---|

## /data-plan

**狀態**: 尚未執行

| 動作 | 部位 | 改動摘要 | 原因 |
|---|---|---|---|

## /dsl-refine

**狀態**: 有變更

| 動作 | 部位 | 改動摘要 | 原因 |
|---|---|---|---|
| ADD | `features/backend/從通知名單移除.feature` → 整份 | 寫下後端現在移除通知對象的行為，包含移出設定者或家人時服務紀錄不出現 LINE ID | 使用者要求反推 `specs/legacy-map.md` 的「從通知名單移除」；依據見 `spec.md`；服務紀錄兩條是使用者 2026-12-31 的決定 |
| ADD | `features/backend/dsl.md` → `從通知名單移除.feature` 用到的句型 | 定出後端每一句怎麼落地；確認加入被拒絕時用 API 證明 | 使用者要求反推 `specs/legacy-map.md` 的「從通知名單移除」；依據見 `spec.md`；用 API 證明依憲法 `dsl-refine/features.md` Rule 1 |
| MODIFY | `features/backend/dsl.md` → 驗證契約 | 多了刪除資料、LINE 請求兩種查證據的通道，以及準備資料、重讀通知名單與假 LINE 的規則 | 使用者要求反推 `specs/legacy-map.md` 的「從通知名單移除」；依據見 `spec.md` |
| MODIFY | `features/backend/dsl.md` → `"{設定者}" 是已登入的設定者` | 多了不是服務負責人、自己沒有通知對象紀錄，並確認讀得到通知名單 | 使用者要求反推 `specs/legacy-map.md` 的「從通知名單移除」；依據見 `spec.md` |
| ADD | `features/frontend/從通知名單移除.feature` → 整份 | 寫下設定者頁面現在移除通知對象的行為，每種畫面反應一個 Example | 使用者要求反推 `specs/legacy-map.md` 的「從通知名單移除」；依據見 `spec.md`；每種畫面反應一個依憲法 `dsl-refine/features.md` Rule 2 |
| ADD | `features/frontend/dsl.md` → `從通知名單移除.feature` 用到的句型 | 定出前端每一句怎麼落地 | 使用者要求反推 `specs/legacy-map.md` 的「從通知名單移除」；依據見 `spec.md` |
| MODIFY | `features/frontend/dsl.md` → 驗證契約 | 查證據的通道多了通知名單，並寫明等待上限與測試控制入口 | 使用者要求反推 `specs/legacy-map.md` 的「從通知名單移除」；依據見 `spec.md` |
| MODIFY | `features/frontend/dsl.md` → `"{設定者}" 已登入叫號追蹤頁面` | 登入後還要看得見通知名單；情境沒有追蹤時不看卡片 | 使用者要求反推 `specs/legacy-map.md` 的「從通知名單移除」；依據見 `spec.md` |
