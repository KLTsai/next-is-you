# 導入地圖：next-is-you

- 基準版本：`845473a`
- 一列是一個功能，前端與後端合在同一列，之後在每個端點最多對應一份 `.feature`。規則太多時，反推前再拆成好幾列。
- 狀態：「未反推」只有舊測試保護；「已反推」規格已經寫好，和新測試一起在接手的 PR 放進 `specs/`；「已接手」由 `.feature` 的新測試保護；「不反推」不寫 `.feature`。
- 「舊測試」欄不完整：多數是依測試檔的說明與測試名稱歸類，沒有逐檔讀完。反推一個功能時必須再搜尋其他相關的測試。例外是「停止追蹤」，已經逐一讀過。
- 全部功能接手後，把問題清單裡還沒修、也沒有 Issue 的開成 Issue，再刪除這份檔案。

## 功能

### 身分與通知名單

| 功能 | 端點 | 入口 | 去留 | 理由 | 依據 | 舊測試 | 狀態 |
|---|---|---|---|---|---|---|---|
| 設定者登入與登出 | backend、frontend | `GET /auth/line`、`GET /auth/line/callback`、`verify_login`、`issue_session`、`login_error_page`、`organizer_login_error_page`、`/`、`renderLogin`、`showLoginScreen`、`loginPath`、`signInNotice`、`rememberSignIn`、`POST /auth/logout`、儀表板登出按鈕、`signOut` | 保留 |  | `docs/HTTPS-SERVICE.md`、`src/next_is_you/auth.py`、`src/next_is_you/line_login.py`、`src/next_is_you/login_error_page.py`、`frontend/src/sign-in-notice.js`、`src/next_is_you/access.py` 的 `may_sign_out`、`frontend/src/organizer-api.js` | `test_auth.py`、`test_line_login_client.py`、`test_line_identity_routes.py`、`test_worker.py`、`test_line_login_error_pages.py`、`test_organizer_access_journeys.py`、`test_request_errors.py`、`test_organizer_page.py`、`organizer-api.test.js` | 未反推 |
| 操作權限與被拒絕時的說明 | backend、frontend | 所有 `/api/organizer/...` 與 `/api/recipient/...` 路由、`_authorized`、`authorize`、`resolve_actor`、`endSessionOnAccessError`、`reportFailure`、`errorText`、`endsSession`、`sessionLapsed` | 保留 |  | #258、#428、#429、`src/next_is_you/access.py`、`src/next_is_you/request_errors.py`、`frontend/src/organizer-errors.js` | `test_access.py`、`test_request_errors.py`、`test_organizer_error_codes.py`、`test_captain_only_sending.py`、`test_organizer_access_journeys.py`、`test_organizer_action_error_journeys.py`、`organizer-errors.test.js`、`organizer-api.test.js` | 未反推 |
| 邀請家人 | backend、frontend | `POST /api/organizer/invitations`、`create_invitation`、`membersPanel`、`createInvitation` | 保留 |  | `GLOSSARY.md`、`src/next_is_you/identity.py`、#257、`frontend/src/main.ts` | `test_organizer_api.py`、`test_line_identity_routes.py`、`test_member_label_typing.py`、`test_organizer_roster_journey.py`、`test_organizer_page.py` | 未反推 |
| 同意接收通知 | backend、frontend | `GET /auth/line?invite=`、`POST /api/recipient/opt-in`、`accept_invitation`、`confirm_friendship`、`opt_in`、`erase_lapsed_pending_invitees`、`GET /recipient/consent`、`render`、`submit`、`errorTextFor` | 保留 |  | #134、#239、`src/next_is_you/recipient_lifecycle.py`、#459、`frontend/src/recipient-consent.ts` | `test_pending_invitee.py`、`test_line_identity_routes.py`、`test_line_friendship.py`、`test_recipient_lifecycle.py`、`test_recipient_consent_journeys.py`、`footer.test.js` | 未反推 |
| 設定者自己也收通知 | backend、frontend | `GET /auth/line/callback`、`record_organizer_sign_in`、`organizer_signed_in`、`own_record_problem`、`ownRecordNotice`、`OWN_RECORD_TEXTS` | 保留 |  | #257、#434、#488、`src/next_is_you/organizer_recipient.py`、`frontend/src/own-record.ts` | `test_organizer_recipient.py`、`test_organizer_own_record.py`、`test_organizer_sign_in_send_gate.py`、`test_organizer_own_record_journey.py`、`refusal-texts.test.js` | 未反推 |
| 從通知名單移除 | backend、frontend | `GET /api/organizer/recipients`、`POST /api/organizer/recipients/{recipient_id}/withdraw`、`withdraw_recipient`、`withdraw`、`erase_settled_withdrawals`、`membersPanel`、`withdrawMember` | 保留 |  | #19、#134、#239、#257、#430、#488、#244、`GLOSSARY.md`、`src/next_is_you/recipient_lifecycle.py`、`frontend/src/main.ts` | `test_recipient_removal_journeys.py`、`test_organizer_recipient.py`、`test_organizer_roster_journey.py`、`test_line_identity_routes.py`、`test_recipient_withdrawal_race.py`、`test_recipient_lifecycle.py`、`test_pending_invitee.py`、`test_persistence.py`、`test_scheduler_outbox.py`、`test_send_record_failed_step.py`、`test_send_record_guard.py`、`test_organizer_error_codes.py`、`test_request_errors.py`、`test_organizer_own_record.py`、`test_organizer_own_record_journey.py`、`test_organizer_notice.py`、`test_visit_lifecycle.py`、`test_visit_lifecycle_callers.py`、`test_worker_draft_rpc.py`、`test_line_delivery_problems.py`、`test_rehearsal.py`、`test_reminder_kinds.py`、`test_schema.py`、`test_d1_store.py`、`test_held_cleanup.py`、`test_start_match_outcomes.py`、`test_recipient_consent_journeys.py`、`test_organizer_api.py`、`test_local_acceptance.py`、`test_organizer_page.py`、`organizer-api.test.js`、`visit-state.test.js`；逐一對照見 `specs/plans/001-remove-from-recipient-list/test-mapping.md` | 已接手 |
| 放回被移除的設定者 | backend、frontend | `GET /api/organizer/recipients` 的 `withdrawn_organizers`、`POST /api/organizer/withdrawn-organizers/{key}/put-back`、`withdrawn_organizer_list`、`put_back`、`put_back_organizer`、`withdrawnOrganizerRows`、`putBackButton`、`ownRecordNotice` 的加回按鈕、`putBackOrganizer` | 保留 |  | #488、#257、#244、`GLOSSARY.md`、`src/next_is_you/organizer_recipient.py`、`frontend/src/own-record.ts` | `test_organizer_own_record.py`、`test_organizer_own_record_journey.py`、`test_recipient_lifecycle.py`、`test_organizer_recipient.py`、`test_organizer_api.py`、`test_local_acceptance.py`、`test_schema.py`、`test_refusal_catalog.py`；逐一對照見 `specs/plans/002-put-back-organizer/test-mapping.md` | 已接手 |
| 家人自行退出 | backend | `POST /api/recipient/withdraw` | 刪除 | 沒有畫面會呼叫，#19 與 #244 決定不做這個功能。不反推，重構階段才移除程式 | #239、`src/worker.py`、`frontend/src/recipient-consent.ts` 只呼叫 `POST /api/recipient/opt-in` | `test_recipient_withdrawal_race.py`、`test_line_identity_routes.py`、`test_request_errors.py` | 不反推 |
| 移除單筆追蹤的通知對象 | backend、frontend | `DELETE /api/organizer/visits/{visit_id}/recipients/{recipient_id}`、`remove_visit_recipient`、`remove_recipient`、`erase_removed_recipient_events`、`recipientsSummaryMarkup`、`removeVisitRecipient` | 保留 |  | `GLOSSARY.md`、#430、`src/next_is_you/visit_lifecycle.py` | `test_visit_lifecycle.py`、`test_visit_lifecycle_callers.py`、`test_worker_draft_rpc.py`、`test_recipient_removal_journeys.py` | 未反推 |

### 叫號追蹤

| 功能 | 端點 | 入口 | 去留 | 理由 | 依據 | 舊測試 | 狀態 |
|---|---|---|---|---|---|---|---|
| 選擇門診 | backend、frontend | `GET /api/organizer/hospitals`、`capability_of`、`require_registered`、`GET /api/organizer/hospitals/{hospital}/clinics`、`POST /api/organizer/schedule-read` (`picker`)、`list_clinics`、`picker_read`、`clinicSectionMarkup`、`clinicChoice`、`withScheduleRead`、`scheduleReadLabel`、`degradeNotice`、`unpublishedDayNotice` | 保留 |  | ADR 0002、`docs/ADDING-A-HOSPITAL.md`、`src/next_is_you/hospital_registry.py`、#371、ADR 0008、#150、`frontend/src/schedule-window.js` | `test_hospital_registry.py`、`test_picker_stepped_read.py`、`test_schedule_check.py`、`test_picker_read_journeys.py`、`test_local_acceptance_hospital_fallbacks.py`、`schedule-read.test.js`、`schedule-window.test.js` | 未反推 |
| 建立草稿 | backend、frontend | `formMarkup`、`recipientChoices`、`validateForm`、`setupFormErrors`、`createVisit`、`POST /api/organizer/visits`、`create_organizer_draft` | 保留 |  | `GLOSSARY.md`、`frontend/src/setup-form.js`、#24、#45、#115、#128、#150、#277、#370、#437、#457 | `test_organizer_api.py`、`test_organizer_error_codes.py`、`test_line_identity_routes.py`、`test_visit_lifecycle_callers.py`、`test_persistence.py`、`test_worker_draft_rpc.py`、`test_organizer_page.py`、`test_local_acceptance.py`、`test_local_acceptance_hospital_fallbacks.py`、`test_local_acceptance_current_number_only.py`、`test_save_refusal_journey.py`、`test_rehearsal.py`、`setup-form.test.js`、`organizer-api.test.js` | 已接手 |
| 修正草稿 | backend、frontend | `updateVisit`、`getVisitCorrection`、`GET /api/organizer/visits/{visit_id}/correction`、`PATCH /api/organizer/visits/{visit_id}`、`update_draft`、`correct_clinic`、`hasUnsavedFormChanges`、`blockNavigationWithUnsavedChanges`、`hasUnsavedChanges` | 保留 |  | ADR 0009、`GLOSSARY.md`、`frontend/src/setup-form.js`、#11、#115、#128、#137、#280、#359、#370、#394、#457 | `test_organizer_api.py`、`test_visit_lifecycle_callers.py`、`test_attention_reasons_repository.py`、`test_clinic_to_be_chosen.py`、`test_organizer_page.py`、`test_rehearsal.py`、`test_attention_reason_journeys.py`、`setup-form.test.js`、`organizer-api.test.js` | 已接手 |
| 拒絕重複與過期的草稿 | backend、frontend | `POST /api/organizer/visits`、`PATCH /api/organizer/visits/{visit_id}`、`DuplicateVisit`、`duplicateIdOf`、`existingVisitLink`、`isOutOfDate` | 保留 |  | #151、#149 | `test_duplicate_and_stale_visits.py`、`test_duplicate_visit_journeys.py`、`test_save_refusal_journey.py` | 未反推 |
| 開始追蹤 | backend、frontend | `POST /api/organizer/visits/{visit_id}/start`、`POST /api/organizer/schedule-read`、`start_visit`、`start_clinic`、`startVisit`、`startFailureText`、`showDepartedStartFailure`、`startRefusalMessage`、`canRequestStart` | 保留 |  | #146、#172、#367、#368、`src/next_is_you/refusal_catalog.py`、`frontend/src/refusal-texts.js` | `test_start_match_outcomes.py`、`test_start_stepped_read.py`、`test_start_already_active.py`、`test_one_running_visit.py`、`test_send_gate_refusals.py`、`test_start_read_journeys.py`、`test_start_refusal_journeys.py`、`refusal-texts.test.js`、`visit-state.test.js` | 未反推 |
| 追蹤只公布目前號碼的醫院 | backend、frontend | `clinicPreviewMarkup`、`clinicCodePreview`、`currentNumberOnlyNotice`、`POST /api/organizer/visits/{visit_id}/start` | 保留 | 目前沒有已登錄的醫院會走到。排在最後才反推，到時再決定要不要留 | #104、ADR 0003 | `test_local_acceptance_current_number_only.py`、`setup-form.test.js`、`test_current_number_only.py` | 未反推 |
| 停止追蹤 | backend、frontend | `POST /api/organizer/visits/{visit_id}/stop`、`stop_visit`、`request_stop_during_send`、`finalize_stops`、`stopRowMarkup`、`createTwoPress`、`stopVisit`、`offersStop`；代碼：`organizer_stopped` | 保留 |  | #45、#104、#139、#160、#192、#241、#252、#265、#505、ADR 0009、`docs/END-REASONS.md`、`src/next_is_you/visit_lifecycle.py`、`frontend/src/two-press.ts` | `test_stop_routes.py`、`test_visit_lifecycle.py`、`test_visit_lifecycle_callers.py`、`test_persistence.py`、`test_scheduler_outbox.py`、`test_start_stop_during_interruption.py`、`test_send_record_failed_step.py`、`test_send_record_guard.py`、`test_captain_alert.py`、`test_d1_query_budget.py`、`test_current_number_only.py`、`test_send_gate_refusals.py`、`test_one_running_visit.py`、`test_line_delivery_problems.py`、`test_held_cleanup.py`、`test_clinic_quiet.py`、`test_duplicate_and_stale_visits.py`、`test_live_switch.py`、`test_reading_stop.py`、`test_attention_reason_journeys.py`、`test_visit_view.py`、`test_organizer_error_codes.py`、`test_organizer_page.py`、`test_background_repaint.py`、`test_visits_polling.py`、`test_send_interruption_page.py`、`test_organizer_action_error_journeys.py`、`test_rehearsal.py`、`test_local_acceptance.py`、`test_refusal_catalog.py`、`test_visit_ended_migration.py`、`organizer-api.test.js`、`visit-state.test.js`、`dashboard-projection.test.js`、`visits-poller.test.js`、`refusal-texts.test.js`；逐一對照見 `specs/plans/003-stop-visit/test-mapping.md` | 已接手 |
| 自動結束追蹤：看診日期已過 | backend | `end_day_over_visits`、tick 的 `run_lifecycle`、`prepare_tick`、`send_event`；代碼：`day_over` | 保留 |  | ADR 0009、#251、#360、#361、`docs/END-REASONS.md`、`src/next_is_you/visit_lifecycle.py` | `test_visit_lifecycle.py`、`test_visit_lifecycle_callers.py`、`test_persistence.py`、`test_scheduler_outbox.py`、`test_send_record_failed_step.py`、`test_ntuh_read_window.py`、`visit-state.test.js`、`test_rehearsal.py` | 已接手 |
| 自動結束追蹤：看診號碼離開候診名單 | backend | `decide_reminders` 的 `_left_list`、`VisitLifecycle.number_left_list`；代碼：`number_left_list`、`left_list`、`left_list_not_checked_in` | 保留 |  | #169、#136、ADR 0009、`docs/END-REASONS.md`、`src/next_is_you/reminder_decision.py` | `test_number_left_list.py`、`test_reminder_decision.py`、`test_reminder_kinds.py`、`visit-state.test.js` | 已接手 |
| 自動結束追蹤：門診一小時沒有變化 | backend | `ClinicMemory.quiet`、`decide_reminders`、`VisitLifecycle.clinic_quiet`；代碼：`clinic_quiet` | 保留 |  | #138、#507、ADR 0009、`docs/END-REASONS.md`、`src/next_is_you/clinic_memory.py` | `test_clinic_quiet.py`、`test_clinic_memory.py`、`test_ntuh_reader.py`、`visit-state.test.js` | 已接手 |
| 刪除過期資料 | backend | tick 內的 `run_lifecycle`、`delete_expired_drafts`、`delete_expired_visits` | 保留 |  | #117、`src/next_is_you/visit_lifecycle.py` | `test_persistence.py`、`test_held_cleanup.py` | 未反推 |
| 查看追蹤清單 | backend、frontend | `GET /api/organizer/visits`、`organizer_visit_view`、`progress_link`、`/`、`loadDashboard`、`renderDashboard`、`visitCard`、`endedCard`、`projectDashboardVisits`、`listVisits` | 保留 |  | ADR 0009、`GLOSSARY.md`、`src/next_is_you/visit_view.py`、`src/next_is_you/progress_links.py`、`frontend/src/dashboard-projection.js`、`frontend/src/visit-state.js`、#45、#252、#294、#359、#432、#437 | `test_visit_view.py`、`test_organizer_api.py`、`test_cancel_unsupported_messages.py`、`test_reminder_kinds.py`、`test_rehearsal.py`、`test_organizer_page.py`、`dashboard-projection.test.js`、`visit-state.test.js`、`source-link.test.js`、`organizer-api.test.js`、`footer.test.js`、`taipei-day.test.js`、`test_local_acceptance.py` | 已接手 |
| 自動更新追蹤清單 | frontend | `createVisitsPoller`、`pollVisits`、`repaintInBackground`、`captureFieldFocus`、`restoreFieldFocus`、`endComposition` | 保留 |  | `GLOSSARY.md`、`frontend/src/visits-poller.js`、`frontend/src/main.ts`、#182、#192 | `test_visits_polling.py`、`visits-poller.test.js`、`test_background_repaint.py`、`test_organizer_page.py`、`test_rehearsal.py`、`test_member_label_typing.py` | 已接手 |

### 讀取醫院資料

| 功能 | 端點 | 入口 | 去留 | 理由 | 依據 | 舊測試 | 狀態 |
|---|---|---|---|---|---|---|---|
| 讀取看診進度 | backend | `NtuhProgressReader.observe`、`observe_for_start`、tick、`published_start_of` | 保留 |  | #163、#205、ADR 0003、ADR 0006、`docs/NTUH-READER.md`、#181 | `test_ntuh_reader.py`、`test_ntuh_detail.py`、`test_ntuh_detail_reading.py`、`test_ntuh_numbers.py`、`test_ntuh_capture_replay.py`、`test_ntuh_afternoon_replay.py`、`test_ntuh_fields_outside_ophthalmology.py`、`test_hospital_request_log.py`、`test_response_stream.py`、`test_ntuh_read_window.py`、`test_reader_protocols.py` | 未反推 |
| 判定這次讀到的進度能不能用 | backend | `judge_read`；代碼：`no_observation`、`timeout`、`stale_sample`、`untrusted_source`、`scope_mismatch`、`empty_result`、`schema_drift`、`access_denied`、`ambiguous_match`、`invalid_data`、`card_not_found`、`substitute_doctor`、`clinic_not_started` | 保留 |  | #256、`src/next_is_you/read_verdict.py` | `test_read_verdict.py`、`test_read_verdict_boundaries.py`、`test_tick_read_flow.py` | 未反推 |
| 記住已叫最大號與診間狀態 | backend | `ClinicMemory` | 保留 |  | #248、#255、ADR 0003 | `test_clinic_memory.py`、`test_highest_called_proof.py` | 未反推 |
| 核對門診表 | backend | `match_clinic`、`match_today`、`ScheduleCheck`、`ClinicScheduleReader` 的 `advance_rpc`、`forget_rpc`、`answer_rpc`、`recheck_rpc`、`alarm`、`src/reader_worker.py` (任何 HTTP 請求回 404) | 保留 |  | #339、#341、ADR 0006、#342、#365、#366、ADR 0008 | `test_ntuh_clinic_schedule_scan.py`、`test_ntuh_schedule_replay.py`、`test_ntuh_match_clinic.py`、`test_schedule_check.py`、`test_clinic_schedule_unreadable.py`、`test_reader_worker.py`、`test_schedule_page_scan.py`、`test_schedule_page_store.py`、`test_reader_worker_free_plan.py` | 未反推 |
| 暫停讀取醫院 | backend | `stop_reading`、`reading_stop`、`record_reading_refusal`、`POST /api/organizer/hospitals/{hospital}/reading-stop/clear`、`clear_reading_stop` | 保留 |  | #260、#529、`docs/NTUH-READER.md` | `test_reading_stop.py` | 未反推 |

### 進度通知與需要處理

| 功能 | 端點 | 入口 | 去留 | 理由 | 依據 | 舊測試 | 狀態 |
|---|---|---|---|---|---|---|---|
| 每分鐘的檢查 | backend | `Default.scheduled` (cron `*/5 * * * *`)、`SystemSendGate.alarm`、`alarm_tick`、`scheduled_tick`、`ensure_alarm`、`last_tick_at` | 保留 |  | ADR 0005、#455 | `test_tick_read_flow.py`、`test_last_tick.py`、`test_d1_store.py`、`test_d1_query_budget.py` | 未反推 |
| 進度通知規則：已報到的家人 | backend | `decide_reminders`、`reminder_text`；代碼：`checked_in`、`getting_close`、`almost_turn` | 保留 |  | #136、#164、#165、#166、#167、#249、#329、#454、ADR 0003、`GLOSSARY.md`、`src/next_is_you/reminder_decision.py` | `test_reminder_decision.py`、`test_scheduler_outbox.py`、`test_tick_read_flow.py`、`test_ntuh_detail_reading.py`、`test_ntuh_read_window.py`、`test_ntuh_afternoon_replay.py`、`test_not_checked_in_flow.py`、`test_number_left_list.py`、`test_reminder_kinds.py`、`test_start_stop_during_interruption.py`、`test_local_acceptance.py`、`test_rehearsal.py`；逐一對照見 `specs/plans/004-checked-in-reminders/test-mapping.md` | 已接手 |
| 進度通知規則：還沒報到的家人 | backend | `decide_reminders`；代碼：`check_in_soon`、`passed`、`being_seen`、`may_have_been_called`、`check_in_order` | 保留 |  | #136、#166、#167、#329、#454、#487、ADR 0003、`GLOSSARY.md`、`src/next_is_you/reminder_decision.py` | `test_reminder_decision.py`、`test_not_checked_in_flow.py`、`test_may_have_been_called_replay.py`、`test_ntuh_detail_reading.py`、`test_ntuh_afternoon_replay.py`、`test_reminder_kinds.py`；逐一對照見 `specs/plans/005-not-checked-in-reminders/test-mapping.md` | 已接手 |
| 進度通知規則：讀不到看診進度 | backend | `decide_reminders` 的 `unavailable`；代碼：`unavailable` | 保留 |  | #136、#168、#248、`GLOSSARY.md`、`src/next_is_you/reminder_decision.py` | `test_reminder_decision.py`、`test_scheduler_outbox.py`、`test_tick_read_flow.py`、`test_ntuh_reader.py`、`test_ntuh_detail_reading.py`、`test_visit_day_matching.py`、`test_ntuh_read_window.py`；逐一對照見 `specs/plans/006-unavailable-message/test-mapping.md` | 已接手 |
| 進度通知規則：每則只發一次、最多 8 則、取消過時的進度通知 | backend | `commit_reminders`、`owed_events`、`retryable_events` | 保留 |  | #136、#168、#294、#485、`GLOSSARY.md`、`src/next_is_you/reminder_decision.py` | `test_reminder_decision.py`、`test_scheduler_outbox.py`、`test_tick_read_flow.py`、`test_not_checked_in_flow.py`、`test_may_have_been_called_replay.py`、`test_ntuh_detail_reading.py`、`test_visit_day_matching.py`、`test_local_acceptance.py`、`test_cancel_unsupported_messages.py`、`test_reminder_kinds.py`、`test_resend_after_return.py`；逐一對照見 `specs/plans/007-once-cap-and-cancel/test-mapping.md` | 已接手 |
| 傳送與重試 LINE 通知 | backend | `send_event`、`LinePushClient.push_text`、`remaining_messages` | 保留 |  | #137 | `test_line_push.py`、`test_line_delivery_problems.py` | 未反推 |
| 處理需要處理的事項 | backend、frontend | `raise_attention_reason`、`clear_attention_reasons`、`clear_attention_reasons_of_past_months`、`attention_reasons`、`POST /api/organizer/visits/{visit_id}/attention-reasons/{code}/acknowledge`、`acknowledge_attention_reason`、`attentionNotice`、`acknowledgeButton`、`sourceLine`、`acknowledgeAttentionReason`；代碼：`clinic_not_scheduled`、`clinic_cancelled`、`doctor_moved`、`line_monthly_limit`、`line_may_not_have_delivered`、`clinic_to_be_chosen`、`clinic_cards_ambiguous`、`clinic_card_missing`、`clinic_substitute_doctor` | 保留 |  | #393、#394、`src/next_is_you/attention_reasons.py`、#137、#544 | `test_attention_reasons_repository.py`、`test_attention_reason_rules.py`、`test_line_delivery_journeys.py`、`test_visit_day_reason_journeys.py`、`test_attention_reason_journeys.py` | 未反推 |
| 每日複查 | backend | tick、`visits_due_for_recheck`、`recheck_clinic`、`RecheckJobs` | 保留 |  | #343、#369、#394 | `test_daily_recheck.py`、`test_recheck_window.py`、`test_recheck_retry.py`、`test_recheck_stepped_read.py`、`test_recheck_attention_reasons.py` | 未反推 |
| 門診表公布後請設定者選擇門診 | backend | tick、`recheck_roster` | 保留 |  | #150、#526 | `test_clinic_to_be_chosen.py` | 未反推 |
| 門診確認看不成時退回草稿 | backend | `confirmed_mismatch`、`return_to_draft` | 保留 |  | #483、ADR 0009 | `test_running_visit_recheck.py`、`test_confirmed_mismatch.py` | 未反推 |
| 看診當天核對門診與改診間通知 | backend | tick、`recheck_today`、`match_live_list`、`mark_visit_day_checked`、`moved_text`；代碼：`moved_today` | 保留 |  | #484、#525、`docs/NTUH-READER.md`、#545 | `test_visit_day_check.py`、`test_visit_day_live_list.py`、`test_visit_day_moved.py` | 未反推 |
| 看診當天的代診與找不到門診 | backend | tick、`record_card_finding` | 保留 |  | #135、#330、#544 | `test_visit_day_card_reasons.py`、`test_visit_day_matching.py`、`test_clinic_not_started_reason.py` | 未反推 |
| 給設定者的 LINE 通知 | backend | tick、`OrganizerNotices.queue`、`notice_text`；代碼：`first_notice`、`final_notice` | 保留 |  | #527、#528 | `test_organizer_notice.py`、`test_final_notice.py` | 未反推 |

### 服務狀態

| 功能 | 端點 | 入口 | 去留 | 理由 | 依據 | 舊測試 | 狀態 |
|---|---|---|---|---|---|---|---|
| 門診最長沒有變化的紀錄 | backend | `longest_no_change`、`VisitLifecycle` 結束追蹤時寫入 `no_change_records`、`docs/HTTPS-SERVICE.md` 的查詢 | 保留 |  | #509、`docs/HTTPS-SERVICE.md`、`src/next_is_you/clinic_memory.py` | `test_clinic_quiet.py`、`test_clinic_memory.py` | 未反推 |
| 暫停與恢復發送 | backend、frontend | `interrupt_send`、`scheduled_tick`、`send_interruption_rpc`、`POST /api/organizer/scheduler/recovery-hold`、`POST /api/organizer/scheduler/resume`、`hold_for_reconciliation`、`resume_after_reconciliation`、`/?panel=paused-service`、`createPausedPanel`、`pausedSummaryMarkup`、`paintPausedPanel`、`resumeSending`、`GET /api/organizer/scheduler/status`、`scheduler_status`、`paintServiceStatus`、`serverState` | 保留 |  | ADR 0007、#259、#264、#446、#505、#238、#425、`frontend/src/paused-panel.ts`、`NOTICE_TEXTS`、`docs/NTUH-READER.md`、`docs/HTTPS-SERVICE.md` | `test_paused_service.py`、`test_send_record_guard.py`、`test_send_record_failed_step.py`、`test_start_stop_during_interruption.py`、`test_held_service.py`、`test_captain_only_sending.py`、`test_held_service_runtime.py`、`test_local_acceptance.py`、`test_send_interruption_page.py`、`test_pre_live_read_journey.py`、`test_reading_stop.py`、`test_organizer_page.py` | 未反推 |
| 給服務負責人的 LINE 警示 | backend | `send_captain_alert`、`alert_text`、`paused_service_link`；代碼：`captain_alert` | 保留 |  | #240、#423 | `test_captain_alert.py`、`test_reading_stop.py` | 未反推 |
| 開通前不讀取也不發送 | backend | `committed_live`、`may_send`、`LINE_BOT_BASIC_ID`、`WorkersLineBotInfoClient.basic_id` | 保留 |  | #237、`docs/PRE-LIVE-CHECKLIST.md` | `test_live_switch.py`、`test_held_service.py` | 未反推 |
| 上線前試讀 | backend、frontend | `POST /api/organizer/pre-live-read` (`detail`)、`PreLiveRead.start`、`POST /api/organizer/pre-live-read` (`schedule`)、`POST /api/organizer/schedule-read` (`pre_live`)、`POST /api/organizer/pre-live-read/finish`、`start_schedule`、`finish_schedule`、`preLivePanel`、`preLiveResult`、`runPreLiveScheduleRead`、`PRE_LIVE_OUTCOME_TEXTS` | 保留 | Staging 上線前還會用到，Production 上線後再決定 | #426、#427 | `test_pre_live_read.py`、`test_pre_live_schedule_read.py`、`test_pre_live_read_journey.py`、`pre-live-schedule.test.js` | 未反推 |

## 不是產品功能的入口

不寫 `.feature`。

| 入口 | 用途 | 舊測試 |
|---|---|---|
| `GET /api/healthz` | 部署後檢查服務是否活著 | `test_worker.py`、`test_worker_startup.py` |
| `GET /{path:path}`、`POST /api/{path:path}`、`PUT /api/{path:path}`、`PATCH /api/{path:path}`、`DELETE /api/{path:path}` | 提供網頁檔案，拒絕不存在的 API | `test_worker.py` |
| `POST /__niy006_test/{operation}` | 本機測試的控制入口，新測試會使用它 | `test_local_test_runtime.py`、`test_local_acceptance.py` |
| `npm run dev:local`、`npm run dev:rehearsal`、本機合成測試登入按鈕 | 本機開發與人工排演 | `test_local_acceptance.py`、`test_rehearsal.py` |
| `src/next_is_you/source_samples.py` | 新光樣本的離線解析，正式執行不會用到，樣本也不是真實擷取的。重構開始時先刪除程式與測試；新光的查證紀錄在 #44 | `test_source_samples.py` |

## 不轉成 BDD 的測試

只列開發與部署工具、資料庫結構與測試基礎設施。解讀醫院頁面、執行環境與平台限制的測試都歸到功能，接手時再判斷：使用者看得到差別的行為寫成 `.feature`，無法寫成業務語言的資料庫結構檢查留在 pytest。

| 類別 | 測試檔 |
|---|---|
| 資料庫結構與遷移 | `test_schema.py`、`test_hospital_migration.py`、`test_visit_day_reasons_migration.py`、`test_visit_ended_migration.py`、`test_attention_reason_migration.py`、`test_migration_rehearsal_0011_0012.py`、`test_migration_rehearsal_compare.py`、`test_migration_rehearsal_seeds.py`、`test_check_migrations.py` |
| CI 與部署 | `test_check_ci_diff.py`、`test_cloudflare_usage.py`、`test_delivery_state.py`、`test_docs_only_push.py`、`test_environment_isolation.py`、`test_live_config.py`、`test_live_rollback.py`、`test_reader_worker_deploy.py`、`test_run_titles.py`、`test_workflow_supply_chain.py`、`test_pr_body_gate.py`、`test_pr_screenshots.py`、`test_pr_title_gate.py` |
| 開發工具 | `test_check_test_hygiene.py`、`test_run_with_timeout.py`、`test_tick_acceptance.py`、`test_worktree_bootstrap.py`、`test_worktree_guard.py` |
| 檢查原始碼的寫法，不執行產品行為 | `test_frontend_hospital_free.py`、`test_refusal_catalog.py`、`test_screen_words.py` |
| 測試基礎設施 | `test_local_worker.py`、`test_local_test_runtime.py`、`test_taipei_time.py` |

## 疑似 bug 與已知問題

不寫成 `Rule`。上線前已經知道的 bug 要在上線前修完，什麼時候修、怎麼修見 `AGENTS.md` 的「While the adoption lasts」。

| 問題 | 怎麼發現的 | 追蹤 |
|---|---|---|
| 從通知名單移除唯一的通知對象後，追蹤仍是追蹤中，沒有人會收到通知，還佔住唯一的執行名額 | 用測試替身重現過 | #244 |
| LINE 回 400 時只送一次就失敗，恢復後不補送，卡片也沒有警示。429 流量限制走同一條程式路徑 | 在 repo 外的腳本重現過 | 還沒有 Issue |
| 未報到但已列在「預計叫號」的人，在已叫最大號無法確認時收不到任何進度通知 | 在 repo 外的腳本重現過 | 還沒有 Issue |
| 停止時只儲存到一半，畫面說「操作未完成」，但追蹤會在下一分鐘結束 | 反推「停止追蹤」時讀程式 | 還沒有 Issue |
| 停止失敗時，畫面叫人重新載入，其實可以直接再按一次 | 反推「停止追蹤」 | 還沒有 Issue |
| 上線前試讀被醫院拒絕時，畫面說「今天不再讀同一科別與診次」，實際上整家醫院都暫停讀取，直到服務負責人清除 | 只讀過程式 | 還沒有 Issue |
| 有多位設定者時，每一位都顯示成「設定者（你）」 | 只讀過程式 | #244 |
| 讀不到看診進度的 LINE 通知沒有說原因 | 對照 `GLOSSARY.md` 與程式 | #400 |
| 暫停讀取醫院時，「暫停中的服務」不會顯示，也沒有清除按鈕 | 對照 `GLOSSARY.md` 與程式 | #530 |
| `GLOSSARY.md` 寫了問題解除時的通知 (`recovery_notice`)，程式沒有任何地方會送出 | 搜尋程式 | 還沒有 Issue |
| 看診當天的門診清單，要上午、下午、夜間都讀到門診卡片才會列出；有一段沒有卡片，整份就不能用。沒有夜診的日子可能選不到診，也開始不了追蹤 | 用合成的回應確認過；醫院對沒有門診的時段實際回什麼，還沒確認 | 還沒有 Issue |
| 建立草稿時，任何資料庫錯誤都會顯示成「通知對象已無法接收 LINE 通知」，讓人以為是選錯人 | 只讀過程式 | 還沒有 Issue |
| 畫面有幾處直接寫死「臺大」，增加第二家醫院時會顯示錯的院名 | 只讀過程式 | 還沒有 Issue |
| 被移出通知名單的設定者用邀請連結確認加入後，以家人身分回到名單並實際收到進度通知，畫面仍說「不會收到 LINE 通知」(使用者判定是 bug) | 反推「從通知名單移除」時在本機執行確認 | 還沒有 Issue |
| 從通知名單移除失敗時，畫面叫人重新載入，其實可以直接再按一次 (使用者判定是 bug) | 反推「從通知名單移除」時在本機執行確認 | 還沒有 Issue |
| 追蹤卡片的訊息傳送結果只算第一位通知對象，兩位各收到一則時顯示 1 則 | 反推「從通知名單移除」時在本機執行確認 | #489 |
| 修正草稿時選到已經移出通知名單的人，畫面說「這筆追蹤的狀態已經變了」，其實是這個人不能收通知；建立草稿時說的是正確原因 | 用測試替身重現過 | 還沒有 Issue |
| 把移出的設定者加回失敗時，畫面叫人重新載入，其實可以直接再按一次 (使用者判定是 bug) | 反推「放回被移除的設定者」時在本機執行確認 | 還沒有 Issue |
| 被移出的設定者用邀請連結回到通知名單後，服務負責人仍看到他列為「已移出」，同一個人同時出現在名單上 (和「用邀請連結確認加入」那一項同一個原因) | 反推「放回被移除的設定者」時在本機執行確認 | 還沒有 Issue |
| 移出兩位以上其他設定者時，每一列都叫「其他設定者」，服務負責人分不出要加回哪一位 | 反推「放回被移除的設定者」時在本機執行確認 | 還沒有 Issue；「其他設定者」這個稱呼是 #244 決定的 |
| 現在的移除一批寫完停用與刪除。以後若讓紀錄停用但先不刪除，要先寫下規則：停用的人收不到進度通知、不能按確認加入、重新登入不回到名單，有結果後刪除紀錄且不動受邀者 | 接手「從通知名單移除」的舊測試時發現這些狀態現在做不出來 | 還沒有 Issue |
| 放回只刪掉移出紀錄。以後若讓停用的舊紀錄留到放回之後，要先寫下規則：舊紀錄不能因登入恢復、也不能帶回舊追蹤，刪除後的下一次登入才建立新紀錄，在那之前設定者看到的是查不到好友狀態 | 接手「放回被移除的設定者」的舊測試時發現這個狀態現在做不出來 | 還沒有 Issue |
| 要停止的追蹤已經刪除時，畫面說「找不到這筆追蹤，請重新載入。」，其實頁面已重新讀過，不必再重新載入 (和「停止失敗時叫人重新載入」同一個原因) | 反推「停止追蹤」時在本機執行確認 | 還沒有 Issue |
| 依報到順序看診的診，開始叫號後目前燈號變成空白時，仍會發已報到的進度通知，例如「快輪到了，請回到診間門口等候」；號碼順序的診不會。#136 (2026-11-22) 已決定空白時都不發，恢復後再依當時人數發 (使用者判定是 bug) | 反推「進度通知規則：已報到的家人」時，用改成空白的擷取資料在本機執行確認；醫院實際會不會這樣顯示，還沒擷取到 | 還沒有 Issue |
| 依報到順序看診的診，已報到的看診號碼已經列在預計叫號，但不知道診間看到報到順序幾號時，什麼通知都收不到。#136、#167 已決定要通知快輪到了；通知裡不寫報到順序 (使用者判定是 bug) | 反推「進度通知規則：已報到的家人」時，用擷取到的骨科 02診與內科 10診資料在本機執行確認 | 還沒有 Issue |
| 建立或修正草稿寫到一半失敗時，資料只存了一部分。建立時留下只有部分通知對象的草稿，畫面卻說通知對象不能收通知，再按一次又說已經有同一筆；修正時新的門診與看診號碼已經存下，通知對象還是舊的 | 反推「建立草稿」「修正草稿」時，在 repo 外的腳本重現過 | 還沒有 Issue |
| 儲存草稿失敗時，畫面叫人重新載入，其實可以直接再按一次，重新載入反而會清掉填好的內容 (和「停止失敗時叫人重新載入」同一個原因) | 反推「建立草稿」時在本機執行確認 | 還沒有 Issue |
| 現在只有一家支援的醫院，修正草稿不能換醫院。以後支援第二家時，要先寫下規則：換醫院後不再列出原門診的問題，也算還沒儲存的內容 | 接手「修正草稿」的舊測試時發現這個狀態現在做不出來 | 還沒有 Issue |
| 現在移出通知名單會一併移出草稿，所以沒有人可以選時，草稿也沒有通知對象。以後若讓草稿留著不能收通知的人，要先寫下規則：表單沒有人可以選時，不算有還沒儲存的內容 | 接手「修正草稿」的舊測試時發現這個狀態現在做不出來 | 還沒有 Issue |
| 看診日期打到一半，停下超過 1 秒時，如果追蹤剛好有變化，自動更新會清掉還沒打完的日期 | 反推「自動更新追蹤清單」時在本機執行確認 | 還沒有 Issue |
| 讀取看診進度失敗時，卡片的「最近檢查」仍改成失敗的時間，已叫最大號卻是上次讀到的；還沒檢查過的草稿也說「來源暫不可用」 | 反推「查看追蹤清單」時在本機執行確認 | #489 |
| 追蹤結束時取消、從來沒有送出的進度通知，仍算在卡片「發出」的則數裡 | 反推「查看追蹤清單」時讀程式 | #489 |
| 現在只有一家支援的醫院，它有固定的官方網址。以後支援沒有官方網址的醫院時，要先寫下規則：卡片說明來源連結尚未提供，不安全的網址也不能點 | 接手「查看追蹤清單」的舊測試時發現這個狀態現在做不出來 | 還沒有 Issue |
