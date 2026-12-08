"""The one catalog of every code the organizer can be shown for a visit problem.

Start refusals map a wire code to the HTTP status the organizer API answers
with. Attention reasons are the codes a visit carries while it needs the
organizer's attention; none exist yet (#144 adds them). Source-read reasons are
a third family: why the latest read of a visit was or was not usable. End
reasons are a fourth: why an ended visit ended, each with its own organizer
sentence and no action (#363). No code name appears in two kinds. The
frontend keeps one text map keyed by the same codes, and `tests/test_refusal_catalog.py` fails
when the two drift apart.
"""

from enum import StrEnum
from types import MappingProxyType


class RefusalCode(StrEnum):
    """Every code the send gate or the worker can refuse Start or Stop with."""

    VISIT_NOT_FOUND = "visit_not_found"
    INVALID_LIFECYCLE_STATE = "invalid_lifecycle_state"
    ANOTHER_VISIT_RUNNING = "another_visit_running"
    OBSERVATION_UNAVAILABLE = "observation_unavailable"
    OBSERVATION_STALE = "observation_stale"
    OBSERVATION_SCOPE_MISMATCH = "observation_scope_mismatch"
    OBSERVATION_UNTRUSTED = "observation_untrusted"
    OBSERVATION_INVALID = "observation_invalid"
    CLINIC_AMBIGUOUS = "clinic_ambiguous"
    INELIGIBLE_RECIPIENTS = "ineligible_recipients"
    SCHEDULER_HELD = "scheduler_held"
    VISIT_DATE_PAST = "visit_date_past"
    DOCTOR_NOT_SCHEDULED = "doctor_not_scheduled"
    SESSION_NOT_OFFERED = "session_not_offered"
    SCHEDULE_UNAVAILABLE = "schedule_unavailable"
    SCHEDULE_READ_UNFINISHED = "schedule_read_unfinished"
    VISIT_DATE_OUT_OF_SCHEDULE_WINDOW = "visit_date_out_of_schedule_window"
    START_ON_VISIT_DAY_ONLY = "start_on_visit_day_only"
    HOSPITAL_CANNOT_FIND_CLINIC = "hospital_cannot_find_clinic"
    HOSPITAL_PAGE_UNREACHABLE = "hospital_page_unreachable"
    SERVICE_UNAVAILABLE = "service_unavailable"
    # Captain-only refusals (#238). Not Start refusals: #143 gives them texts.
    NOT_CAPTAIN = "not_captain"
    CAPTAIN_NOT_CONFIGURED = "captain_not_configured"


# The worker also answers `service_unavailable` when the gate is missing, so it
# is a Start refusal the organizer can see too.
START_REFUSAL_FALLBACK = RefusalCode.SERVICE_UNAVAILABLE

START_REFUSAL_CODES = MappingProxyType(
    {
        RefusalCode.VISIT_NOT_FOUND: 404,
        RefusalCode.INVALID_LIFECYCLE_STATE: 409,
        RefusalCode.ANOTHER_VISIT_RUNNING: 409,
        RefusalCode.OBSERVATION_UNAVAILABLE: 503,
        RefusalCode.OBSERVATION_STALE: 409,
        RefusalCode.OBSERVATION_SCOPE_MISMATCH: 409,
        RefusalCode.OBSERVATION_UNTRUSTED: 409,
        RefusalCode.OBSERVATION_INVALID: 409,
        RefusalCode.CLINIC_AMBIGUOUS: 409,
        RefusalCode.INELIGIBLE_RECIPIENTS: 409,
        RefusalCode.SCHEDULER_HELD: 503,
        RefusalCode.VISIT_DATE_PAST: 409,
        RefusalCode.DOCTOR_NOT_SCHEDULED: 409,
        RefusalCode.SESSION_NOT_OFFERED: 409,
        RefusalCode.SCHEDULE_UNAVAILABLE: 503,
        RefusalCode.SCHEDULE_READ_UNFINISHED: 503,
        RefusalCode.VISIT_DATE_OUT_OF_SCHEDULE_WINDOW: 409,
        RefusalCode.START_ON_VISIT_DAY_ONLY: 409,
        RefusalCode.HOSPITAL_CANNOT_FIND_CLINIC: 409,
        RefusalCode.HOSPITAL_PAGE_UNREACHABLE: 503,
        START_REFUSAL_FALLBACK: 503,
    }
)

# The attention reasons a visit can carry, in the order they are shown (#130).
# The one place that order lives.
ATTENTION_REASON_PRIORITY: tuple[str, ...] = ()

ATTENTION_REASONS: frozenset[str] = frozenset(ATTENTION_REASON_PRIORITY)


class SourceReadStatus(StrEnum):
    """How the latest read of a visit went, as stored on the visit."""

    USABLE = "usable"
    UNAVAILABLE = "unavailable"
    STALE = "stale"
    UNTRUSTED = "untrusted"
    SCOPE_MISMATCH = "scope_mismatch"
    INVALID = "invalid"


class SourceReadReason(StrEnum):
    """Why the latest read of a visit has its status.

    The one list: `set_source_read` validates against it, `check_migrations.py`
    compares it with the visits table's CHECK, and the frontend text map and
    `organizer-api.d.ts` must name the same values.
    """

    NONE = "none"
    NO_OBSERVATION = "no_observation"
    TIMEOUT = "timeout"
    STALE_SAMPLE = "stale_sample"
    UNTRUSTED_SOURCE = "untrusted_source"
    SCOPE_MISMATCH = "scope_mismatch"
    EMPTY_RESULT = "empty_result"
    SCHEMA_DRIFT = "schema_drift"
    ACCESS_DENIED = "access_denied"
    AMBIGUOUS_MATCH = "ambiguous_match"
    INVALID_DATA = "invalid_data"
    CARD_NOT_FOUND = "card_not_found"
    SUBSTITUTE_DOCTOR = "substitute_doctor"
    CLINIC_NOT_STARTED = "clinic_not_started"


SOURCE_READ_STATUSES: frozenset[str] = frozenset(m.value for m in SourceReadStatus)
SOURCE_READ_REASONS: frozenset[str] = frozenset(m.value for m in SourceReadReason)


class EndReason(StrEnum):
    """Why a visit ended, for the end reasons that have an organizer sentence.

    The visits table's CHECK also admits `number_left_list` (#169),
    `clinic_quiet` (#138) and `recipients_removed` (#244); each joins this list
    with its sentence in the frontend text map.
    """

    ORGANIZER_STOPPED = "organizer_stopped"
    DAY_OVER = "day_over"


END_REASONS: frozenset[str] = frozenset(m.value for m in EndReason)


class ConfirmedMismatch(StrEnum):
    """The attention reasons that say the hospital confirms a clinic cannot happen.

    Also the cancel causes of the messages a return to draft cancels (#148). #394
    raises them and adds them to `ATTENTION_REASONS` with their texts.
    """

    NOT_SCHEDULED = "clinic_not_scheduled"
    CANCELLED = "clinic_cancelled"
    MOVED = "doctor_moved"


CONFIRMED_MISMATCHES: frozenset[str] = frozenset(m.value for m in ConfirmedMismatch)
