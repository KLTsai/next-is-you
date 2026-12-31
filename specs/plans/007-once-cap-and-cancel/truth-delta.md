# Truth 改動紀錄：007-once-cap-and-cancel

**對照基準**: `BASE`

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
| ADD | `features/backend/進度通知的次數與取消.feature` → 整份 | 進度通知什麼時候不能重複、不能超過 8 則、不能再送出，共 18 條規則 | 使用者要求反推 `specs/legacy-map.md` 的「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」；依據見 `spec.md` |
| ADD | `features/backend/dsl.md` → `進度通知的次數與取消.feature` 用到的句型 | 定出後端新增的 4 個句型怎麼落地 | 使用者要求反推 `specs/legacy-map.md` 的「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」；依據見 `spec.md` |
| MODIFY | `features/backend/dsl.md` → `系統已檢查看診進度並發出進度通知` | 過時而取消的紀錄也算正常結果 | 使用者要求反推 `specs/legacy-map.md` 的「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」；依據見 `spec.md` |
| MODIFY | `features/backend/dsl.md` → `上一次檢查發出的進度通知，LINE 都沒有回覆是否收到` | 之前已有結果的進度通知不算 | 使用者要求反推 `specs/legacy-map.md` 的「進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知」；依據見 `spec.md` |
