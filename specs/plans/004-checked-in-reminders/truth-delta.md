# Truth 改動紀錄：004-checked-in-reminders

**對照基準**: `df96646`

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
| ADD | `features/backend/已報到的進度通知.feature` → 整份 | 已報到的家人什麼時候收到哪一則進度通知，共 26 條規則 | 使用者要求反推 `specs/legacy-map.md` 的「進度通知規則：已報到的家人」；依據見 `spec.md` |
| ADD | `features/backend/dsl.md` → `已報到的進度通知.feature` 用到的句型 | 定出後端新增的 17 個句型怎麼落地 | 使用者要求反推 `specs/legacy-map.md` 的「進度通知規則：已報到的家人」；依據見 `spec.md` |
| MODIFY | `features/backend/dsl.md` → `院方頁面顯示 {看診號碼} 號已報到，前面還有 {人數} 人` | 改成直接給讀取結果，後面的句型可以再改其中一項；讀到的進度不變 | 使用者要求反推 `specs/legacy-map.md` 的「進度通知規則：已報到的家人」；依據見 `spec.md` |
| MODIFY | `features/backend/dsl.md` → `系統檢查看診進度` | 多記下這次檢查讀了幾次院方頁面 | 使用者要求反推 `specs/legacy-map.md` 的「進度通知規則：已報到的家人」；依據見 `spec.md` |
| MODIFY | `features/frontend/dsl.md` → 驗證契約的「追蹤的卡片」 | 寫明用 `追蹤編號` 認出卡片與追蹤；測試原本就這樣做，行為不變 | 使用者要求評估「停止追蹤」；評估發現 `追蹤編號` 寫回後沒有任何地方說明怎麼用 |
