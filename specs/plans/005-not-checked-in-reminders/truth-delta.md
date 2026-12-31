# Truth 改動紀錄：005-not-checked-in-reminders

**對照基準**: `30e691f`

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
| ADD | `features/backend/還沒報到的進度通知.feature` → 整份 | 還沒報到的家人什麼時候收到哪一則進度通知，共 29 條規則 | 使用者要求反推 `specs/legacy-map.md` 的「進度通知規則：還沒報到的家人」；依據見 `spec.md` |
| ADD | `features/backend/dsl.md` → `還沒報到的進度通知.feature` 用到的句型 | 定出後端新增的 8 個句型怎麼落地 | 使用者要求反推 `specs/legacy-map.md` 的「進度通知規則：還沒報到的家人」；依據見 `spec.md` |
| MODIFY | `features/backend/dsl.md` → `系統已檢查過看診進度，沒有發出進度通知` | 之前收過別的進度通知時也能用：只看這次檢查 | 使用者要求反推 `specs/legacy-map.md` 的「進度通知規則：還沒報到的家人」；依據見 `spec.md` |
| MODIFY | `features/backend/dsl.md` → `系統已檢查看診進度並發出進度通知` | 檢查後時鐘往後 1 分鐘；沒有發出的種類也有紀錄，不要求每筆都送達 | 使用者要求反推 `specs/legacy-map.md` 的「進度通知規則：還沒報到的家人」；依據見 `spec.md` |
| MODIFY | `features/backend/dsl.md` → `系統檢查看診進度` | 多記下檢查前的 LINE 請求數 | 使用者要求反推 `specs/legacy-map.md` 的「進度通知規則：還沒報到的家人」；依據見 `spec.md` |
