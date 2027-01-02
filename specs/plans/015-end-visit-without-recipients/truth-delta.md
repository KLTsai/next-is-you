# Truth 改動紀錄：015-end-visit-without-recipients

**對照基準**: `a22ee04`

## /technical-research

**狀態**: 無變更 - 這次的需求用現有的技術都做得到

| 動作 | 部位 | 改動摘要 | 原因 |
|---|---|---|---|

## /integration-plan

**狀態**: 不需執行 - 呼叫 LINE 與醫院網站的方式都沒有改變

| 動作 | 部位 | 改動摘要 | 原因 |
|---|---|---|---|

## /api-plan

**狀態**: 有變更

| 動作 | 部位 | 改動摘要 | 原因 |
|---|---|---|---|
| MODIFY | `contracts/openapi.yaml` → `POST /api/organizer/recipients/{recipient_id}/withdraw` | 多了確認過的追蹤；會結束的追蹤沒有全部確認過時拒絕並列出，確認過就一起移除與結束；設定者不能移除；完成時改回覆結束了哪些追蹤 | FR-001、FR-003、FR-007、FR-010 到 FR-012、FR-014、FR-016、FR-017、FR-020、NFR-001，以及 R1 到 R4 |
| MODIFY | `contracts/openapi.yaml` → `DELETE /api/organizer/visits/{visit_id}/recipients/{recipient_id}` | 追蹤中從至少留一位，改成至少留一位收得到 LINE 通知的人；停止中從可以移除改成一律馬上拒絕；拒絕原因分得出來 | FR-029、FR-031、R4，以及驗收流程「停止中的追蹤不能再改通知對象」的 `Rule` |
| MODIFY | `contracts/openapi.yaml` → `parameters.RecipientId` | 不存在時的說明從回 204，改成算完成 | 使用它的兩個移除操作，成功時的狀態碼已經不同 |
| MODIFY | `contracts/openapi.yaml` → `GET /api/organizer/recipients` | 每一位多了能不能移出通知名單；寫明設定者帳號包含現在不能登入的舊帳號 | FR-019、FR-020、R3 |
| MODIFY | `contracts/openapi.yaml` → `GET /api/organizer/visits` | 多了移除後沒有人收得到通知的結束原因；每位通知對象能不能移除，改成看移除後還有沒有人收得到，停止中都不能；寫明設定者帳號包含現在不能登入的舊帳號 | FR-004、FR-020、FR-030、FR-031、R3、R4 |
| DELETE | `contracts/openapi.yaml` → `POST /api/recipient/withdraw` | 登入的人不能再自己退出通知名單 | FR-028，以及使用者的回答：這次就刪掉 |
| MODIFY | `contracts/openapi.yaml` → `GET /auth/line/callback` | 拒絕邀請的說明從已退出者，改成已移出通知名單的人；行為不變 | FR-028：沒有自己退出的功能 |
| MODIFY | `contracts/openapi.yaml` → `POST /__niy006_test/{operation}` | `remove` 分得出新的兩種拒絕；`withdraw` 在需要確認時不移除；排程結果的說明從已退出改成已移出 | FR-010、FR-028、FR-029、FR-031：它直接回傳同一套移除的結果 |
| MODIFY | `contracts/openapi.yaml` → `info` | 錯誤格式的例外只剩確認加入的操作；拿掉基準 commit | FR-028；合約的內容已經和那個 commit 不同 |

## /data-plan

**狀態**: 有變更

| 動作 | 部位 | 改動摘要 | 原因 |
|---|---|---|---|
| MODIFY | `data/data-model.dbml` → `Enum end_reason` | `recipients_removed` 從沒有程式寫入，改成移除後沒有人收得到 LINE 通知時寫入 | FR-004、R1 |
| MODIFY | `data/data-model.dbml` → `Enum cancel_cause` | `recipients_removed` 從沒有程式寫入，改成追蹤因此結束、取消未送出的訊息時寫入 | FR-005、R1：結束後不再發出新的 LINE 通知 |
| MODIFY | `data/data-model.dbml` → `Table visits` | 追蹤中的追蹤會因移除後沒有人收得到通知而直接結束；寫明停止中的結束原因不變，以及沒有通知對象的草稿會保留 | FR-003、FR-009、FR-023、FR-025、FR-026、FR-027 |
| MODIFY | `data/data-model.dbml` → `Table visit_recipients` | 從單筆追蹤移除時，從至少留一位改成至少留一位收得到通知的人；停止中不能再移除 | FR-029、FR-031；移出通知名單的部分依 FR-003 |
| MODIFY | `data/data-model.dbml` → `Table recipients` | 不能再自己退出，現在的設定者不能移除；移除、刪除資料與結束追蹤改成一起完成，有訊息正在送出時先等結果；`is_organizer` 不代表現在是設定者 | FR-003、FR-007、FR-012、FR-013、FR-014、FR-017、FR-020、FR-028、FR-032、R1、R3 |
| MODIFY | `data/data-model.dbml` → `Table withdrawn_organizers` | 從設定者退出時建立，改成不再建立，只剩以前留下的紀錄；放回的做法不變 | FR-017、FR-020、FR-022、FR-028、FR-032、R3 |

## /dsl-refine

**狀態**: 有變更

| 動作 | 部位 | 改動摘要 | 原因 |
|---|---|---|---|
| ADD | `features/backend/修正草稿.feature` → `Rule: 沒有通知對象的草稿，必須可以重新選擇通知對象` | 修正草稿時改選其他家人 | FR-026 |
| ADD | `features/backend/修正草稿.feature` → `Rule: 修正後和沒有通知對象的草稿相同時，不能儲存` | 沒有通知對象的草稿也算重複 | FR-027 |
| ADD | `features/backend/修正草稿.feature` → `Rule: 設定者必須可以取消選擇自己，並留在通知名單上` | 不選自己不會離開名單 | FR-021 |
| ADD | `features/backend/已報到的進度通知.feature` → `Rule: 不是這筆追蹤的通知對象，就算在通知名單上也不能收到進度通知` | 沒選自己的設定者不會收到 | 驗收流程「設定者不能移出通知名單，不想收某一筆的通知時，必須能不選自己」的 `Rule` |
| ADD | `features/backend/建立草稿.feature` → `Rule: 設定者必須可以不把自己選為通知對象` | 建立草稿時可以只選家人 | FR-021 |
| ADD | `features/backend/建立草稿.feature` → `Rule: 和沒有通知對象的草稿相同時，不能再建立一筆` | 拒絕並指出原本那一筆 | FR-027 |
| DELETE | `features/backend/從通知名單移除.feature` → `Rule: 設定者必須能把自己移出通知名單` | 設定者不能再移除自己 | FR-017 |
| DELETE | `features/backend/從通知名單移除.feature` → `Rule: 設定者必須能把其他設定者移出通知名單` | 設定者不能再移除其他設定者 | FR-017 |
| MODIFY | `features/backend/從通知名單移除.feature` → `Rule: 移除後，必須從每一筆追蹤的通知對象中拿掉這個人` | 拿掉移除小美自己的 `Example` | FR-017 |
| MODIFY | `features/backend/從通知名單移除.feature` → `Rule: LINE 通知送出中移除時，必須等這次送出有結果才完成移除` | 通知正在送給爸爸，移除的是媽媽；會讓追蹤結束的情況改由 `移除並結束追蹤.feature` 驗證 | FR-001、FR-007 |
| MODIFY | `features/backend/從通知名單移除.feature` → `Rule: 移除時必須刪除這個人的發送紀錄` | 拿掉移除小美自己的 `Example` | FR-017 |
| ADD | `features/backend/從通知名單移除.feature` → `Rule: 現在能用設定者身分登入的人不能移出通知名單` | 不分自己、其他設定者或收不收得到通知都拒絕，名單與追蹤不變 | FR-017、FR-018 |
| ADD | `features/backend/從通知名單移除.feature` → `Rule: 已經不能用設定者身分登入的舊帳號必須可以移除` | 舊帳號和家人一樣移除 | FR-020 |
| ADD | `features/backend/從通知名單移除.feature` → `Rule: 只有現在能用設定者身分登入的人，不能列為可以移除` | 名單寫出每一位能不能移除 | FR-019，以及 `/api-plan` 的 `GET /api/organizer/recipients` |
| ADD | `features/backend/從通知名單移除.feature` → `Rule: 收不到 LINE 通知的人不能列在通知名單` | 收不到通知的設定者不列出 | `ui-ux.md` 通知名單「列出每一位」 |
| ADD | `features/backend/從通知名單移除.feature` → `Rule: 不是設定者的人不能把別人移出通知名單` | 家人要移除別人時拒絕 | FR-028 |
| ADD | `features/backend/從通知名單移除.feature` → `Rule: 確認的內容格式錯誤時，不能移除` | 看不懂的確認內容不會造成移除 | `/api-plan` 的 `POST /api/organizer/recipients/{recipient_id}/withdraw` |
| ADD | `features/backend/從通知名單移除.feature` → `Rule: 登入的人不能自己退出通知名單` | 家人與設定者都沒有自己退出的功能 | FR-028 |
| MODIFY | `features/backend/從通知名單移除.feature` → `Rule: 移除時必須刪除這個人的 LINE ID` | 原本叫「移除家人時必須刪除他的 LINE ID」，舊帳號也要刪除 | FR-032 |
| MODIFY | `features/backend/從通知名單移除.feature` → `Rule: 拒絕移除設定者時，服務紀錄不能出現任何人的 LINE ID` | 原本叫「移出設定者時，服務紀錄不能出現任何人的 LINE ID」，改成驗證被拒絕的時候 | FR-017、NFR-001 |
| MODIFY | `features/backend/從通知名單移除.feature` → `Rule: 以前被移出通知名單的設定者，不能因為重新登入而回到名單` | 原本叫「被移出通知名單的設定者，不能因為重新登入而回到名單」，只剩以前留下的移出紀錄 | FR-017、FR-022，以及 `/data-plan` 的 `Table withdrawn_organizers` |
| ADD | `features/backend/從通知名單移除.feature` → `Rule: 舊帳號被移除後又成為設定者，登入後必須回到通知名單` | 不需要服務負責人先放回 | US2 驗收情境 7、FR-032 |
| MODIFY | `features/backend/放回被移除的設定者.feature` → `Rule: 服務負責人必須看得到每一位可以放回的設定者` | 移出的設定者改用以前留下的移出紀錄準備 | FR-017、FR-022 |
| MODIFY | `features/backend/放回被移除的設定者.feature` → `Rule: 不是服務負責人的設定者不能看到可以放回的設定者` | 移出的設定者改用以前留下的移出紀錄準備 | FR-017、FR-022 |
| MODIFY | `features/backend/放回被移除的設定者.feature` → `Rule: 已經不在設定者名單上的人，不能列為可以放回` | 移出的設定者改用以前留下的移出紀錄準備 | FR-017、FR-022 |
| MODIFY | `features/backend/放回被移除的設定者.feature` → `Rule: 可以放回的清單不能帶任何人的 LINE ID` | 移出的設定者改用以前留下的移出紀錄準備 | FR-017、FR-022 |
| MODIFY | `features/backend/放回被移除的設定者.feature` → `Rule: 服務負責人必須能放回自己` | 移出的設定者改用以前留下的移出紀錄準備 | FR-017、FR-022 |
| MODIFY | `features/backend/放回被移除的設定者.feature` → `Rule: 服務負責人必須能放回其他設定者` | 移出的設定者改用以前留下的移出紀錄準備 | FR-017、FR-022 |
| MODIFY | `features/backend/放回被移除的設定者.feature` → `Rule: 只有服務負責人能放回移出的設定者` | 移出的設定者改用以前留下的移出紀錄準備 | FR-017、FR-022 |
| MODIFY | `features/backend/放回被移除的設定者.feature` → `Rule: 放回一位設定者時，其他移出的設定者必須維持移出` | 移出的設定者改用以前留下的移出紀錄準備 | FR-017、FR-022 |
| MODIFY | `features/backend/放回被移除的設定者.feature` → `Rule: 放回後，設定者重新登入前不能回到通知名單` | 移出的設定者改用以前留下的移出紀錄準備 | FR-017、FR-022 |
| MODIFY | `features/backend/放回被移除的設定者.feature` → `Rule: 放回的設定者以官方帳號好友的身分重新登入後，必須回到通知名單` | 移出的設定者改用以前留下的移出紀錄準備；放回後不能移除 | US2 驗收情境 6、FR-019 |
| MODIFY | `features/backend/放回被移除的設定者.feature` → `Rule: 放回的設定者不能自動回到移出前的追蹤` | 移出的設定者改用以前留下的移出紀錄準備 | FR-017、FR-022 |
| MODIFY | `features/backend/放回被移除的設定者.feature` → `Rule: 放回不在可以放回清單上的對象，必須回覆完成` | 移出的設定者改用以前留下的移出紀錄準備 | FR-017、FR-022 |
| MODIFY | `features/backend/放回被移除的設定者.feature` → `Rule: LINE 通知暫停發送中，放回必須照常生效` | 移出的設定者改用以前留下的移出紀錄準備 | FR-017、FR-022 |
| MODIFY | `features/backend/放回被移除的設定者.feature` → `Rule: 放回沒有完成時，必須仍列為可以放回` | 移出的設定者改用以前留下的移出紀錄準備 | FR-017、FR-022 |
| MODIFY | `features/backend/放回被移除的設定者.feature` → `Rule: 放回設定者時，服務紀錄不能寫出任何人的 LINE ID` | 移出的設定者改用以前留下的移出紀錄準備 | FR-017、FR-022 |
| ADD | `features/backend/移除並結束追蹤.feature` → 整份 | 先確認、直接結束、沒確認過的不結束、送出中先等，以及兩者一起完成或都不發生 | FR-001、FR-003 到 FR-014、FR-016、NFR-001 |
| ADD | `features/backend/移除單筆追蹤的通知對象.feature` → 整份 | 至少留一位收得到通知的人，停止中與已結束不能移除，並寫出每一位能不能移除 | FR-029 到 FR-031 |
| ADD | `features/backend/開始追蹤.feature` → 整份 | 沒有通知對象的草稿不能開始，因移除而結束的追蹤不佔名額 | FR-006、FR-025 |
| MODIFY | `features/backend/dsl.md` → Given `"{通知對象}" 已被移出通知名單` | 只用於家人與舊帳號 | FR-017 |
| MODIFY | `features/backend/dsl.md` → Given `"{設定者}" 已不在設定者名單上` | 也用於還在通知名單上的舊帳號 | FR-020 |
| MODIFY | `features/backend/dsl.md` → When `"{設定者}" 把 "{通知對象}" 移出通知名單` | 不帶確認過的追蹤，也能由家人送出來驗證權限 | FR-001、FR-028 |
| MODIFY | `features/backend/dsl.md` → When `"{設定者}" 在這次送出有結果前把 "{通知對象}" 移出通知名單` | 放行前多讀一次名單與追蹤 | FR-007 |
| MODIFY | `features/backend/dsl.md` → Then `移除被回覆完成` | 成功時沒有任何追蹤因此結束 | `/api-plan` 的 `POST /api/organizer/recipients/{recipient_id}/withdraw` |
| MODIFY | `features/backend/dsl.md` → Then `追蹤的狀態與通知對象是：` | 通知對象可以是設定者 | FR-017、FR-029 |
| MODIFY | `features/backend/dsl.md` → Then `移除等到這次送出有結果後才完成` | 也證明放行前名單與追蹤都沒有改變 | FR-007 |
| MODIFY | `features/backend/dsl.md` → Then `"{通知對象}" 的 LINE ID 已經刪除` | 舊帳號也適用 | FR-032 |
| MODIFY | `features/backend/dsl.md` → Then `移除沒有完成` | 追蹤的狀態也不能改變 | FR-012 |
| MODIFY | `features/backend/dsl.md` → Then `服務紀錄沒有任何人的 LINE ID` | 拒絕移除設定者時也適用，答覆也不能有 LINE ID | NFR-001 |
| MODIFY | `features/backend/dsl.md` → Then `看診號碼 {看診號碼} 的追蹤已結束，原因是 "{結束原因}"` | 多了移除後沒有人收得到通知 | FR-004 |
| ADD | `features/backend/dsl.md` → `從通知名單移除.feature` 用的句型 | Given `設定者 "{設定者}" 以前已被移出通知名單`、Given `"{設定者}" 現在收不到 LINE 通知`、Given `"{設定者}" 又回到設定者名單上`、When `"{設定者}" 帶著格式錯誤的確認內容，把 "{通知對象}" 移出通知名單`、When `"{登入的人}" 要求自己退出通知名單`、When `"{設定者}" 查看通知名單`、Then `"{設定者}" 的移除被拒絕，原因是 "{原因}"`、Then `可以移出通知名單的人剛好是 "{名單}"`、Then `"{登入的人}" 沒有自己退出通知名單的功能可以用` | `從通知名單移除.feature` 這次新增或修改的 `Rule` 需要 |
| ADD | `features/backend/dsl.md` → `移除並結束追蹤.feature` 用的句型 | Given `"{設定者}" 確認結束看診號碼 {看診號碼} 後，已把 "{通知對象}" 移出通知名單`、When `"{設定者}" 確認結束看診號碼 {看診號碼} 後，把 "{通知對象}" 移出通知名單`、When `"{設定者}" 在這次送出有結果前，確認結束看診號碼 {看診號碼} 並把 "{通知對象}" 移出通知名單`、When `"{設定者}" 在這次送出有結果前，先後把 "{先移除的人}" 與 "{後移除的人}" 移出通知名單`、When `"{設定者}" 確認結束看診號碼 {看診號碼} 並移除 "{通知對象}" 的同時，本人按確認加入`、Then `移除被回覆完成，因此結束的追蹤是看診號碼 {看診號碼}`、Then `"{設定者}" 被要求先確認，移除會結束下列追蹤：`、Then `不必等這次送出有結果就得到答覆` | `移除並結束追蹤.feature` 這次新增或修改的 `Rule` 需要 |
| ADD | `features/backend/dsl.md` → `移除單筆追蹤的通知對象.feature` 用的句型 | When `"{設定者}" 從看診號碼 {看診號碼} 的追蹤移除 "{通知對象}"`、When `"{設定者}" 在這次送出有結果前，從看診號碼 {看診號碼} 的追蹤移除 "{通知對象}"`、When `"{設定者}" 在這次送出有結果前，先後從同一筆追蹤移除 "{先移除的人}" 與 "{後移除的人}"`、Then `通知對象的移除被回覆完成`、Then `"{設定者}" 從追蹤移除通知對象被拒絕，原因是 "{原因}"`、Then `只有 "{通知對象}" 的移除被拒絕，原因是沒有其他人收得到 LINE 通知`、Then `看診號碼 {看診號碼} 可以移除的通知對象剛好是 "{通知對象}"` | `移除單筆追蹤的通知對象.feature` 這次新增或修改的 `Rule` 需要 |
| ADD | `features/backend/dsl.md` → `開始追蹤.feature` 用的句型 | When `"{設定者}" 開始看診號碼 {看診號碼} 的追蹤`、Then `"{設定者}" 的開始被拒絕，原因是 "{原因}"` | `開始追蹤.feature` 這次新增或修改的 `Rule` 需要 |
| ADD | `features/backend/dsl.md` → `建立草稿.feature` 用的句型 | Then `"{設定者}" 的建立被拒絕，因為和看診號碼 {看診號碼} 重複` | `建立草稿.feature` 這次新增或修改的 `Rule` 需要 |
| ADD | `features/backend/dsl.md` → `修正草稿.feature` 用的句型 | Then `"{設定者}" 的修正被拒絕，因為和看診號碼 {看診號碼} 重複` | `修正草稿.feature` 這次新增或修改的 `Rule` 需要 |
| MODIFY | `features/frontend/修正草稿.feature` → `Rule: 修正儲存完成後，草稿的卡片必須顯示新的內容` | 多了沒有通知對象的草稿改選爸爸 | FR-026 |
| ADD | `features/frontend/建立草稿.feature` → `Rule: 已經有相同的追蹤時，必須說明重複並能前往那一筆` | 和沒有通知對象的草稿重複時，連到原本那一筆 | FR-027 |
| MODIFY | `features/frontend/從通知名單移除.feature` → `Rule: 移除失敗時，必須提示沒有完成` | 寫出兩種失敗各自的完整文字 | FR-012，以及 `ui-ux.md` 通知名單「移除沒有完成」 |
| MODIFY | `features/frontend/從通知名單移除.feature` → `Rule: 只有現在能用設定者身分登入的人，不能有移除的按鈕` | 原本叫「通知名單上的每一位都必須可以移除」，現在的設定者沒有按鈕，舊帳號有 | FR-019、FR-020 |
| ADD | `features/frontend/從通知名單移除.feature` → `Rule: 沒有移除的那一列，必須和其他列一樣高` | 設定者那一列沒有按鈕，高度不變 | `ui-ux.md` 通知名單的條列 |
| ADD | `features/frontend/從通知名單移除.feature` → `Rule: 通知名單上沒有人時，必須說明目前沒有人` | 名單空了寫出目前沒有人 | `ui-ux.md` 通知名單「沒有資料」 |
| MODIFY | `features/frontend/從通知名單移除.feature` → `Rule: 移除後沒有追蹤會因此結束時，按下移除不能再詢問` | 原本叫「通知對象不是任何追蹤中追蹤的唯一通知對象時，按下移除不能再詢問」，改看移除後還有沒有人收得到通知 | FR-008 |
| ADD | `features/frontend/從通知名單移除.feature` → `Rule: 移除完成後，鍵盤必須回到通知名單的標題` | 完成後的鍵盤位置 | `ui-ux.md` 通知名單的條列 |
| ADD | `features/frontend/從通知名單移除.feature` → `Rule: 等待移除時已經移到別處，鍵盤停留的位置不能改變` | 不打斷正在做的事 | `ui-ux.md` 通知名單的條列 |
| ADD | `features/frontend/從通知名單移除.feature` → `Rule: 移除失敗後，鍵盤必須回到這個人的移除` | 失敗後可以接著再按 | `ui-ux.md` 通知名單的條列 |
| ADD | `features/frontend/從通知名單移除.feature` → `Rule: 要移除的人現在能用設定者身分登入時，必須說明設定者不能移除` | 頁面還沒更新時說明原因，並更新名單 | FR-018 |
| ADD | `features/frontend/放回被移除的設定者.feature` → `Rule: 通知名單上沒有人時，仍必須列出已移出的設定者` | 名單空了仍能加回 | FR-022，以及 `ui-ux.md` 通知名單「沒有資料」 |
| MODIFY | `features/frontend/查看追蹤清單.feature` → `Rule: 已結束的卡片必須說明結束的原因，不能再有狀態標示與按鈕` | 多了移除後沒有人收得到通知的原因 | FR-004 |
| ADD | `features/frontend/查看追蹤清單.feature` → `Rule: 沒有通知對象的草稿，卡片必須說明要修正草稿選擇家人` | 草稿卡片寫出下一步 | FR-024 |
| ADD | `features/frontend/查看追蹤清單.feature` → `Rule: 沒有通知對象的草稿，不能按檢查並開始` | 按鈕停用 | FR-025 |
| ADD | `features/frontend/查看追蹤清單.feature` → `Rule: 不是草稿的卡片沒有通知對象時，必須說明沒有通知對象` | 改掉「沒有選取通知對象」的寫法 | `ui-ux.md` 追蹤卡片的條列 |
| ADD | `features/frontend/查看追蹤清單.feature` → `Rule: 資料還沒讀完時，必須顯示連線檢查中` | 剛打開頁面的畫面 | `ui-ux.md` 通知名單「載入中」 |
| ADD | `features/frontend/移除並結束追蹤.feature` → 整份 | 在那一列確認、取消、處理中、重新確認與完成，以及鍵盤與連按 | FR-001、FR-002、FR-004、FR-007、FR-010 到 FR-012、FR-015，以及 `ui-ux.md` 通知名單 |
| ADD | `features/frontend/移除單筆追蹤的通知對象.feature` → 整份 | 卡片上誰能移除、不能移除的說明，以及沒更新的卡片被拒絕 | FR-029 到 FR-031 |
| MODIFY | `features/frontend/dsl.md` → Given `服務還沒回覆移除結果` | 移除要求從 0 開始算 | FR-002：詢問前已經送過一次 |
| MODIFY | `features/frontend/dsl.md` → Given `"{通知對象}" 已在另一個分頁被移出通知名單` | 需要確認時一起確認 | FR-001 |
| MODIFY | `features/frontend/dsl.md` → Given `設定者 "{設定者}" 自己已被移出通知名單` | 直接準備以前留下的移出紀錄 | FR-017、FR-022 |
| MODIFY | `features/frontend/dsl.md` → Given `其他設定者 "{設定者}" 已被移出通知名單` | 直接準備以前留下的移出紀錄 | FR-017、FR-022 |
| MODIFY | `features/frontend/dsl.md` → Given `有下列追蹤：` | 通知對象可以是設定者或沒有人，也能分次準備 | FR-024、FR-029 |
| MODIFY | `features/frontend/dsl.md` → Given `有一筆已結束的追蹤，看診號碼是 {看診號碼}，原因是 "{原因}"` | 多了移除後沒有人收得到通知 | FR-004 |
| MODIFY | `features/frontend/dsl.md` → When `"{設定者}" 按下 "{通知對象}" 的移除` | 移除要求從這次按下開始算 | FR-015 |
| MODIFY | `features/frontend/dsl.md` → Then `"{設定者}" 看到已從通知名單移除` | 不能說追蹤也已結束 | FR-011 |
| MODIFY | `features/frontend/dsl.md` → Then `"{設定者}" 看到移除沒有完成，說明是 "{說明}"` | 原本叫「看到移除沒有完成的警示」，改成比對完整文字 | FR-012，以及 `ui-ux.md` 通知名單「移除沒有完成」 |
| ADD | `features/frontend/dsl.md` → `從通知名單移除.feature` 用的句型 | Given `設定者 "{設定者}" 的舊帳號也在通知名單上`、Given `"{通知對象}" 已變成可以用設定者身分登入，頁面還沒更新`、Given `"{設定者}" 已按下 "{通知對象}" 的移除，服務還沒回覆，鍵盤移到了 "{欄位}"`、When `服務回覆移除的結果`、Then `通知名單剛好列出下列通知對象，並標出可不可以移除：`、Then `通知名單的每一列都一樣高`、Then `通知名單說明目前沒有人`、Then `鍵盤停在 "{區塊}" 的標題`、Then `鍵盤停在 "{通知對象}" 的移除按鈕`、Then `鍵盤仍停在 "{欄位}"`、Then `"{設定者}" 看到設定者不能從通知名單移除` | `從通知名單移除.feature` 這次新增或修改的 `Rule` 需要 |
| ADD | `features/frontend/dsl.md` → `移除並結束追蹤.feature` 用的句型 | Given `設定者 "{設定者}" 已收不到 LINE 通知，頁面還沒更新`、Given `"{設定者}" 已被詢問是否移除 "{通知對象}" 並結束追蹤`、Given `只通知 "{通知對象}" 的看診號碼 {看診號碼} 已在另一個分頁開始追蹤`、Given `"{設定者}" 確認移除 "{通知對象}" 時，會結束的追蹤已變成看診號碼 {看診號碼}，並已被要求重新確認`、When `"{設定者}" 確定移除 "{通知對象}" 並結束追蹤`、When `"{設定者}" 放棄移除 "{通知對象}"`、When `"{設定者}" 連按兩下移除 "{通知對象}"`、When `"{設定者}" 在 "{通知對象}" 的移除按住 Enter 鍵`、Then `鍵盤停在 "{通知對象}" 確認裡的取消`、Then `"{設定者}" 看到已從通知名單移除，追蹤也已結束`、Then `"{設定者}" 被詢問是否移除 "{通知對象}" 並結束下列追蹤：`、Then `"{設定者}" 被要求重新確認是否移除 "{通知對象}" 並結束下列追蹤：`、Then `"{設定者}" 看到正在移除 "{通知對象}" 並結束追蹤`、Then `通知名單沒有在詢問是否移除任何人`、Then `確認移除的說明與按鈕依畫面寬度排列` | `移除並結束追蹤.feature` 這次新增或修改的 `Rule` 需要 |
| ADD | `features/frontend/dsl.md` → `移除單筆追蹤的通知對象.feature` 用的句型 | Given `看診號碼 {看診號碼} 已在另一個分頁變成停止中，頁面還沒更新`、When `"{設定者}" 從看診號碼 {看診號碼} 的卡片移除 "{通知對象}"`、Then `看診號碼 {看診號碼} 的卡片上，可以移除的通知對象剛好是 "{通知對象}"`、Then `看診號碼 {看診號碼} 的卡片說明至少保留一位收得到 LINE 通知的人`、Then `"{設定者}" 看到不能從追蹤移除，說明是 "{說明}"` | `移除單筆追蹤的通知對象.feature` 這次新增或修改的 `Rule` 需要 |
| ADD | `features/frontend/dsl.md` → `建立草稿.feature` 用的句型 | Given `"{通知對象}" 已被移除，頁面已更新，看診號碼 {看診號碼} 的草稿沒有通知對象`、Then `"{設定者}" 看到已經有相同的追蹤，可以前往看診號碼 {看診號碼} 那一筆` | `建立草稿.feature` 這次新增或修改的 `Rule` 需要 |
| ADD | `features/frontend/dsl.md` → `查看追蹤清單.feature` 用的句型 | Given `服務還沒回覆頁面要讀的資料`、When `"{設定者}" 打開頁面，不等資料讀完`、Then `看診號碼 {看診號碼} 的卡片只有修正草稿可以按，檢查並開始不能按`、Then `"{設定者}" 看到連線檢查中，還沒有任何內容` | `查看追蹤清單.feature` 這次新增或修改的 `Rule` 需要 |
