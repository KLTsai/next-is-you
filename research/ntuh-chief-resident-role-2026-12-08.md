# How NTUH Main lists 總醫師 on its clinic schedule

Research completed 2026-12-08. Supporting evidence for [#394](https://github.com/KLTsai/next-is-you/issues/394) (open question 1 from the review of #398) and [#154](https://github.com/KLTsai/next-is-you/issues/154). Not implementation authority; adopt a rule through the issue.

## Question

On National Taiwan University Hospital main branch (NTUH Main, vHospCode `T0`) clinic schedule pages, is 「總醫師」 (chief resident) a role title rather than one specific doctor?

1. How does 「總醫師」 appear: role only or with a name; does it carry a doctor code, a doctor id in the registration link, or a personal page link as named doctors do?
2. On the same day and department, does 「總醫師」 appear in several rooms or sessions at once?
3. Does a 「總醫師」 clinic map to one fixed doctor across dates?

And for #394: when a draft's doctor is 「總醫師」 and that day 「總醫師」 is listed only in another room or session, should the reader answer moved, or treat role names as never answering moved?

## Short answer

- **It is a role, not a person.** The card shows only `總醫師 | NN 診`. Every 「總醫師」 card in every capture links to the same placeholder doctor id `drID=888888` and the generic no-photo image, while each named doctor has their own id. The live `RegDoctorInfo?drID=888888` page lists 「總醫師」 clinics in at least nine departments, up to five in the same session. NTUH uses the same pattern for 「主治醫師」 (`777777`) and 「住院醫師」 (`999999`).
- **Several at once: yes.** 眼科 lists 「總醫師」 twice on 3 of 11 days (morning room 11 or 02 plus afternoon room 09). 神經科 lists it in rooms 02 and 07 in the same afternoon of 12/3 (room 07 停診). The live page shows 神經部 rooms 02 and 07 together again on 115.12.17 afternoon.
- **Not one fixed doctor.** In 眼科 the actual person is written only as a name in the card's 門診備註. The 14 「總醫師」 cards carry 7 different names plus 1 blank. On 11/26 and 12/3 the morning and afternoon 「總醫師」 are different people. Room 09 afternoon alone has 6 different people over 10 days. The 預約碼 follows the room and session, not the person.
- **Recommendation for #394 (high confidence):** a role name never answers moved. When the draft's doctor is a role title and its own clinic is not on the day's schedule, answer not scheduled (or cancelled, when its own row is 停診). For #154, the visit-day "exact name on exactly one card" condition must also exclude role titles.

## Method and sources

Labels: **Observed, fixture** (read from the committed captures with a parser), **Source, live** (a public NTUH page, fetched 2026-12-08), **Observed, code** (this repository), **Inference** (my reasoning).

- Captures: the five department schedule pages committed under `tests/fixtures/hospitals/ntuh_captures/`, all taken 2026-11-25 10:15 and covering 11/25 to 12/9 (11 weekdays): `schedule_med_…` (內科, 485 clinics), `schedule_neur_…` (神經科, 115), `schedule_oph_…` (眼科, 136), `schedule_orth_…` (骨科, 126), `schedule_surg_…` (外科, 251). Committed as test fixtures under [ADR 0006](../docs/adr/0006-real-hospital-captures-are-test-fixtures.md). Also the `list_*` and `detail_med34_*` visit-day captures in the same folder.
- A throwaway Python script (kept outside the repository) split each page into date blocks (`div.sm-table-header`), session headers (`span.me-2.date`) and clinic cards (`div.col-12.col-sm-6.col-lg-3[id=N_name]`), and read from each card and its modal: `doc-name`, `sub-spec`, the modal title, `預約碼`, `門診備註` (`div.form-content.doctor-link`), the `Doctor Photo` image and the `RegDoctorInfo?vHospCode=T0&drID=…` link. Its card counts equal the page counts the reader checks (`doctor-tag` occurrences minus the 3 legend tags, `LEGEND_DOCTOR_TAGS` in `src/next_is_you/ntuh_clinic_schedule.py`).
- Live: two public GETs on 2026-12-08, `https://reg.ntuh.gov.tw/WebReg/WebReg/RegDoctorInfo?vHospCode=T0&drID=888888` and `…drID=777777`, read through a fetch tool that returns a summary of the page, so the live counts below are approximate.
- Doctor names in the captures are not repeated here. The people behind 「總醫師」 cards are labelled P1 to P7.

## 1. How 「總醫師」 appears

| What | 「總醫師」 card | Named doctor card | Source |
| --- | --- | --- | --- |
| Card `doc-name` | `總醫師 \| 09 診`, no name | `<name> \| 07 診` | `schedule_oph_2026-11-25_1015.html` L2150, L2154 vs card `11_<name>` L2012, L2016 |
| Card element id | `12_總醫師` | `11_<name>` | same |
| `drID` in 查看醫師所有門診 link | `888888` on all 18 cards (眼科 14, 神經科 4) | a distinct id per name: 眼科 33 names / 33 ids, 神經科 46 / 46, 骨科 36 / 36, 外科 86 / 86, 內科 201 names / 202 ids | e.g. `schedule_oph_…` L2280 (`888888`) vs L2137 (a named id); `schedule_neur_…` L8030, L10805 |
| Modal photo | `DRImage/m_nophoto.gif` | usually a personal photo (眼科 113 of 122 named cards) | `schedule_oph_…` L2264 |
| Who actually sees patients | 眼科: a personal name in `門診備註` on 13 of 14 cards; 神經科: blank on all 4 | `門診備註` holds clinic notes such as 限本科複診 | `schedule_oph_…` L2238 to L2241 |
| Registration link | `RegForm?newx=…`, an opaque token, same form as named cards; no doctor id in clear | same | card `onclick` |
| 醫事人員 filter list | `<option>總醫師</option>` beside the names | names | `schedule_oph_…` L453, `schedule_neur_…` L453 |

Other role titles follow the same pattern (Observed, fixture): 「主治醫師」 on 內科 39 診 morning 教學門診 every weekday, `drID=777777` (`schedule_med_…` L4044, L4166); 「住院醫師」 on 外科 07 診 morning every weekday, `drID=999999` (`schedule_surg_…` L1219, L1338). No named doctor uses any of these three ids.

On the 內科 schedule page 「總醫師」 never appears as a card's doctor. It appears only as a standing-in role: a named doctor's modal reads `<name> - 請假` / `總醫師 - 代診` (`schedule_med_…` L19188), and 31 診 Wednesday morning's note reads 本診由代謝內分泌科總醫師代診 (L3420, L34810, L66593). The visit-day list pages do show it as a doctor: 內科 40 診 `總醫師` with clinic type 醫師約診 (`list_med_am_2026-11-25_1015.html` L756, also `list_med_am_2026-11-23_1030.html` L735), a clinic the schedule page does not list at all, and 34 診 `總醫師(代)` in the afternoon (`list_med_pm_*_2026-11-25_*.html` L525). List cards carry no doctor id, only a `ServiceIDSE` light link (L751).

**Source, live.** `RegDoctorInfo?vHospCode=T0&drID=888888` is headed 「總醫師 醫師(醫事人員)」 with the placeholder photo and no profile. It lists about 43 clinics from 115.12.08 to 115.12.22 across at least nine departments (眼科部, 神經部, 皮膚部, 精神部, 泌尿部, 復健部, 兒童復健科, 一般兒科, 健兒門診與預防注射), with 9 distinct personal names in the remarks. On 115.12.08 afternoon alone it lists five 「總醫師」 clinics in five departments. On 115.12.18 morning 眼科 02 診 shows `總醫師 - 請假` with a named person `- 代診`, so the role itself can take leave. `drID=777777` returned 「主治醫師 醫師(醫事人員)」 with 查無門診班表資料，或僅供醫師約診, although the captures list its 內科 39 診 teaching clinic; why is not known.

## 2. 「總醫師」 per day per department

Counts are cards per date in the 2026-11-25 captures (Observed, fixture). 內科, 骨科 and 外科 have no 「總醫師」 card.

| Date | 眼科 (room, session) | 神經科 (room, session) |
| --- | --- | --- |
| 11/25 (三) | 1: 09 PM | 0 |
| 11/26 (四) | **2**: 11 AM, 09 PM | 0 |
| 11/27 (五) | 1: 09 PM | 0 |
| 11/30 (一) | 1: 09 PM | 0 |
| 12/1 (二) | 1: 09 PM | 1: 08 PM |
| 12/2 (三) | 1: 09 PM | 0 |
| 12/3 (四) | **2**: 11 AM, 09 PM | **2**: 02 PM, 07 PM (07 停診) |
| 12/4 (五) | **2**: 02 AM, 09 PM | 0 |
| 12/7 (一) | 1: 09 PM | 0 |
| 12/8 (二) | 1: 09 PM | 1: 08 PM |
| 12/9 (三) | 1: 09 PM | 0 |
| Total | 14 cards on 11 days | 4 cards on 3 days |

Card lines: 眼科 L2150, L3332, L3901, L5779, L7201, L9220, L11095, L12295, L12726, L13047, L14618, L16071, L18112, L20180; 神經科 L7897, L10678, L10818, L15633.

For comparison, 「主治醫師」 (內科) and 「住院醫師」 (外科) appear once a day, always in the same room and session.

## 3. Does a 「總醫師」 clinic map to one doctor?

No. Who stands behind each 眼科 card, from its `門診備註` (Observed, fixture):

| Date | Room, session | Person |
| --- | --- | --- |
| 11/25 | 09 PM | P1 |
| 11/26 | 11 AM / 09 PM | P2 / P3 |
| 11/27 | 09 PM | P4 |
| 11/30 | 09 PM | P5 |
| 12/1 | 09 PM | P1 |
| 12/2 | 09 PM | P3 |
| 12/3 | 11 AM / 09 PM | P2 / P5 |
| 12/4 | 02 AM / 09 PM | blank / P6 |
| 12/7 | 09 PM | P7 |
| 12/8 | 09 PM | P1 |
| 12/9 | 09 PM | P3 |

- 7 people over 14 cards; none of the 7 names is the name of a named-doctor card in any of the five captures.
- On both days with a morning and an afternoon 「總醫師」, they are different people. P2 is only ever in room 11; room 09 rotates through six people.
- The doctor code is the same `888888` for all of them, so it cannot tell them apart. The `預約碼` is fixed per room and session (眼科 09 PM is `213409` on every date whoever sits there; 11 AM `113411`; 02 AM `113402`). In all five captures one (session, room, clinic type) maps to one 預約碼 in 404 of 407 cases, and many 預約碼 are shared by several doctor ids, so it names the clinic slot, not a doctor (Observed, fixture).
- 神經科 「總醫師」 cards have no name in `門診備註`, so the person is not published at all there.
- Live, the same `888888` list mixes many departments and 9 names (Source, live).

**Inference.** 「總醫師」 is a role filled by a rotating chief resident, published under one shared placeholder id. Two 「總醫師」 cards on the same day are, in general, different people, and the schedule gives no reliable machine-readable way to tell (眼科 writes a name in a free-text note, 神經科 does not).

## What the reader does today

**Observed, code** (origin/main at research time):

- The schedule reader keeps only the `doc-name` text as the doctor (`_DOC_NAME_RE`, `src/next_is_you/ntuh_clinic_schedule.py` L111). It does not read `drID` or `門診備註` as identity.
- `match_clinic` (`src/next_is_you/ntuh_reader.py` L618) on a future day answers moved when the draft's clinic is not on that day's schedule and exactly one running row of that day has the same normalised doctor text (`elsewhere`, L733; `if whole_day and len(elsewhere) == 1`, L735).
- The visit-day `_identify` (L432) matches by room and doctor text (`booked`, L449).
- The clinic picker offers 「總醫師」 clinics like any other (`tests/test_ntuh_schedule_replay.py` uses `09/總醫師/普通門診`), so a 「總醫師」 draft is a normal case, not an edge case.

**Inference, from the code and the captures.** A draft for 眼科 `11/總醫師/普通門診`, morning, on 11/27 (room 11 is not listed that morning) would answer moved to 09 afternoon. The 09 afternoon 「總醫師」 that day is P4, while room 11 is only ever P2. The family would be told 「這位醫師這天改到 09 診」 for a different doctor. Likewise a 神經科 `08/總醫師` afternoon draft on 12/3 would answer moved to 02 afternoon, because the 07 card is 停診 and so not counted as running.

## Implications

**#394 (daily recheck reasons).** Treat role titles as never answering moved: when the draft's doctor is 「總醫師」, 「主治醫師」 or 「住院醫師」 and its own (session, room, doctor) is not on the day's schedule, answer not scheduled (cancelled when its own row is 停診). Confidence: high. The evidence is direct: one shared placeholder id, simultaneous clinics in different rooms and departments, and different people behind the same title on the same day. The cost of the rule is small: a real move of the same chief resident is reported as not scheduled, which still sends the organizer to fix the draft, while the alternative states a falsehood about a doctor. Matching on the placeholder id would be the more robust signal on the schedule page, but the reader would have to start reading `drID`, and the visit-day list page has no id, so a list of role titles is needed anyway.

**#154 (visit-day exact-name check).** The condition "the doctor's exact name is on exactly one card in the same session" is not enough for a role title: a 「總醫師」 card in another room is not evidence of a move. It should exclude role titles, and fall back to card not found. 內科 shows that the visit-day list carries role cards the schedule page never lists (40 診 醫師約診), and that `總醫師(代)` is a substitute card, already excluded by the substitute condition.

**Role list.** Seen so far: 「總醫師」 (`888888`), 「主治醫師」 (`777777`), 「住院醫師」 (`999999`). A doctor text that is exactly one of these, before any `(代)` mark, is a role.

## Open uncertainties

- Only five departments were captured, all on one day (2026-11-25). Other departments may use other role titles or placeholder ids (for example 「專科護理師」 or 「醫師」); the live `888888` page shows 「總醫師」 in at least nine departments, but other placeholder ids were not enumerated.
- Whether the placeholder ids are stable over time is not known; they matched across all 11 days captured.
- `RegDoctorInfo?drID=777777` showed no clinics live although the capture lists a 「主治醫師」 teaching clinic under that id; not explained.
- The live figures come through a page-summarising fetch tool, not a raw capture; treat counts as approximate. Nothing was committed from the live pages.
- Whether a 眼科 「總醫師」 `門診備註` name always names the person who sees patients was not confirmed by NTUH text; it is inferred from the field holding a single personal name.
- Named doctors are not always unique by name either: one 內科 name carries two different doctor ids in two subspecialties (`schedule_med_…` L6157, L48003). Out of scope here, but relevant to any exact-name rule.
