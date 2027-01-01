---

description: "移除最後一位通知對象時結束追蹤的實作任務清單"
---

# Tasks: 移除最後一位通知對象時結束追蹤

**Input**: 這次的文件在 `specs/plans/015-end-visit-without-recipients/`，系統現在的規格在 `specs/truth/`，這次改了哪些規格見 `specs/plans/015-end-visit-without-recipients/truth-delta.md`

## Reference Loading Contract

- **行為以 `.feature` 為準**：要做哪些行為由 `.feature` 決定，每個句型怎麼做、怎麼驗證由同目錄的 `dsl.md` 決定。其他參考只補它們沒寫的細節，例如欄位、錯誤代碼、資料怎麼保存與清除、畫面文字
- **Must Read**：一定要讀，都寫在 Phase 開頭。沒有標任務編號的，這個 Phase 的任務共用；標了任務編號的，只給那個任務，做到它才讀
- **`.feature` 的 Phase 固定先讀**：Phase 標題那份 `.feature` 整份，以及同目錄 `dsl.md` 的「驗證契約」與它用到的句型。各 Phase 不再列出；整份刪除的 `.feature` 已經沒有檔案，不適用
- **格式**：`<檔案> → <部位> - <Why>`，檔案路徑從 `specs/` 算起，Why 說明要從這個部位取得什麼。只讀寫出的部位

## Task Execution Contract

- `[ADD]`、`[MODIFY]`、`[DELETE]`：這個任務落實的 `truth-delta.md` 改動，只用來辨識，不決定要做的範圍
- `非 BDD` 任務文字中的檔案路徑相對於專案根目錄
- **Checkpoint**：寫在每個 Phase 的結尾，任務都打勾後才檢查。寫「執行共用指令」時執行下列指令，既有的與到這個 Phase 為止的 `.feature` 全部通過，型別檢查與 lint 通過；只有後面 Phase 的 `.feature`，以及「對齊 Truth」的表寫明在後面的 Phase 才變綠的，可以失敗或略過
  - 用到 `src/` 與 `tests/`：`npm run bdd:backend`、`npm run typecheck`、`npm run lint`
  - 用到 `frontend/`、`src/` 與 `tests/`：`npm run bdd:frontend`、`npm run typecheck`、`npm run lint`
- **沒有未使用的 step definition**：執行 `npm run bdd:link` 之後，`PYTHONPATH=src:tests uv run --locked python -m behave --dry-run -f steps.usage tests/bdd/backend/features`，以及在 `tests/bdd/frontend/` 執行的 `npx bddgen export --unused-steps`，都沒有列出任何一個

---

## Phase 1: 對齊 Truth

**Goal**: 開始改程式之前，既有的測試全部符合最新的 Truth；還會失敗的，都知道會在哪個 Phase 變綠

**涵蓋**: 無，這裡只改既有的測試程式

**Boundary**:
- 不包含：讓失敗的 Example 變綠 → 下表寫明的 Phase；補上新增的句型 → Phase 3 至 Phase 17 的紅燈任務；讓可清空的測試環境多做幾種情況 → Phase 2

**Must Read**:
- `plans/015-end-visit-without-recipients/truth-delta.md` → 各 Truth owner 的表 - 要對齊的改動，以及每個失敗對到哪個改動
- T001：`truth/features/backend/dsl.md` → 「驗證契約」與 `truth-delta.md` 列為 MODIFY 的句型 - 每一步怎麼做、怎麼驗證
- T001：`truth/contracts/openapi.yaml` → `paths./api/organizer/recipients/{recipient_id}/withdraw.post` - 完成時改回覆的內容，以及拒絕時的答覆
- T001：`truth/data/data-model.dbml` → `Enum end_reason` - 新的結束原因怎麼寫
- T002：`truth/features/frontend/dsl.md` → 「驗證契約」與 `truth-delta.md` 列為 MODIFY 的句型 - 每一步怎麼做、怎麼驗證
- T002：`truth/contracts/openapi.yaml` → `paths./api/organizer/recipients/{recipient_id}/withdraw.post` - 在另一個分頁移除時，完成與需要確認的答覆
- T002：`truth/data/data-model.dbml` → `Table withdrawn_organizers` - 直接準備以前留下的移出紀錄時要寫入什麼
- T002：`plans/015-end-visit-without-recipients/ui/ui-ux.md` → 「畫面狀態與提示」的「叫號追蹤頁：通知名單」表的「移除沒有完成」列 - 兩種失敗各自的完整文字

| 受影響的 `.feature` | 原因 | 在哪裡變綠 |
|---|---|---|
| backend/停止追蹤、backend/看診日期已過時結束追蹤、backend/看診號碼離開候診名單時結束追蹤、backend/門診一小時沒有變化時結束追蹤 | 追蹤狀態的句型可以有設定者，或結束原因的句型多一種原因 | 對齊後就通過 |
| backend/從通知名單移除 | 移除完成的答覆改變，設定者不能再移除，也多了新的句型 | Phase 3 |
| backend/放回被移除的設定者 | 改用以前留下的移出紀錄準備，這個句型還沒寫過 | Phase 4 |
| backend/已報到的進度通知 | 多了不是通知對象就收不到的規則；既有的 Example 不受影響 | Phase 5 |
| backend/建立草稿、backend/修正草稿 | 先移除通知對象的 Example 用到新的移除答覆 | 既有的在 Phase 3，這次新增的在 Phase 6、Phase 7 |
| frontend/自動更新追蹤清單 | 在另一個分頁移除時，用到新的移除答覆 | Phase 3 |
| frontend/從通知名單移除 | 移除完成的答覆改變，設定者沒有移除，也多了新的句型 | Phase 8 |
| frontend/查看追蹤清單 | 多了新的結束原因，以及沒有通知對象的卡片 | Phase 9 |
| frontend/放回被移除的設定者 | 改成直接準備以前留下的移出紀錄；多了名單沒有人時的規則 | 既有的對齊後就通過，這次新增的在 Phase 10 |
| frontend/建立草稿 | 在另一個分頁移除時，用到新的移除答覆；多了重複的規則 | 既有的在 Phase 3，這次新增的在 Phase 11 |
| frontend/修正草稿 | 多了沒有通知對象的草稿 | 既有的對齊後就通過，這次新增的在 Phase 12 |

- [X] T001 [MODIFY] `/bdd align`：對齊 backend 的全部既有測試程式：移除通知對象的句型改成依新的答覆確認完成與沒有追蹤因此結束，送出中移除的句型多證明放行前什麼都沒有改變，沒有完成的句型多確認追蹤的狀態，刪除 LINE ID、服務紀錄、不在設定者名單與追蹤狀態的句型也適用於設定者或舊帳號，結束原因的句型多一種原因
- [X] T002 [MODIFY, DELETE] `/bdd align`：對齊 frontend 的全部既有測試程式：在另一個分頁移除的句型依新的答覆確認完成，需要確認時一起確認；移出設定者的句型，連同可清空的測試環境，改成直接準備以前留下的移出紀錄；移除要求從這次按下開始算；準備追蹤的句型可以有設定者或沒有通知對象，也能分次準備，並多一種結束原因；移除完成時不能說追蹤也已結束；移除沒有完成的警示句型已經刪除，移除它
- [X] T003 `非 BDD`：核對對齊的結果
  - 驗證: `npm run bdd:backend` 與 `npm run bdd:frontend` 中，失敗的只有上表寫明在後面的 Phase 才變綠的，以及 backend 與 frontend 的移除並結束追蹤.feature、移除單筆追蹤的通知對象.feature，還有 backend/開始追蹤.feature；沒有未使用的 step definition

**Checkpoint**: 以任務的「驗證」為準

---

## Phase 2: Foundational

**Goal**: 前端的可清空測試環境準備得出舊帳號、收不到 LINE 通知的設定者、剛變成設定者的家人，以及在別的分頁開始的追蹤；frontend/從通知名單移除.feature、frontend/移除並結束追蹤.feature 與 frontend/移除單筆追蹤的通知對象.feature 會用到

**涵蓋**: 無，這裡只準備環境

**Boundary**:
- 不包含：服務說明誰能移除 → Phase 3；寫出用到這些情況的句型 → Phase 8、Phase 16、Phase 17

**Must Read**:
- T004：`truth/features/frontend/dsl.md` → 「Given 句型」的 `設定者 "{設定者}" 的舊帳號也在通知名單上`、`"{通知對象}" 已變成可以用設定者身分登入，頁面還沒更新`、`設定者 "{設定者}" 已收不到 LINE 通知，頁面還沒更新` 與 `只通知 "{通知對象}" 的看診號碼 {看診號碼} 已在另一個分頁開始追蹤` - 每一種情況要準備到什麼程度
- T004：`truth/data/data-model.dbml` → `Table recipients` Note「建立」與 `friendship_checked_at` - 設定者登入時紀錄怎麼建立，不是好友時怎麼改變

- [X] T004 [ADD] `非 BDD`：在 tests/bdd/frontend/resettable_server.py 讓測試可以準備下列情況
  1. 另一個帳號用設定者身分登入過，之後從設定者名單拿掉，仍在通知名單上
  2. 通知名單上的一位家人加進設定者名單
  3. 登入中的設定者不再是官方帳號的好友
  4. 直接存入一筆追蹤中的追蹤，可以指定門診、診次與看診日期
  - 驗證: 啟動它並逐一準備這 4 種情況，每次都用 `GET /api/organizer/recipients` 或 `GET /api/organizer/visits` 讀得到對應的結果：舊帳號仍在名單上；家人可以用設定者身分登入；設定者不再列在名單上；追蹤是追蹤中，內容與指定的相同

**Checkpoint**: `npm run bdd:frontend` 失敗的 `.feature` 和 T003 相同，沒有多出來的

---

## Phase 3: backend/從通知名單移除.feature

**Goal**: 設定者可以移除家人與舊帳號，名單會說明誰能移除；現在能用設定者身分登入的人一律不能移除，也沒有人能自己退出

**涵蓋**: US1、US2、US3；FR-007、FR-012、FR-013、FR-014、FR-016、FR-017、FR-018、FR-019、FR-020、FR-023、FR-028、FR-032、NFR-001、SC-004

**Boundary**:
- 包含：舊帳號又成為設定者後，登入就回到通知名單 (舊帳號被移除後又成為設定者的 Example)
- 不包含：移除會讓追蹤結束時先要求確認，以及結束追蹤 → Phase 13；放回以前移出的設定者 → Phase 4；頁面不再顯示設定者的移除 → Phase 8

**Must Read**:
- `truth/contracts/openapi.yaml` → `paths./api/organizer/recipients/{recipient_id}/withdraw.post` 與 `components.schemas.RecipientWithdrawn` - 完成的答覆、拒絕的代碼與判斷順序
- `truth/contracts/openapi.yaml` → `paths./api/organizer/recipients.get` 與 `components.schemas.RecipientList` - 每一位能不能移除的欄位，以及誰不能移除
- `truth/data/data-model.dbml` → `Table recipients` 的 `is_organizer` 與 Note「刪除」 - 現在是不是設定者要看哪裡，移除時資料怎麼刪
- T005：`plans/015-end-visit-without-recipients/truth-delta.md` → 「/api-plan」表的 `POST /api/recipient/withdraw` 列與「/dsl-refine」表中 `features/backend/從通知名單移除.feature` 列為 DELETE 的列 - 要移除的行為與原因
- T007：`truth/data/data-model.dbml` → `Table withdrawn_organizers` Note「建立」 - 移除舊帳號時不再留下什麼

- [X] T005 [DELETE] `/bdd remove`：設定者不能再把自己或其他設定者移出通知名單，登入的人也不能再自己退出通知名單
- [X] T006 [ADD, MODIFY] `/bdd red`：補上以前移出的設定者、收不到通知的設定者、回到設定者名單、格式錯誤的確認內容、自己退出、查看名單與移除被拒絕的句型，讓 Example 因為名單還沒說明誰能移除、格式錯誤時仍會移除、舊帳號移除後仍留下 LINE ID 而失敗
- [X] T007 [ADD, MODIFY] `/bdd green`：先讓移除完成時回覆沒有追蹤因此結束，再讓名單說明每一位能不能移除，接著擋下格式錯誤的確認內容，最後讓舊帳號和家人一樣移除、不留下 LINE ID，再成為設定者時登入就回到名單
- [X] T008 [ADD, MODIFY] `/bdd refactor`：整理這次改動的從通知名單移除程式與句型

**Checkpoint**: 執行共用指令

---

## Phase 4: backend/放回被移除的設定者.feature

**Goal**: 以前被移出的設定者仍能由服務負責人放回，重新登入後回到名單，而且不能再被移除

**涵蓋**: US2；FR-019、FR-022

**Boundary**:
- 不包含：不再有新的設定者被移出，以及名單說明誰能移除 → Phase 3；頁面列出可以放回的設定者 → Phase 10

**Must Read**:
- `truth/data/data-model.dbml` → `Table withdrawn_organizers` Note「刪除」 - 放回時刪掉什麼，哪些帳號才列得出來
- `truth/contracts/openapi.yaml` → `paths./api/organizer/recipients.get` 與 `components.schemas.RecipientList` - 放回後這一位能不能移除

- [X] T009 [MODIFY] `/bdd red`：執行對齊時還不能執行的 Example，確認以前移出的設定者與名單能不能移除的句型都能用；一開始就通過的，改壞行為證明它會失敗
- [X] T010 [MODIFY] `/bdd green`：讓以前留下的移出紀錄照常列出、放回，並在重新登入後回到名單，而且不能移除
- [X] T011 [MODIFY] `/bdd refactor`：整理這次改動的放回設定者程式與句型

**Checkpoint**: 執行共用指令

---

## Phase 5: backend/已報到的進度通知.feature

**Goal**: 設定者沒有把自己選進某一筆時，就算在通知名單上，也不會收到那一筆的進度通知

**涵蓋**: US2；FR-021

**Boundary**:
- 不包含：建立或修正草稿時不選自己 → Phase 6、Phase 7

**Must Read**:
- `truth/data/data-model.dbml` → `Table visit_recipients` - 一筆追蹤通知誰由哪裡決定

- [X] T012 [ADD] `/bdd red`：執行新增的 Example，確認它能分出通知對象與只在通知名單上的人；一開始就通過時，改壞行為證明它會失敗
- [X] T013 [ADD] `/bdd green`：讓進度通知只發給這筆追蹤的通知對象
- [X] T014 [ADD] `/bdd refactor`：整理這次改動的進度通知對象程式與句型

**Checkpoint**: 執行共用指令

---

## Phase 6: backend/建立草稿.feature

**Goal**: 設定者建立草稿時可以不選自己；和沒有通知對象的草稿相同時，不會多出一筆

**涵蓋**: US2、US3；FR-021、FR-027

**Boundary**:
- 不包含：移除後草稿保留 → Phase 3；頁面連到重複的那一筆 → Phase 11

**Must Read**:
- `truth/contracts/openapi.yaml` → `paths./api/organizer/visits.post` - 重複時的答覆
- `truth/data/data-model.dbml` → `Table visits` Note「沒有通知對象的草稿」 - 沒有通知對象時仍受重複限制

- [X] T015 [ADD] `/bdd red`：補上建立因重複被拒絕的句型，確認 Example 分得出重複的是哪一筆；一開始就通過的，改壞行為證明它會失敗
- [X] T016 [ADD] `/bdd green`：先讓設定者可以只選家人，再讓沒有通知對象的草稿也算重複，並指出是哪一筆
- [X] T017 [ADD] `/bdd refactor`：整理這次改動的建立草稿程式與句型

**Checkpoint**: 執行共用指令

---

## Phase 7: backend/修正草稿.feature

**Goal**: 設定者可以替沒有通知對象的草稿重新選人，也可以把自己拿掉並留在通知名單上；修正後不會和沒有通知對象的草稿重複

**涵蓋**: US2、US3；FR-021、FR-026、FR-027

**Boundary**:
- 不包含：移除後草稿保留 → Phase 3；頁面重新選擇通知對象 → Phase 12

**Must Read**:
- `truth/contracts/openapi.yaml` → `paths./api/organizer/visits/{visit_id}.patch` - 重複時的答覆
- `truth/data/data-model.dbml` → `Table visits` Note「沒有通知對象的草稿」 - 重新選擇與重複的限制

- [X] T018 [ADD] `/bdd red`：補上修正因重複被拒絕的句型，確認 Example 分得出重複的是哪一筆；一開始就通過的，改壞行為證明它會失敗
- [X] T019 [ADD] `/bdd green`：先讓沒有通知對象的草稿可以重新選人，再讓設定者可以取消選擇自己，最後擋下和沒有通知對象的草稿重複的修正
- [X] T020 [ADD] `/bdd refactor`：整理這次改動的修正草稿程式與句型

**Checkpoint**: 執行共用指令

---

## Phase 8: frontend/從通知名單移除.feature

**Goal**: 設定者在通知名單上只看得到可以移除的人有移除；移除完成、失敗或對方是設定者時，都知道結果，鍵盤也停在合理的地方

**涵蓋**: US1、US2；FR-008、FR-012、FR-016、FR-018、FR-019、FR-020

**Boundary**:
- 不包含：移除會讓追蹤結束時的詢問 → Phase 16；從追蹤卡片移除 → Phase 17

**Must Read**:
- `plans/015-end-visit-without-recipients/ui/ui-ux.md` → 「畫面狀態與提示」的「叫號追蹤頁：通知名單」表的「沒有資料」、「列出每一位」、「移除處理中，不用確認」、「移除完成」、「移除沒有完成」與「拒絕移除設定者」列，以及表後的條列 - 文字、列高與鍵盤停留的位置
- T022：`truth/contracts/openapi.yaml` → `paths./api/organizer/recipients.get` 與 `components.schemas.RecipientList` - 每一位能不能移除的欄位
- T022：`truth/contracts/openapi.yaml` → `paths./api/organizer/recipients/{recipient_id}/withdraw.post` 與 `components.schemas.WithdrawRecipientRefusedError` - 拒絕移除設定者的代碼

- [X] T021 [ADD, MODIFY] `/bdd red`：補上舊帳號、剛變成設定者的家人、名單能不能移除、列高、名單沒有人、鍵盤位置、移除沒有完成與不能移除設定者的句型，讓 Example 因為設定者仍有移除、失敗的說明不對、鍵盤沒有回到該在的地方而失敗
- [X] T022 [ADD, MODIFY] `/bdd green`：先讓只有可以移除的人有移除，而且每一列一樣高，再說明移除沒有完成與設定者不能移除的原因，最後讓鍵盤在完成與失敗後停在對的地方，已經移到別處時不移動
- [X] T023 [ADD, MODIFY] `/bdd refactor`：整理這次改動的通知名單移除程式與句型

**Checkpoint**: 執行共用指令

---

## Phase 9: frontend/查看追蹤清單.feature

**Goal**: 設定者從卡片看得出追蹤因為移除後沒有人收得到通知而結束；草稿沒有通知對象時，知道要先修正，也不能開始

**涵蓋**: US1、US3；FR-004、FR-024、FR-025

**Boundary**:
- 不包含：移除後追蹤真的結束 → Phase 13；服務擋下沒有通知對象的草稿 → Phase 14；移除後卡片移到已結束 → Phase 16

**Must Read**:
- `plans/015-end-visit-without-recipients/ui/ui-ux.md` → 「畫面狀態與提示」的「叫號追蹤頁：追蹤卡片」表的「草稿沒有通知對象」與「已結束」列，以及表後的條列 - 各種卡片的文字與可按的按鈕
- `plans/015-end-visit-without-recipients/ui/ui-ux.md` → 「畫面狀態與提示」的「叫號追蹤頁：通知名單」表的「載入中」列 - 資料還沒讀完時的畫面
- T025：`truth/contracts/openapi.yaml` → `components.schemas.Visit` 的 `end_reason` - 新的結束原因

- [X] T024 [ADD] `/bdd red`：補上資料還沒讀完、不等資料讀完就打開頁面，以及只能修正草稿的句型，讓 Example 因為沒有通知對象的卡片還沒寫出下一步而失敗
- [X] T025 [ADD, MODIFY] `/bdd green`：先讓已結束的卡片寫出新的結束原因，再讓沒有通知對象的草稿說明下一步並停用開始，接著改掉其他卡片沒有通知對象時的說法，最後確認資料讀完前只顯示連線檢查中
- [X] T026 [ADD, MODIFY] `/bdd refactor`：整理這次改動的追蹤清單程式與句型

**Checkpoint**: 執行共用指令

---

## Phase 10: frontend/放回被移除的設定者.feature

**Goal**: 通知名單上沒有任何人時，服務負責人仍看得到並可以加回以前移出的設定者

**涵蓋**: US2；FR-022

**Boundary**:
- 包含：在另一個分頁移除最後一位家人 (通知名單上沒有人的 Example)
- 不包含：說明名單沒有人 → Phase 8

**Must Read**:
- `plans/015-end-visit-without-recipients/ui/ui-ux.md` → 「畫面狀態與提示」的「叫號追蹤頁：通知名單」表的「沒有資料」列 - 名單沒有人時仍要列出什麼

- [X] T027 [ADD] `/bdd red`：執行新增的 Example，確認名單沒有人時仍分得出有沒有列出已移出的設定者；一開始就通過時，改壞行為證明它會失敗
- [X] T028 [ADD] `/bdd green`：讓名單沒有人時仍列出已移出的設定者，而且可以加回
- [X] T029 [ADD] `/bdd refactor`：整理這次改動的放回設定者程式與句型

**Checkpoint**: 執行共用指令

---

## Phase 11: frontend/建立草稿.feature

**Goal**: 設定者重複建立一筆沒有通知對象的草稿時，知道已經有相同的，並能前往原本那一筆

**涵蓋**: US3；FR-027

**Boundary**:
- 不包含：服務判斷重複 → Phase 6；卡片說明沒有通知對象 → Phase 9

**Must Read**:
- `plans/015-end-visit-without-recipients/ui/ui-ux.md` → 「使用者流程」的「草稿沒有通知對象」流程圖 - 重複時連到哪裡
- `truth/contracts/openapi.yaml` → `paths./api/organizer/visits.post` - 重複時答覆帶的是哪一筆

- [X] T030 [ADD] `/bdd red`：補上草稿已經沒有通知對象與看到重複的句型，確認 Example 分得出連到哪一筆；一開始就通過時，改壞行為證明它會失敗
- [X] T031 [ADD] `/bdd green`：讓重複時說明已經有相同的追蹤，並能前往原本那一筆
- [X] T032 [ADD] `/bdd refactor`：整理這次改動的建立草稿程式與句型

**Checkpoint**: 執行共用指令

---

## Phase 12: frontend/修正草稿.feature

**Goal**: 設定者可以在頁面上替沒有通知對象的草稿重新選擇家人，儲存後卡片列出新的人

**涵蓋**: US3；FR-026

**Boundary**:
- 不包含：服務儲存重新選擇的人 → Phase 7；卡片說明沒有通知對象 → Phase 9

**Must Read**:
- `plans/015-end-visit-without-recipients/ui/ui-ux.md` → 「使用者流程」的「草稿沒有通知對象」流程圖 - 重新選擇後卡片怎麼改變
- `plans/015-end-visit-without-recipients/ui/ui-ux.md` → 「輸入驗證」的表 - 至少選幾位，以及可不可以不選自己

- [X] T033 [MODIFY] `/bdd red`：執行對齊時還不能執行的 Example，確認它能分出卡片有沒有列出重新選擇的人；一開始就通過時，改壞行為證明它會失敗
- [X] T034 [MODIFY] `/bdd green`：讓沒有通知對象的草稿可以重新選擇家人，儲存後卡片列出新的人
- [X] T035 [MODIFY] `/bdd refactor`：整理這次改動的修正草稿程式與句型

**Checkpoint**: 執行共用指令

---

## Phase 13: backend/移除並結束追蹤.feature

**Goal**: 移除後沒有人收得到 LINE 通知時，設定者會先看到會結束哪些追蹤；確認後，移除與結束一起完成，不再發出任何通知

**涵蓋**: US1；FR-001、FR-003、FR-004、FR-005、FR-007、FR-008、FR-009、FR-010、FR-011、FR-012、FR-013、FR-014、FR-016、FR-020、FR-023、NFR-001、SC-001、SC-002、SC-003

**Boundary**:
- 包含：舊帳號是唯一通知對象時也照樣結束追蹤 (只通知舊帳號的 Example)
- 不包含：不會讓追蹤結束的移除 → Phase 3；結束後可以開始另一筆 → Phase 14；頁面上的詢問 → Phase 16；取消的訊息記下原因 → Phase 18

**Must Read**:
- `truth/contracts/openapi.yaml` → `paths./api/organizer/recipients/{recipient_id}/withdraw.post`、`components.schemas.WithdrawRecipientRequest`、`components.schemas.WithdrawRecipientRefusedError` 與 `components.schemas.VisitEndedByRemoval` - 確認過的追蹤怎麼帶，要求確認時列出什麼
- `truth/data/data-model.dbml` → `Table visits` Note「允許的狀態轉移」 - 哪些追蹤直接結束，停止中的結束原因不變
- `truth/data/data-model.dbml` → `Table recipients` Note「可收訊息」與「刪除」 - 誰算收得到通知，哪些寫入要一起完成
- T037：`truth/data/data-model.dbml` → `Enum end_reason` - 新的結束原因怎麼寫

- [X] T036 [ADD] `/bdd red`：補上確認後移除、送出中確認或先後移除、同時按確認加入、要求先確認與移除後結束哪些追蹤的句型，讓 Example 因為移除時還不會詢問，也不會結束追蹤而失敗
- [X] T037 [ADD] `/bdd green`：先讓移除會結束追蹤時要求確認並列出每一筆，再讓確認後的移除與結束一起完成、不再發出通知，接著做到沒確認過的不結束、已經結束的不改變，最後處理送出中、暫停發送與沒有完成的情況
- [X] T038 [ADD] `/bdd refactor`：整理這次改動的移除並結束追蹤程式與句型

**Checkpoint**: 執行共用指令

---

## Phase 14: backend/開始追蹤.feature

**Goal**: 沒有通知對象的草稿不能開始；追蹤因為移除而結束後，可以馬上開始另一筆

**涵蓋**: US1、US3；FR-006、FR-025

**Boundary**:
- 不包含：因為移除而結束追蹤 → Phase 13；頁面停用開始的按鈕 → Phase 9

**Must Read**:
- `truth/contracts/openapi.yaml` → `paths./api/organizer/visits/{visit_id}/start.post` - 拒絕開始的代碼
- `truth/data/data-model.dbml` → `Table visits` Note「沒有通知對象的草稿」 - 不能開始的草稿

- [X] T039 [ADD] `/bdd red`：補上開始追蹤與開始被拒絕的句型，確認 Example 分得出能不能開始；一開始就通過的，改壞行為證明它會失敗
- [X] T040 [ADD] `/bdd green`：先擋下沒有通知對象的草稿，再讓因為移除而結束的追蹤不佔用執行中的名額
- [X] T041 [ADD] `/bdd refactor`：整理這次改動的開始追蹤程式與句型

**Checkpoint**: 執行共用指令

---

## Phase 15: backend/移除單筆追蹤的通知對象.feature

**Goal**: 追蹤中的追蹤一定留著至少一位收得到 LINE 通知的人；停止中的追蹤不能再改通知對象；每一位能不能移除都說得清楚

**涵蓋**: US4；FR-029、FR-030、FR-031

**Boundary**:
- 包含：送出中先後移除兩位時，第二位要重新判斷 (在兩個分頁先後移除的 Example)
- 不包含：從通知名單移除 → Phase 3、Phase 13；修正草稿時取消選擇 → Phase 7；卡片上的按鈕與說明 → Phase 17

**Must Read**:
- `truth/contracts/openapi.yaml` → `paths./api/organizer/visits/{visit_id}/recipients/{recipient_id}.delete` 與 `components.schemas.RemoveVisitRecipientRefusedError` - 每一種拒絕的代碼，以及哪些要馬上回覆
- `truth/contracts/openapi.yaml` → `components.schemas.Visit` 的 `recipients` 底下的 `actions` - 什麼時候列為可以移除
- `truth/data/data-model.dbml` → `Table visit_recipients` Note「刪除」 - 每個狀態能不能移除
- `truth/data/data-model.dbml` → `Table recipients` Note「可收訊息」 - 誰算收得到通知

- [X] T042 [ADD] `/bdd red`：補上從單筆追蹤移除、送出中移除、移除完成或被拒絕，以及列出可以移除的人的句型，讓 Example 因為仍只看人數、停止中仍可以移除而失敗
- [X] T043 [ADD] `/bdd green`：先讓追蹤中的移除看剩下的人收不收得到通知，再讓停止中的追蹤馬上拒絕，接著讓送出中的移除等到有結果再判斷一次，最後讓每一位能不能移除和判斷一致
- [X] T044 [ADD] `/bdd refactor`：整理這次改動的移除單筆追蹤通知對象的程式與句型

**Checkpoint**: 執行共用指令

---

## Phase 16: frontend/移除並結束追蹤.feature

**Goal**: 設定者按下移除後，先在那一列看到會結束哪些追蹤，再決定移除並結束或取消；情況改變時會再問一次，最多按 2 次就完成

**涵蓋**: US1；FR-001、FR-002、FR-003、FR-004、FR-007、FR-010、FR-011、FR-012、FR-015、FR-016、SC-005

**Boundary**:
- 包含：移除舊帳號時的詢問 (只通知舊帳號的 Example)
- 不包含：不用詢問的移除，以及失敗的說明與鍵盤位置 → Phase 8；已結束卡片的原因文字 → Phase 9；版面與顏色和雛形比對 → Phase 18

**Must Read**:
- `plans/015-end-visit-without-recipients/ui/ui-ux.md` → 「使用者流程」的「從通知名單移除」流程圖 - 詢問、確認與取消的順序
- `plans/015-end-visit-without-recipients/ui/ui-ux.md` → 「畫面狀態與提示」的「叫號追蹤頁：通知名單」表的「確認：唯一的通知對象」、「確認：其他人都收不到通知」、「確認：會結束的追蹤已經不同」、「確認後處理中」、「移除完成並結束追蹤」與「移除沒有完成」列，以及表後的條列 - 每個狀態的文字、按鈕、鍵盤與連按
- T046：`truth/contracts/openapi.yaml` → `paths./api/organizer/recipients/{recipient_id}/withdraw.post` 與 `components.schemas.VisitEndedByRemoval` - 確認過的追蹤怎麼帶，說明要用的欄位

- [X] T045 [ADD] `/bdd red`：補上正在詢問、情況改變後重新詢問、確定與放棄、連按與按住 Enter、處理中、依畫面寬度排列，以及移除並結束完成的句型，讓 Example 因為移除時還不會詢問而失敗
- [X] T046 [ADD] `/bdd green`：先讓移除會結束追蹤時在那一列詢問，再做到取消與移除並結束，接著處理連按、按住 Enter 與等待中的畫面，最後做到情況改變時重新詢問，以及失敗或對方已經不在名單上時收起詢問
- [X] T047 [ADD] `/bdd refactor`：整理這次改動的移除並結束追蹤程式與句型

**Checkpoint**: 執行共用指令

---

## Phase 17: frontend/移除單筆追蹤的通知對象.feature

**Goal**: 設定者在卡片上只能移除可以移除的人，不能移除時知道原因；停止中的卡片不能移除任何人

**涵蓋**: US4；FR-029、FR-030、FR-031

**Boundary**:
- 不包含：服務判斷能不能移除 → Phase 15；從通知名單移除 → Phase 8、Phase 16

**Must Read**:
- `plans/015-end-visit-without-recipients/ui/ui-ux.md` → 「畫面狀態與提示」的「叫號追蹤頁：追蹤卡片」表的「追蹤中：每一位都能移除」、「追蹤中：有人不能移除」、「卡片移除沒有通過」與「停止中」列 - 每個狀態的文字與按鈕
- `plans/015-end-visit-without-recipients/ui/ui-ux.md` → 「使用者流程」的「從追蹤卡片移除通知對象」流程圖 - 被拒絕後卡片怎麼更新
- T049：`truth/contracts/openapi.yaml` → `components.schemas.RemoveVisitRecipientRefusedError` - 每一種拒絕的代碼
- T049：`truth/contracts/openapi.yaml` → `components.schemas.Visit` 的 `recipients` 底下的 `actions` - 哪一位有移除

- [X] T048 [ADD] `/bdd red`：補上另一個分頁變成停止中、從卡片移除、卡片上可以移除的人、至少保留一位的說明與被拒絕的句型，讓 Example 因為說明還是舊的、只在剩一位時才出現，也分不出被拒絕的原因而失敗
- [X] T049 [ADD] `/bdd green`：先讓卡片依服務的判斷決定誰有移除，再在有人不能移除時說明至少保留一位，最後讓被拒絕時說明原因並更新卡片
- [X] T050 [ADD] `/bdd refactor`：整理這次改動的從卡片移除通知對象的程式與句型

**Checkpoint**: 執行共用指令

---

## Phase 18: NFR 重構

**Goal**: NFR 達到，舊測試、說明文件與測試專用的入口都符合新的規格，畫面和雛形一致，整個功能可以交付

**涵蓋**: NFR-001

**Boundary**:
- 不包含：移除設定者、結束追蹤與卡片移除的行為 → Phase 3、Phase 13、Phase 15

**Must Read**:
- `plans/015-end-visit-without-recipients/spec.md` → NFR-001、SC-001 至 SC-005 - 每一條的標準
- T051：`truth/data/data-model.dbml` → `Enum cancel_cause` 的 `recipients_removed` - 取消的訊息要記下哪個原因
- T052：`truth/contracts/openapi.yaml` → `paths./__niy006_test/{operation}.post`、`components.schemas.TestRemovalDone` 與 `components.schemas.TestWithdrawnDone` - 兩個測試操作的答覆
- T053：`truth/contracts/openapi.yaml` → `paths./api/organizer/recipients/{recipient_id}/withdraw.post` - 完成與拒絕的答覆
- T053：`truth/contracts/openapi.yaml` → `paths./api/organizer/visits/{visit_id}/recipients/{recipient_id}.delete` - 每一種拒絕的代碼
- T053：`plans/015-end-visit-without-recipients/truth-delta.md` → 「/api-plan」表的 `POST /api/recipient/withdraw` 列 - 已經刪除的操作
- T054：`plans/015-end-visit-without-recipients/ui/ui-ux.md` → 「視覺方向」的表 - 色彩、字體與風格
- T054：`plans/015-end-visit-without-recipients/ui/ui-ux.md` → 「走到各狀態的操作」的表 - 怎麼在雛形走到每個狀態
- T054：`plans/015-end-visit-without-recipients/ui/index.html` → 整頁 - 通知名單、確認與追蹤卡片的版面
- T055：`plans/015-end-visit-without-recipients/spec.md` → FR-003、FR-004、FR-017、FR-020、FR-028、FR-029、FR-031、FR-032 - 說明文件要改成的規則

| NFR | 已經驗證它的 `.feature` | 這裡要補的任務 |
|---|---|---|
| NFR-001 移除、拒絕移除與因此結束追蹤時，服務紀錄中出現的 LINE ID 是 0 個 | backend/從通知名單移除、backend/移除並結束追蹤 | 無 |

- [X] T051 [MODIFY] `非 BDD`：在 src/next_is_you/visit_lifecycle.py 讓追蹤因為移除而結束時，被取消的訊息記下原因 `recipients_removed`
  - 驗證: 一筆追蹤通知唯一收得到 LINE 通知的媽媽與收不到的小美，小美有一則還沒送出的訊息；確認移除媽媽後，查 `outbound_events`，小美那一則是已取消，原因是 `recipients_removed`
- [X] T052 [MODIFY] `非 BDD`：在 src/worker.py 讓測試專用入口的兩個操作符合合約
  1. `remove` 分得出沒有其他人收得到通知，以及追蹤是停止中
  2. `withdraw` 遇到需要確認的移除時不移除，並回覆沒有移除
  - 驗證: 在本機測試模式逐一呼叫，答覆都和合約相同，沒有移除時名單與追蹤不變
- [X] T053 [MODIFY, DELETE] `非 BDD`：讓還沒換成 BDD 的舊測試符合新的規格。已經由 Example 驗證的行為，先改壞程式看過舊測試失敗，再刪除舊測試；其餘改成新的規格，不減少原本的檢查
  1. 呼叫自己退出的操作：tests/test_line_identity_routes.py、tests/test_recipient_withdrawal_race.py、tests/test_request_errors.py
  2. 移除的答覆、移除設定者與移出紀錄：tests/line_identity_support.py、tests/test_line_identity_routes.py、tests/test_organizer_error_codes.py、tests/test_organizer_notice.py、tests/test_organizer_own_record.py、tests/test_organizer_own_record_journey.py、tests/test_pending_invitee.py、tests/test_persistence.py、tests/test_recipient_lifecycle.py、tests/test_recipient_removal_journeys.py、tests/test_send_record_failed_step.py、tests/test_send_record_guard.py、tests/test_start_match_outcomes.py
  3. 從單筆追蹤移除的條件與卡片的文字：tests/organizer_page.py、tests/test_organizer_page.py、tests/test_rehearsal.py、tests/test_scheduler_outbox.py、tests/test_visit_lifecycle.py、tests/test_visit_lifecycle_callers.py、tests/test_worker_draft_rpc.py
  4. 結束原因的清單：tests/test_refusal_catalog.py
  5. 執行後因為這次的改動而失敗的其他舊測試
  - 驗證: `npm run test:all` 與 `npm run test:ui` 通過，並列出每個刪除的舊測試、接手的 Example 與改壞後的失敗
- [X] T054 `非 BDD`：依雛形比對並修正 frontend/src/style.css 與 frontend/src/main.ts 的通知名單、移除的確認與追蹤卡片的外觀
  - 驗證: 寬 390 與 1280 下，「走到各狀態的操作」的表中這次改動的每個狀態，對齊、間距、字型與色彩都和雛形一致，`npm run bdd:frontend` 仍全部通過
- [X] T055 `非 BDD`：讓說明文件符合新的規則
  1. GLOSSARY.md：設定者不能移出通知名單，舊帳號可以；結束原因改成移除後沒有人收得到 LINE 通知
  2. docs/END-REASONS.md：`recipients_removed` 從還沒做，改成什麼時候發生與頁面顯示的文字
  3. docs/adr/0009-one-ended-state-with-an-end-reason.md：移除造成的結束，改成看還有沒有人收得到 LINE 通知
  4. README.md 與 docs/LOCAL-REHEARSAL.md：移除通知對象、設定者紀錄與至少保留一位的說明
  5. specs/legacy-map.md：刪掉已經沒有的「家人自行退出」功能、更新「從通知名單移除」的入口與舊測試，並從問題清單拿掉這次修好的問題；多位設定者顯示相同名稱的問題改成有第二位設定者之前要修
  - 驗證: 在這些檔案搜尋 `recipient/withdraw`、`#244` 與移除設定者的說明，沒有和新的規則矛盾的內容
- [X] T056 `非 BDD`：執行全部檢查
  - 驗證: `npm run check` 通過，每一條 NFR 與 SC 都已有 Example 或任務驗證，沒有未使用的 step definition

**Checkpoint**: 以任務的「驗證」為準

---

## Dependencies & Execution Order

依 Phase 與任務編號由上到下執行，一次一個任務，沒有可以平行的任務：重構要跑整個端點的測試，同時有另一個紅燈時，分不出是誰造成的失敗。

下表用來判斷某個 Phase 卡住時，還有哪些可以繼續做。

| Phase | 需要先完成 |
|---|---|
| 1 對齊 Truth | 無 |
| 2 Foundational | Phase 1 的對齊結果，Checkpoint 要和它比較 |
| 3 backend/從通知名單移除 | Phase 1 的移除句型 |
| 4 backend/放回被移除的設定者 | Phase 3 的名單能不能移除，以及以前移出的設定者的句型 |
| 5 backend/已報到的進度通知 | 無 |
| 6 backend/建立草稿 | Phase 3 的移除完成答覆 |
| 7 backend/修正草稿 | Phase 3 的移除完成答覆 |
| 8 frontend/從通知名單移除 | Phase 2 的舊帳號與剛變成設定者的家人、Phase 3 的名單能不能移除與拒絕移除設定者 |
| 9 frontend/查看追蹤清單 | Phase 1 的準備追蹤句型 |
| 10 frontend/放回被移除的設定者 | Phase 3 的移除完成答覆、Phase 8 的名單沒有人的句型 |
| 11 frontend/建立草稿 | Phase 3 的移除完成答覆、Phase 6 的重複判斷、Phase 9 的草稿沒有通知對象的說明 |
| 12 frontend/修正草稿 | Phase 3 的移除完成答覆、Phase 7 的重新選擇、Phase 9 的草稿沒有通知對象的說明、Phase 11 的草稿沒有通知對象的句型 |
| 13 backend/移除並結束追蹤 | Phase 3 的移除與拒絕 |
| 14 backend/開始追蹤 | Phase 3 的移除完成答覆、Phase 13 的移除並結束追蹤 |
| 15 backend/移除單筆追蹤的通知對象 | Phase 3 的收不到通知的設定者句型 |
| 16 frontend/移除並結束追蹤 | Phase 2 的收不到通知的設定者與別的分頁開始的追蹤、Phase 8 的移除與失敗說明、Phase 9 的結束原因、Phase 13 的要求確認與結束追蹤 |
| 17 frontend/移除單筆追蹤的通知對象 | Phase 2 的收不到通知的設定者、Phase 15 的每一位能不能移除與拒絕原因、Phase 16 的收不到通知的設定者句型 |
| 18 NFR 重構 | 前面所有 Phase |

---

## Notes

- 程式、註解與說明文件用英文；`specs/` 與 `tests/bdd/` 的句型、檔案與目錄名稱用繁體中文，領域用詞照 `GLOSSARY.md`
- 拒絕原因與結束原因的畫面文字一律放在 frontend/src/refusal-texts.js
- 新的 `.feature` 由 `npm run bdd:link` 連結到 `tests/bdd/<端點>/features/`，連結也要加入 git
