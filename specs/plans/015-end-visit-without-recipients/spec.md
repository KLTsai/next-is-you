# Feature Specification: 移除最後一位通知對象時結束追蹤

**Feature Branch**: `015-end-visit-without-recipients`

**Created**: 2027-01-01

**Status**: Draft

**Input**: User description: "設定者不能把自己移出通知名單。因為目前還不會有其他設定者（主要是我，而我也沒有做權限擴充的打算），所以改成不可以，或是沒這需求，因為設定者永遠是我"，以及 [#244](https://github.com/KLTsai/next-is-you/issues/244) 的 Problem 與 What to build 原文。原文最後一點「An organizer may remove themselves」已被上面的決定推翻。

> **Problem**
>
> A visit's recipients are fixed at its first Start (captain decision 2026-09-27, `research/private/mvp-spec-review-2026-09-27-v2.md`): the organizer can remove them, but no one can be added. Only the organizer removes a recipient (#19, captain 2026-10-28). Removing the last recipient from one visit is already disabled, but removing a recipient from the recipient list (通知名單) erases them from every visit. When that recipient is the only recipient of a running visit, the visit keeps running and tells no one, and the organizer is not told. It also holds the single running place (#172), so the organizer cannot start a replacement until they find it and stop it.
>
> Found in the #143 grilling (captain, 2026-11-25).
>
> **What to build**
>
> - Pressing 移除 on a recipient in 通知名單 who is the only recipient of one or more running (追蹤中) visits first asks for confirmation, naming each such visit, for example 「媽媽是 11/26 眼科 09診 唯一的通知對象。移除後，這筆追蹤會結束，不會再發任何 LINE 通知，也不能再加人。」 with the buttons 「移除並結束」 and 「取消」 (captain, 2026-11-26, #249). Cancelling leaves everything as it was.
> - On confirmation the recipient is removed from 通知名單 and each running visit left with no recipients ends with the end reason `recipients_removed` directly, without a `stopping` step. A send to the removed recipient already in flight is left to settle and starts no new request; the recipient is erased once it settles, as withdrawn recipients are today (decided 2026-12-02). The end goes through the end step of the visit lifecycle module (#251). Its ended card (#360, layout in #252) says 「通知對象都被移除了。要通知其他家人，請新增一筆叫號追蹤。」 (captain, 2026-11-26, #249) instead of the `organizer_stopped` sentence. `recipients_removed` is already admitted by migration 0011's CHECKs (#360, PR #375), kept by 0012's rebuild (#393, PR #404), so it needs no migration; its sentence joins the end-reason catalog, `EndReason` in `src/next_is_you/refusal_catalog.py` and `END_REASON_TEXTS` in `frontend/src/refusal-texts.js` (#363, PR #382).
> - A recipient who is the only recipient of a `stopping` visit is removed without the extra confirmation (captain, 2026-11-26 architecture review, Q9): that visit is already ending, so it finishes stopping and ends with `organizer_stopped`, not `recipients_removed`. The recipient is erased once the in-flight send settles, as withdrawn recipients are today.
> - The ended card's layout and actions (no 移除 on an ended card, the 已結束 section) belong to #252; this ticket adds only the `recipients_removed` sentence. Its ended visit appears in #252's 已結束 section with this sentence, if #252 has landed.
> - A draft left with no recipients does not end. Its card says 「還沒有通知對象，請按修正草稿選擇要通知的家人。」 (captain, 2026-11-26, #249; the button is 修正草稿, already on the draft card, `frontend/src/main.ts:563`) and the organizer picks recipients when editing it. It still counts as a duplicate under #151; the duplicate refusal leads to that draft.
> - A recipient who is one of several recipients is removed without the extra confirmation, as today.
> - An organizer may remove themselves from 通知名單 (captain, 2026-11-27). That is the same as withdrawing (#257): they stay off after later sign-ins, and only the captain can put them back (captain, 2026-12-23; built by #488). The rules above apply to them as to any recipient, including ending a running visit they are the only recipient of.

## Clarifications

### Session 2027-01-01（規格階段）

- Q: 設定者能不能移除其他設定者？ → A: 不可以。通知名單上的設定者一律不能移除，不分自己或其他設定者；設定者只有使用者一人，沒有擴充權限的打算
- Q: 這次還要修多位設定者的顯示（每一位都顯示成「設定者（你）」）嗎？ → A: 不做，從這次範圍拿掉；導入地圖的那一項改寫成「有第二位設定者之前要修」，不擋上線
- Q: 沒有畫面使用、能讓登入的人自己退出通知名單的入口，這次要怎麼處理？ → A: 這次就刪掉
- Q: 按下確認時，如果會結束的追蹤和剛才列出的不同，要怎麼做？ → A: 有沒列出的追蹤會被結束時，先不移除，重新確認；只是原本列出的已經結束時，照常移除
- Q: 已經不能用設定者身分登入的舊帳號，可以從通知名單移除嗎？ → A: 可以移除，照一般通知對象處理；只擋現在還能用設定者身分登入的人

### Session 2027-01-01（規格澄清階段）

- Q: 移除後，剩下的通知對象都收不到 LINE 通知時，追蹤要怎麼處理？ → A: 當成沒有通知對象，先確認再結束
- Q: 在追蹤卡片上，可以移除最後一位收得到 LINE 通知的人嗎？ → A: 不可以；卡片的規則從「至少保留一位」改成「至少保留一位收得到通知的人」
- Q: 這種結束原因，卡片上要怎麼寫？ → A: 換成兩種情況都正確的一句「移除後沒有人收得到 LINE 通知了。要通知其他家人，請新增一筆叫號追蹤。」，取代 #244 的句子
- Q: 停止中的追蹤還能不能變更通知對象？ → A: 不能在追蹤卡片上移除；從通知名單移除這個人仍然可以，那筆追蹤照原本的停止流程結束

### Session 2027-01-01（驗收標準階段）

- Q: 確認移除時，剛好有一則通知正在送出，要等它有結果嗎？ → A: 要等，有結果後才一起移除和結束追蹤；等待時顯示處理中

### Session 2027-01-01（系統分析階段）

- Q: 移除舊帳號時，要不要連它的 LINE ID 一起刪掉？ → A: 一起刪掉，和家人相同；以後重新成為設定者時，登入後會自動回到名單。以前已經留下的紀錄不變

## User Scenarios & Testing

### User Story 1 - 移除後沒有人收得到通知時，確認後結束追蹤 (Priority: P1)

設定者在通知名單按下某位通知對象的「移除」。移除後，追蹤中的追蹤沒有任何收得到 LINE 通知的通知對象時，畫面先說明會結束哪一筆追蹤。設定者按「移除並結束」後，這個人離開通知名單，那筆追蹤也結束；按「取消」則什麼都不變。

**Why this priority**: 現在移除後追蹤仍在進行，卻沒有人會收到通知，設定者不知道，也不能開始另一筆追蹤。這是這次要解決的主要問題。

**Independent Test**: 準備一筆只通知媽媽的追蹤中追蹤，從通知名單移除媽媽並確認，確認媽媽不在名單上、追蹤移到「已結束」並寫出原因，而且沒有人再收到 LINE 通知。

**Acceptance Scenarios**:

1. **Given** 媽媽是 11/26 眼科 09診 這 1 筆追蹤中追蹤唯一的通知對象，**When** 設定者在通知名單按下媽媽的「移除」，**Then** 畫面顯示「媽媽是 11/26 眼科 09診 唯一的通知對象。移除後，這筆追蹤會結束，不會再發任何 LINE 通知，也不能再加人。」，並有「移除並結束」與「取消」兩個按鈕；媽媽仍在名單上，追蹤仍是追蹤中。
2. **Given** 畫面正在確認移除媽媽，**When** 設定者按下「取消」，**Then** 確認消失，媽媽仍在通知名單上，那筆追蹤仍是追蹤中，通知對象仍是媽媽。
3. **Given** 畫面正在確認移除媽媽，**When** 設定者按下「移除並結束」，**Then** 媽媽不在通知名單上，那筆追蹤直接變成已結束，不經過停止中，卡片顯示「移除後沒有人收得到 LINE 通知了。要通知其他家人，請新增一筆叫號追蹤。」。
4. **Given** 追蹤因為唯一的通知對象被移除而結束，**When** 之後到了原本該發進度通知的時候，**Then** 沒有發出任何 LINE 通知給任何人。
5. **Given** 追蹤因為唯一的通知對象被移除而結束，另有 1 筆通知爸爸的草稿，**When** 設定者開始那筆草稿，**Then** 那筆草稿變成追蹤中，不會因為已結束的追蹤被拒絕。
6. **Given** 媽媽和爸爸是同一筆追蹤中追蹤的 2 位通知對象，**When** 設定者在通知名單按下媽媽的「移除」，**Then** 沒有另外確認就移除媽媽，追蹤仍是追蹤中，通知對象剩下爸爸 1 位。
7. **Given** 媽媽是 1 筆停止中追蹤唯一的通知對象，而且給她的進度通知正在送出，**When** 設定者在通知名單按下媽媽的「移除」，**Then** 沒有另外確認；那次送出有結果後，媽媽不在通知名單上，資料也刪除，追蹤以「已停止追蹤，不會再發新的 LINE 通知。」結束。
8. **Given** 媽媽和設定者自己是同一筆追蹤中追蹤的 2 位通知對象，而設定者不是官方帳號好友、收不到 LINE 通知，**When** 設定者在通知名單按下媽媽的「移除」，**Then** 畫面先確認，說明移除後這筆追蹤沒有人收得到通知、會結束；設定者確認後，媽媽不在通知名單上，追蹤變成已結束，卡片顯示「移除後沒有人收得到 LINE 通知了。要通知其他家人，請新增一筆叫號追蹤。」。

**Edge Cases**:

- 給媽媽的進度通知正在送出時確認移除：畫面顯示正在處理，不再對 LINE 發出新的要求；那次送出有結果後，媽媽移出通知名單、資料刪除，追蹤同時以「移除後沒有人收得到通知」結束。
- 確認時列出的是追蹤 A，按下「移除並結束」之前，A 已停止，追蹤 B 已開始而且也只通知媽媽：這次不移除，媽媽仍在名單上，B 仍是追蹤中，畫面改成列出 B 再問一次。
- 按下「移除」時不會有追蹤因此結束，送出時卻已經會（例如另一筆只通知媽媽的追蹤剛開始，或剩下的那一位剛變成收不到通知）：不移除，追蹤不變，畫面列出那筆追蹤請設定者確認。
- 確認時列出的追蹤在按下「移除並結束」之前已經結束，也沒有其他追蹤會因此結束：照常移除媽媽，那筆追蹤保留原本的結束原因。
- 確認畫面開著時，媽媽已經在另一個分頁被移除：按下「移除並結束」後同樣顯示移除完成。
- 移除沒有完成：媽媽仍在通知名單上，追蹤仍是追蹤中，不會只完成其中一項；畫面提示沒有完成，設定者可以再按一次。
- 媽媽同時在原本登入的頁面按下確認加入：移除仍然生效，追蹤也維持已結束。
- LINE 通知暫停發送中：確認後照常移除，追蹤也照常結束。
- 設定者按下「移除」後沒有放開 Enter 鍵：停在確認畫面，不會直接移除。

**Functional Requirements**:

- **FR-001**: 移除會讓追蹤中的追蹤沒有任何收得到 LINE 通知的通知對象時，系統 MUST 先請設定者確認，並寫出每一筆會結束的追蹤的日期、科別與診間。
- **FR-002**: 確認 MUST 提供「移除並結束」與「取消」；按下「取消」MUST NOT 改變通知名單或任何追蹤。
- **FR-003**: 設定者確認後，系統 MUST 把這個人移出通知名單，並讓每一筆因此沒有任何收得到 LINE 通知的通知對象的追蹤中追蹤直接結束，MUST NOT 經過停止中。
- **FR-004**: 因此結束的追蹤 MUST 以「移除後沒有人收得到通知」作為結束原因，已結束的卡片 MUST 顯示「移除後沒有人收得到 LINE 通知了。要通知其他家人，請新增一筆叫號追蹤。」。
- **FR-005**: 追蹤因此結束後，系統 MUST NOT 再為它發出新的 LINE 通知。
- **FR-006**: 追蹤因此結束後 MUST NOT 再佔用執行中的名額，設定者 MUST 能開始另一筆追蹤。
- **FR-007**: 有通知正在送出時，系統 MUST 等那次送出有結果，才一起完成移除、刪除這個人的資料與結束追蹤；等待時畫面 MUST 顯示正在處理，系統 MUST NOT 再發出新的 LINE 通知。
- **FR-008**: 移除後，每一筆追蹤中的追蹤都還有收得到 LINE 通知的通知對象時，系統 MUST NOT 要求另外確認。
- **FR-009**: 移除停止中追蹤的通知對象時，MUST NOT 因此要求確認，那筆追蹤 MUST 照原本的停止流程結束，結束原因 MUST 是設定者停止。
- **FR-010**: 會因為移除而結束的追蹤中，有任何一筆沒有經過設定者確認時，系統 MUST NOT 移除這個人，也 MUST NOT 結束任何追蹤，並 MUST 列出目前會結束的追蹤再請設定者確認。
- **FR-011**: 確認過的追蹤在送出前已經結束，而且沒有其他追蹤會因此結束時，系統 MUST 照常移除，MUST NOT 改變那筆追蹤的結束原因。
- **FR-012**: 移除這個人與結束追蹤 MUST 一起完成或都不發生；沒有完成時，畫面 MUST 提示沒有完成，設定者 MUST 能再試一次。
- **FR-013**: 移除和本人按確認加入同時發生時，移除 MUST 生效，因此結束的追蹤 MUST 維持已結束。
- **FR-014**: LINE 通知暫停發送中，移除與因此結束追蹤 MUST 照常生效。
- **FR-015**: 打開確認的同一次按鍵 MUST NOT 同時完成確認。
- **FR-016**: 要移除的人已經不在通知名單上時，系統 MUST 回覆移除完成。

---

### User Story 2 - 通知名單上的設定者不能移除 (Priority: P2)

設定者在通知名單看到自己，但沒有「移除」可以按。不想收某一筆的進度通知時，那一筆不選自己當通知對象。已經不能用設定者身分登入的舊帳號仍然可以移除。

**Why this priority**: 設定者被移除後，連「需要處理」的 LINE 通知都收不到，追蹤出問題時沒有人知道。它不影響移除家人，所以排在 User Story 1 之後。

**Independent Test**: 通知名單上有設定者自己與媽媽，確認只有媽媽那一列可以移除；略過畫面直接要求移除設定者，確認被拒絕，名單與追蹤都不變。

**Acceptance Scenarios**:

1. **Given** 通知名單上有設定者自己、媽媽與爸爸共 3 位，**When** 設定者查看通知名單，**Then** 媽媽與爸爸各有 1 個「移除」，設定者自己沒有。
2. **Given** 設定者自己在通知名單上，也是 1 筆追蹤中追蹤唯一的通知對象，**When** 不經過畫面按鈕直接要求把設定者移出通知名單，**Then** 要求被拒絕，設定者仍在名單上，追蹤仍是追蹤中，通知對象仍是設定者。
3. **Given** 另一位現在能用設定者身分登入的人也在通知名單上，**When** 設定者要求把他移出通知名單，**Then** 要求被拒絕，他仍在名單上。
4. **Given** 設定者自己和媽媽是同一筆草稿的 2 位通知對象，**When** 設定者修正草稿，只選媽媽，**Then** 那筆草稿的通知對象剩下媽媽 1 位，設定者仍在通知名單上。
5. **Given** 通知名單上有 1 個已經不能用設定者身分登入的舊帳號，而且它不是任何追蹤中追蹤唯一的通知對象，**When** 設定者按下它的「移除」，**Then** 它不在通知名單上。
6. **Given** 服務負責人自己在這次改動之前已經被移出通知名單，**When** 他把自己加回並重新登入，而且是官方帳號好友，**Then** 他回到通知名單上，而且沒有「移除」。
7. **Given** 1 個舊帳號已經被設定者移出通知名單，**When** 它重新成為設定者並登入，而且是官方帳號好友，**Then** 它回到通知名單上，而且沒有「移除」，不需要服務負責人先放回。

**Edge Cases**:

- 已經不能用設定者身分登入的舊帳號是 1 筆追蹤中追蹤唯一的通知對象：照 User Story 1 先確認，確認後移除並結束追蹤。
- 頁面開著時，名單上的某位家人變成可以用設定者身分登入，設定者仍按下這一頁上的「移除」：要求被拒絕，畫面說明設定者不能移除，名單更新後那一列沒有「移除」。
- 已登入的家人或設定者要求自己退出通知名單：沒有這個功能可以用，名單與追蹤都不變。

**Functional Requirements**:

- **FR-017**: 系統 MUST 拒絕把現在能用設定者身分登入的人移出通知名單，不分自己或其他設定者，而且 MUST NOT 只靠畫面隱藏按鈕來防止。
- **FR-018**: 拒絕移除設定者時，通知名單與所有追蹤 MUST 維持不變，畫面 MUST 說明設定者不能移除。
- **FR-019**: 通知名單 MUST NOT 對現在能用設定者身分登入的人提供「移除」，MUST 對其他每一位提供「移除」。
- **FR-020**: 已經不能用設定者身分登入的人 MUST 可以移出通知名單，規則和其他通知對象相同。
- **FR-021**: 設定者 MUST 能在建立或修正草稿時，不把自己選為那一筆的通知對象。
- **FR-022**: 以前已經移出通知名單的設定者 MUST 仍能由服務負責人放回。
- **FR-032**: 移除已經不能用設定者身分登入的舊帳號後，系統 MUST NOT 保留它的 LINE ID。

---

### User Story 3 - 草稿沒有通知對象時，說明下一步 (Priority: P3)

設定者移除某人後，只通知這個人的草稿會留下來，但沒有通知對象。卡片告訴設定者要按「修正草稿」選擇家人。

**Why this priority**: 草稿本來就會保留，也本來就不能開始，只是現在的文字沒有告訴設定者該怎麼做。

**Independent Test**: 準備 1 筆沒有通知對象的草稿，確認卡片寫出下一步、這筆草稿不能開始，修正草稿選了爸爸後文字消失。

**Acceptance Scenarios**:

1. **Given** 媽媽是 1 筆草稿唯一的通知對象，也不是任何追蹤中追蹤唯一的通知對象，**When** 設定者在通知名單按下媽媽的「移除」，**Then** 沒有另外確認就移除媽媽，那筆仍是草稿，卡片顯示「還沒有通知對象，請按修正草稿選擇要通知的家人。」。
2. **Given** 1 筆沒有通知對象的草稿，**When** 設定者要開始它，**Then** 開始被拒絕，那筆仍是草稿。
3. **Given** 1 筆沒有通知對象的草稿，**When** 設定者修正草稿並選擇爸爸，**Then** 卡片列出爸爸，不再顯示「還沒有通知對象」那句話。
4. **Given** 1 筆沒有通知對象的草稿，**When** 設定者另外建立醫院、日期、時段、診間與看診號碼都相同的草稿，**Then** 被當成重複而拒絕，並指出原本那筆草稿。

**Edge Cases**:

- 媽媽同時是 1 筆追蹤中追蹤與 1 筆草稿唯一的通知對象：確認只列出追蹤中的那一筆；確認後追蹤中的結束，草稿保留並顯示上面的文字。

**Functional Requirements**:

- **FR-023**: 草稿唯一的通知對象被移除後，草稿 MUST 保留，MUST NOT 結束或刪除。
- **FR-024**: 沒有通知對象的草稿，卡片 MUST 顯示「還沒有通知對象，請按修正草稿選擇要通知的家人。」。
- **FR-025**: 系統 MUST NOT 讓沒有通知對象的草稿開始。
- **FR-026**: 設定者 MUST 能修正沒有通知對象的草稿，重新選擇通知對象。
- **FR-027**: 沒有通知對象的草稿 MUST 仍列入重複檢查。

---

### User Story 4 - 限制追蹤卡片上可以移除的通知對象 (Priority: P4)

設定者在追蹤中的卡片上，把某位通知對象從這一筆拿掉。移除後這一筆沒有人收得到 LINE 通知時，就不能移除，卡片說明原因。不想再追蹤時，設定者按「停止追蹤」。停止中的追蹤不能再移除任何通知對象。

**Why this priority**: 卡片上本來就不能移除最後一位通知對象，只剩「還有一位、但他收不到通知」這種情況沒有擋下；停止中的追蹤也不會再發新的通知，移除沒有用處。兩者都比前面三個少發生。

**Independent Test**: 準備一筆追蹤中的追蹤，通知對象是媽媽與收不到 LINE 通知的設定者，確認卡片上的媽媽不能移除、設定者可以移除。

**Acceptance Scenarios**:

1. **Given** 媽媽和設定者自己是同一筆追蹤中追蹤的 2 位通知對象，而設定者收不到 LINE 通知，**When** 設定者查看這張卡片，**Then** 媽媽沒有「移除」，設定者自己有，卡片顯示「至少保留一位收得到 LINE 通知的通知對象，才能繼續追蹤。」。
2. **Given** 同樣的追蹤，**When** 不經過畫面按鈕直接要求把媽媽從這一筆移除，**Then** 要求被拒絕，追蹤仍是追蹤中，通知對象仍是媽媽與設定者 2 位。
3. **Given** 同樣的追蹤，**When** 設定者在卡片上移除自己，**Then** 通知對象剩下媽媽 1 位，追蹤仍是追蹤中，設定者仍在通知名單上。
4. **Given** 媽媽和爸爸是同一筆追蹤中追蹤的 2 位通知對象，2 位都收得到 LINE 通知，**When** 設定者在卡片上移除媽媽，**Then** 通知對象剩下爸爸 1 位，追蹤仍是追蹤中，媽媽仍在通知名單上。
5. **Given** 1 筆停止中的追蹤有媽媽和爸爸 2 位通知對象，**When** 設定者查看這張卡片，**Then** 卡片列出 2 位通知對象，沒有任何一位有「移除」。
6. **Given** 同樣的停止中追蹤，**When** 不經過畫面按鈕直接要求把媽媽從這一筆移除，**Then** 要求被拒絕，通知對象仍是媽媽與爸爸 2 位。

**Edge Cases**:

- 卡片顯示為追蹤中之後，追蹤在另一個分頁被停止而變成停止中，設定者又在還沒更新的卡片上移除媽媽：要求被拒絕，通知對象不變。
- 卡片顯示後，設定者才變成收不到 LINE 通知，又在還沒更新的卡片上移除媽媽：要求被拒絕，追蹤與通知對象都不變。

**Functional Requirements**:

- **FR-029**: 從追蹤中的追蹤移除一位通知對象後，這一筆 MUST 仍有至少一位收得到 LINE 通知的通知對象；做不到時，系統 MUST 拒絕移除，而且 MUST NOT 只靠畫面隱藏按鈕來防止。
- **FR-030**: 追蹤中的卡片 MUST NOT 對移除後會沒有人收得到 LINE 通知的通知對象提供「移除」，並 MUST 顯示「至少保留一位收得到 LINE 通知的通知對象，才能繼續追蹤。」。
- **FR-031**: 系統 MUST 拒絕從停止中的追蹤移除任何一位通知對象，而且 MUST NOT 只靠畫面隱藏按鈕來防止；停止中的卡片 MUST NOT 提供「移除」。

---

## Global Requirements

**Functional Requirements**:

- **FR-028** *(關聯：US1、US2)*: 系統 MUST NOT 提供讓登入的人自己退出通知名單的功能；只有設定者能把人移出通知名單。

**Non-Functional Requirements**:

- **NFR-001** *(關聯：US1、US2)*: 移除、拒絕移除與因此結束追蹤時，服務紀錄中出現的 LINE ID MUST 是 0 個。

## Key Entities

- **通知名單 (Recipient list)**: 設定者能選為通知對象的所有人，包含設定者自己與確認加入的家人。家人確認加入或設定者登入時加入；家人與已經不能用設定者身分登入的人可以移除，設定者不行。
- **通知對象 (Recipient)**: 一筆追蹤選出來要通知的人，一定來自通知名單。從通知名單移除後，也會從每一筆追蹤拿掉。
- **叫號追蹤 (Visit)**: 有草稿、追蹤中、停止中與已結束四種狀態。追蹤中的追蹤因為移除而沒有任何收得到 LINE 通知的通知對象時結束，草稿則保留。
- **結束原因 (End reason)**: 已結束的追蹤為什麼結束。這次開始使用「移除後沒有人收得到通知」。
- **設定者 (Organizer)**: 現在能用設定者身分登入的人。以前能登入、現在不能的人，不算設定者。

## Success Criteria

### Measurable Outcomes

- **SC-001**: 從通知名單移除任何人之後，因為這次移除而沒有人收得到 LINE 通知、卻仍是追蹤中的追蹤是 0 筆。
- **SC-002**: 因為移除通知對象而結束的追蹤，100% 在結束前向設定者列出並得到確認。
- **SC-003**: 追蹤因為移除後沒有人收得到通知而結束後，新發出的 LINE 通知是 0 則。
- **SC-004**: 設定者被移出通知名單的次數是 0 次，包含不經過畫面按鈕的要求。
- **SC-005**: 設定者從按下「移除」到看到追蹤已結束，最多按 2 次按鈕。

## Assumptions

- 同一時間最多只有 1 筆追蹤中的追蹤，這個限制不變；需求寫「每一筆」，是為了以後放寬時仍然成立。
- 從草稿移除通知對象的做法不變。
- 沒有移除任何人、只是通知對象後來收不到 LINE 通知時，追蹤不會因此結束；頁面維持現有的提醒。
- 這次改動之前已經移除的設定者放回後，需要重新登入才回到名單，這個做法不變。
- 通知名單上，設定者自己那一列只是沒有「移除」，不另外加說明文字。畫面還沒更新而被拒絕時，才說明設定者不能移除。
- 確認畫面的確認與取消，操作方式和現有的「停止追蹤」一致。
- 已經不能用設定者身分登入的舊帳號，名單上仍顯示「設定者（你）」，這次不修；有沒有「移除」可以分辨。
- 移除後不通知被移除的家人，也不另外發 LINE 通知給設定者；已結束的追蹤不記錄被移除的是誰。
- 多位設定者的稱呼、設定者之間的權限（#140）、單筆追蹤的傳送結果（#489）不在這次範圍內。
- `GLOSSARY.md`、`docs/END-REASONS.md` 與 `specs/legacy-map.md` 中和這次行為不同的內容，在實作時一起更新。
