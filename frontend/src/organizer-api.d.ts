export type Hospital = string;
export type Session = "morning" | "afternoon" | "evening";
export type SourceCapability = "full_schedule" | "current_number_only" | "unsupported";
export type EndReason = "organizer_stopped" | "day_over" | "number_left_list" | "clinic_quiet" | "recipients_removed";
export type VisitState = "draft" | "active" | "stopping" | "ended";

export interface SupportedDepartment {
  code: string;
  display_name: string;
}

export interface HospitalCatalogEntry {
  hospital: Hospital;
  display_name: string;
  capability: SourceCapability;
  source_url: string | null;
  clinic_code_labels: string[];
  // The sessions offered without the schedule listing them. A session the
  // hospital only offers where its published schedule lists it (the evening)
  // is not here; the roster names it when the schedule does.
  sessions: Session[];
  departments: SupportedDepartment[];
}

export interface ClinicOption {
  session: Session;
  room: string;
  doctor: string;
  clinic_type: string;
  clinic_code: string;
  // Written by the hospital's reader and shown as given: the dropdown text,
  // and every labelled field the hospital publishes for the clinic.
  label: string;
  details: ClinicDetail[];
}

export interface ClinicDetail {
  label: string;
  value: string;
}

export interface ClinicRoster {
  available: boolean;
  reason: string;
  clinics: ClinicOption[];
  // The sessions the published schedule lists for the day, when it says.
  offered_sessions?: Session[];
  // True when a clinic of that day on the hospital's schedule did not read, so
  // `clinics` may lack a doctor the hospital lists.
  incomplete?: boolean;
  // Present when the day is not yet published: the last day the hospital's
  // clinic schedule covers, and when the hospital says the day will be added.
  schedule_end?: string | null;
  release_time?: string | null;
  // Set by the page, never by the backend: the request for the day's clinics
  // failed, and this is what the picker says about it.
  failure_text?: string;
  // When the stored read behind the answer was made (#344 shows it).
  schedule_read_at?: string;
}
export type SourceReadStatus = "usable" | "unavailable" | "stale" | "untrusted" | "scope_mismatch" | "invalid";
export type SourceReadReason = "none" | "no_observation" | "timeout" | "stale_sample" | "untrusted_source" | "scope_mismatch" | "empty_result" | "schema_drift" | "access_denied" | "ambiguous_match" | "invalid_data" | "card_not_found" | "substitute_doctor" | "clinic_not_started";

export interface Recipient {
  id: string;
  display_name: string;
  // The recipient record of a signed-in organizer (#257). It has no name; the
  // entry is found by this role, so a family member called 設定者 is never it.
  is_organizer?: boolean;
  // What a visit's card (#252) or the recipient list offers for them, decided
  // by the backend.
  actions?: "remove"[];
}

export type OwnRecordProblem = "check_failed" | "not_friend" | "never_verified" | "withdrawn";

// An organizer the captain may put back; `key` stands in for their LINE ID.
export interface WithdrawnOrganizer { key: string; is_self: boolean }

export interface AttentionReason {
  code: string;
  // What the reason's text names, for a reason whose text names anything.
  detail: { room?: string; session?: string; recipient?: string } | null;
  // What the organizer can do about it, as the backend says.
  actions: "acknowledge"[];
}

export interface OrganizerVisit {
  id: string;
  hospital: Hospital;
  date: string;
  department_code: string;
  // Null while the clinic is still to be chosen.
  clinic_code: string | null;
  // The clinic as the picker named it, the session aside; the code as stored
  // when it cannot be split that way.
  clinic_picker_name: string | null;
  session: "morning" | "afternoon" | "evening";
  state: VisitState;
  // Moves when the draft changes, so an action on an older one is refused.
  version: number;
  // When an ended visit will be deleted; null before it ends.
  delete_after: string | null;
  // What the card offers, decided by the backend (#252).
  actions: ("edit" | "start" | "stop")[];
  end_reason?: EndReason | null;
  patient_number?: number;
  observation: { highest_called: number | null; checked_at: string | null };
  source_read: { status: SourceReadStatus; reason: SourceReadReason };
  notification: { count: number; accepted: number; issues: number };
  recipients: Recipient[];
  source_url?: string;
  // Why the visit needs attention, in the order to show.
  attention_reasons: AttentionReason[];
}

export interface VisitInput {
  hospital: Hospital;
  date: string;
  department_code: string;
  // Null saves the draft with its clinic to be chosen.
  clinic_code: string | null;
  session: OrganizerVisit["session"];
  patient_number: number;
  recipient_ids: string[];
}

export class OrganizerApiError extends Error {
  status: number;
  code: string;
  visitDate: string | null;
  doctor: string | null;
  room: string | null;
  session: string | null;
  visitId: string | null;
  visitsEnded: VisitEndedByRemoval[] | null;
  // Null unless the visit was out of date.
  attentionReasons: AttentionReason[] | null;
  // Set when Start refuses a day the hospital has not published yet.
  scheduleEnd: string | null;
  releaseTime: string | null;
}

export function listRecipients(options?: object): Promise<{ recipients: Recipient[]; own_record?: OwnRecordProblem | null; withdrawn_organizers?: WithdrawnOrganizer[] }>;
// One paused service; the reason and start time are sent to the captain only.
export interface PausedService {
  notice: "send_interrupted";
  reason_text?: string;
  started_at?: string | null;
}

export function listVisits(options?: object): Promise<{ visits: OrganizerVisit[]; is_captain?: boolean; paused_services?: PausedService[] }>;
export function resumeSending(options?: object): Promise<null>;
export function listHospitals(options?: object): Promise<{ hospitals: HospitalCatalogEntry[] }>;
// Without a stored read of the day the answer is only `schedule_read`: the page to step (#371).
export function listClinics(hospital: string, department: string, date: string, options?: object): Promise<ClinicRoster & { schedule_read?: ScheduleReadTarget }>;
export function getVisitCorrection(id: string, version: number, options?: object): Promise<{ patient_number: number }>;
export function createVisit(input: VisitInput, options?: object): Promise<{ id: string; state: "draft" }>;
export function updateVisit(id: string, input: VisitInput & { version: number }, options?: object): Promise<{ id: string; state: "draft" }>;
export interface ScheduleReadTarget { hospital: string; department_code: string; since: string; for?: "picker" }
// A Start that has to wait for the clinic schedule answers with what to read.
export interface StartResult { state: "active" | "draft"; schedule_read?: ScheduleReadTarget }
export function startVisit(id: string, version: number, options?: object): Promise<StartResult>;
export function stepScheduleRead(target: ScheduleReadTarget, options?: object): Promise<{ read: string }>;
export function stopVisit(id: string, options?: object): Promise<{ state: "stopping" | "ended" }>;
export function removeVisitRecipient(visitId: string, recipientId: string, options?: object): Promise<null>;
export function createInvitation(memberLabel: string, options?: object): Promise<{ invitation_url: string; expires_at: string }>;
export function putBackOrganizer(key: string, options?: object): Promise<null>;
export interface VisitEndedByRemoval {
  visit_id: string;
  date: string;
  department_name: string;
  room: string;
  reason: "only_recipient" | "others_cannot_receive";
}
export function withdrawMember(recipientId: string, options?: { confirmedVisitIds?: string[] }): Promise<{ ended_visit_ids: string[] }>;
export function signOut(options?: object): Promise<null>;

export interface PreLiveReadChoice { department_code: string; session: "morning" | "afternoon" | "evening" }
// What the captain's page timed of a stepped schedule read (#427).
export interface PreLiveReadFigures { total_ms: number; steps: number; median_ms: number; slowest_ms: number }
export interface PreLiveReadRecord extends Partial<PreLiveReadFigures> {
  // Absent on a detail page read.
  page?: "schedule";
  department_code: string;
  // Null for a schedule page, which covers every session.
  session: PreLiveReadChoice["session"] | null;
  outcome: string;
  started_at: string;
  // Only while a run its page finished waits for the reader object to end it.
  finished_at?: string;
  // Only on the answer to a start that has steps to drive.
  schedule_read?: ScheduleReadTarget;
}
export interface PreLiveRead {
  // False once the environment is live, or where no real hospital may be read.
  available: boolean;
  departments: SupportedDepartment[];
  sessions: PreLiveReadChoice["session"][];
  schedule_department: SupportedDepartment;
  last: PreLiveReadRecord | null;
}
export function acknowledgeAttentionReason(visitId: string, code: string, detail: AttentionReason["detail"], options?: object): Promise<{ attention_reasons: AttentionReason[] }>;
export function getSchedulerStatus(options?: object): Promise<{ pre_live_read?: PreLiveRead }>;
export function startPreLiveRead(choice: PreLiveReadChoice | { page: "schedule" }, options?: object): Promise<PreLiveReadRecord>;
export function finishPreLiveRead(since: string, figures: PreLiveReadFigures, options?: object): Promise<PreLiveReadRecord>;
