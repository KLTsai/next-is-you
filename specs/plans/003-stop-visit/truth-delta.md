# Truth 改動紀錄：003-stop-visit

**對照基準**: `442584a`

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
| MODIFY | `features/backend/停止追蹤.feature` → `Background` | 改用追蹤的表格準備資料，通知對象是媽媽與爸爸兩位 | 使用者要求反推 `specs/legacy-map.md` 的「停止追蹤」；依據見 `spec.md`；有一位正在傳送、另一位還沒送出的情況要兩位才看得出來 |
| MODIFY | `features/backend/停止追蹤.feature` → `Rule: 沒有 LINE 通知正在傳送時，停止後追蹤必須立刻結束` | Example 的標題改成符合新的準備資料，並多檢查停止的答覆 | 使用者要求反推 `specs/legacy-map.md` 的「停止追蹤」；依據見 `spec.md` |
| ADD | `features/backend/停止追蹤.feature` → `Rule: 有 LINE 通知正在傳送時，必須等傳送有結果才結束追蹤` | 新增這條規則與 4 個 Example | 使用者要求反推 `specs/legacy-map.md` 的「停止追蹤」；依據見 `spec.md` |
| ADD | `features/backend/停止追蹤.feature` → `Rule: 停止追蹤後，不能再送出新的 LINE 通知` | 新增這條規則與 5 個 Example | 使用者要求反推 `specs/legacy-map.md` 的「停止追蹤」；依據見 `spec.md` |
| ADD | `features/backend/停止追蹤.feature` → `Rule: 停止一筆追蹤，不能改變其他追蹤` | 新增這條規則與 2 個 Example | 使用者要求反推 `specs/legacy-map.md` 的「停止追蹤」；依據見 `spec.md` |
| ADD | `features/backend/停止追蹤.feature` → `Rule: LINE 通知暫停發送中，必須仍能停止追蹤` | 新增這條規則與 3 個 Example | 使用者要求反推 `specs/legacy-map.md` 的「停止追蹤」；依據見 `spec.md` |
| ADD | `features/backend/停止追蹤.feature` → `Rule: 停止因為 LINE 通知暫停發送而沒有完成時，恢復發送後必須完成` | 新增這條規則與 1 個 Example | 使用者要求反推 `specs/legacy-map.md` 的「停止追蹤」；依據見 `spec.md` |
| ADD | `features/backend/停止追蹤.feature` → `Rule: LINE 通知的傳送還沒有結果前再停止一次，追蹤必須維持停止中` | 新增這條規則與 1 個 Example | 使用者要求反推 `specs/legacy-map.md` 的「停止追蹤」；依據見 `spec.md` |
| ADD | `features/backend/停止追蹤.feature` → `Rule: 已結束的追蹤再停止，不能改變原本的結束原因` | 新增這條規則與 1 個 Example | 使用者要求反推 `specs/legacy-map.md` 的「停止追蹤」；依據見 `spec.md` |
| ADD | `features/backend/停止追蹤.feature` → `Rule: 草稿不能停止` | 新增這條規則與 1 個 Example | 使用者要求反推 `specs/legacy-map.md` 的「停止追蹤」；依據見 `spec.md` |
| ADD | `features/backend/停止追蹤.feature` → `Rule: 已刪除的追蹤不能停止` | 新增這條規則與 1 個 Example | 使用者要求反推 `specs/legacy-map.md` 的「停止追蹤」；依據見 `spec.md` |
| ADD | `features/backend/停止追蹤.feature` → `Rule: 停止的資料只儲存到一半時，追蹤最後仍必須結束` | 新增這條規則與 2 個 Example | 使用者要求反推 `specs/legacy-map.md` 的「停止追蹤」；依據見 `spec.md` |
| ADD | `features/backend/dsl.md` → `停止追蹤.feature` 用到的句型 | 定出後端新增的 13 個句型怎麼落地 | 使用者要求反推 `specs/legacy-map.md` 的「停止追蹤」；依據見 `spec.md` |
| MODIFY | `features/backend/dsl.md` → `"{設定者}" 停止看診號碼 {看診號碼} 的追蹤` | 多記下停止的是哪一筆，以及當時的 LINE 請求數 | 使用者要求反推 `specs/legacy-map.md` 的「停止追蹤」；依據見 `spec.md` |
| MODIFY | `features/backend/dsl.md` → `看診號碼 {看診號碼} 的追蹤已結束，原因是 "{結束原因}"` | 多一種結束原因「看診日期已過」與它的刪除時間；停止的答覆改由另一句檢查 | 使用者要求反推 `specs/legacy-map.md` 的「停止追蹤」；依據見 `spec.md` |
| DELETE | `features/backend/dsl.md` → `看診號碼 {看診號碼} 正在追蹤中，通知對象是 "{通知對象}"` | 改用 `有下列追蹤：` 準備追蹤 | 使用者要求反推 `specs/legacy-map.md` 的「停止追蹤」；依據見 `spec.md`；這個句型沒有 Example 再用到 |
| ADD | `features/frontend/停止追蹤.feature` → `Rule: 還沒按停止追蹤時，必須說明停止後無法恢復` | 新增這條規則與 1 個 Example | 使用者要求反推 `specs/legacy-map.md` 的「停止追蹤」；依據見 `spec.md` |
| ADD | `features/frontend/停止追蹤.feature` → `Rule: 停止追蹤前，必須先向設定者確認` | 新增這條規則與 1 個 Example | 使用者要求反推 `specs/legacy-map.md` 的「停止追蹤」；依據見 `spec.md` |
| ADD | `features/frontend/停止追蹤.feature` → `Rule: 連按兩下停止追蹤，不能算是確認` | 新增這條規則與 1 個 Example | 使用者要求反推 `specs/legacy-map.md` 的「停止追蹤」；依據見 `spec.md` |
| ADD | `features/frontend/停止追蹤.feature` → `Rule: 還在詢問時直接按 Enter，不能停止追蹤` | 新增這條規則與 1 個 Example | 使用者要求反推 `specs/legacy-map.md` 的「停止追蹤」；依據見 `spec.md` |
| ADD | `features/frontend/停止追蹤.feature` → `Rule: 放棄停止後，追蹤必須繼續` | 新增這條規則與 1 個 Example | 使用者要求反推 `specs/legacy-map.md` 的「停止追蹤」；依據見 `spec.md` |
| ADD | `features/frontend/停止追蹤.feature` → `Rule: 還在詢問時更新資料，必須繼續詢問` | 新增這條規則與 1 個 Example | 使用者要求反推 `specs/legacy-map.md` 的「停止追蹤」；依據見 `spec.md` |
| ADD | `features/frontend/停止追蹤.feature` → `Rule: 還在詢問時追蹤就結束了，不能再確定停止` | 新增這條規則與 1 個 Example | 使用者要求反推 `specs/legacy-map.md` 的「停止追蹤」；依據見 `spec.md` |
| MODIFY | `features/frontend/停止追蹤.feature` → `Rule: 停止後，必須顯示這筆追蹤真正的結束原因` | 多一個看診日期已過的 Example，並檢查頁面上方的結果 | 使用者要求反推 `specs/legacy-map.md` 的「停止追蹤」；依據見 `spec.md` |
| ADD | `features/frontend/停止追蹤.feature` → `Rule: 停止還沒有結果前，必須顯示正在處理` | 新增這條規則與 1 個 Example | 使用者要求反推 `specs/legacy-map.md` 的「停止追蹤」；依據見 `spec.md` |
| ADD | `features/frontend/停止追蹤.feature` → `Rule: 停止還沒有結果前，不能再次送出停止` | 新增這條規則與 1 個 Example | 使用者要求反推 `specs/legacy-map.md` 的「停止追蹤」；依據見 `spec.md` |
| ADD | `features/frontend/停止追蹤.feature` → `Rule: 停止要等 LINE 通知傳送完時，必須顯示停止中` | 新增這條規則與 1 個 Example | 使用者要求反推 `specs/legacy-map.md` 的「停止追蹤」；依據見 `spec.md` |
| ADD | `features/frontend/停止追蹤.feature` → `Rule: 停止完成後，不必重新整理頁面就必須看到追蹤已結束` | 新增這條規則與 1 個 Example | 使用者要求反推 `specs/legacy-map.md` 的「停止追蹤」；依據見 `spec.md` |
| ADD | `features/frontend/停止追蹤.feature` → `Rule: 停止失敗時，必須提示沒有完成` | 新增這條規則與 1 個 Example | 使用者要求反推 `specs/legacy-map.md` 的「停止追蹤」；依據見 `spec.md` |
| ADD | `features/frontend/停止追蹤.feature` → `Rule: 停止失敗後，必須能再停止一次` | 新增這條規則與 1 個 Example | 使用者要求反推 `specs/legacy-map.md` 的「停止追蹤」；依據見 `spec.md` |
| ADD | `features/frontend/停止追蹤.feature` → `Rule: 要停止的追蹤已經刪除時，必須說明找不到這筆追蹤` | 新增這條規則與 1 個 Example | 使用者要求反推 `specs/legacy-map.md` 的「停止追蹤」；依據見 `spec.md` |
| ADD | `features/frontend/dsl.md` → `停止追蹤.feature` 用到的句型 | 定出前端新增的 23 個句型怎麼落地 | 使用者要求反推 `specs/legacy-map.md` 的「停止追蹤」；依據見 `spec.md` |
| MODIFY | `features/frontend/dsl.md` → `"{設定者}" 已要求停止看診號碼 {看診號碼} 的追蹤` | 停止失敗過一次的情境也用得到：送出停止的次數改成和點擊前相同 | 使用者要求反推 `specs/legacy-map.md` 的「停止追蹤」；依據見 `spec.md` |
