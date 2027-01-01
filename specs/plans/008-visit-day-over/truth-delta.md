# Truth 改動紀錄：008-visit-day-over

**對照基準**: `0a0adc9`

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
| ADD | `features/backend/看診日期已過時結束追蹤.feature` → 整份 | 寫下看診日期已過時後端現在結束追蹤的行為，共 8 條規則 | 使用者要求反推 `specs/legacy-map.md` 的「自動結束追蹤：看診日期已過」；依據見 `spec.md` |
| ADD | `features/backend/dsl.md` → `看診日期已過時結束追蹤.feature` 用到的句型 | 定出結束時間、跨過 23:59 與不再送出進度通知的 6 個句型怎麼落地 | 使用者要求反推 `specs/legacy-map.md` 的「自動結束追蹤：看診日期已過」；依據見 `spec.md` |
| MODIFY | `features/backend/dsl.md` → `現在是看診日的 "{時間}"` | 時間可以寫到秒，登入狀態跟著時鐘重新發給 | 23:59 前後要寫到秒；使用者要求反推 `specs/legacy-map.md` 的「自動結束追蹤：看診日期已過」；依據見 `spec.md` |
| MODIFY | `features/backend/dsl.md` → `系統檢查看診進度` | 多寫回 `檢查前的清單` | 證明追蹤沒有被這次檢查改動；使用者要求反推 `specs/legacy-map.md` 的「自動結束追蹤：看診日期已過」；依據見 `spec.md` |
| MODIFY | `features/backend/dsl.md` → `看診號碼 {看診號碼} 的追蹤已結束，原因是 "{結束原因}"` | 多三種結束原因，並寫出各自的結束時間 | 三份自動結束追蹤的規格都用這一句；使用者要求反推 `specs/legacy-map.md` 的「自動結束追蹤：看診日期已過」；依據見 `spec.md` |
