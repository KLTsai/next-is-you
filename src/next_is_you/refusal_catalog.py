"""The one catalog of every code the organizer can be shown for a visit problem.

Start refusals map a wire code to the HTTP status the organizer API answers
with. Attention reasons are the codes a visit carries while it needs the
organizer's attention. Source-read reasons are
a third family: why the latest read of a visit was or was not usable. End
reasons are a fourth: why an ended visit ended, each with its own organizer
sentence and no action (#363). Pre-live read outcomes are a fifth: how the
captain's one read went (#426). Request errors, a sixth kind, are the codes any
organizer API call can return; they live in `request_errors.py` (#428), and
Start looks codes up in both. Notices are a seventh: environment state the page
says in its own places, not stored on a visit and with no action (#160). No code
name appears in two kinds. The
frontend keeps one text map keyed by the same codes, and `tests/test_refusal_catalog.py` fails
when the two drift apart.
"""

from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType


class RefusalCode(StrEnum):
    """Every code only Start refuses with."""

    ANOTHER_VISIT_RUNNING = "another_visit_running"
    OBSERVATION_UNAVAILABLE = "observation_unavailable"
    OBSERVATION_STALE = "observation_stale"
    OBSERVATION_SCOPE_MISMATCH = "observation_scope_mismatch"
    OBSERVATION_UNTRUSTED = "observation_untrusted"
    OBSERVATION_INVALID = "observation_invalid"
    CLINIC_AMBIGUOUS = "clinic_ambiguous"
    INELIGIBLE_RECIPIENTS = "ineligible_recipients"
    VISIT_DATE_PAST = "visit_date_past"
    # The draft was saved without a clinic (#150).
    CLINIC_NOT_CHOSEN = "clinic_not_chosen"
    DOCTOR_NOT_SCHEDULED = "doctor_not_scheduled"
    # The doctor is on the clinic schedule that day, in another room or session.
    CLINIC_COMBO_MISMATCH = "clinic_combo_mismatch"
    # The clinic schedule marks the clinic cancelled (停診, 颱風停診).
    CLINIC_CANCELLED_AT_START = "clinic_cancelled_at_start"
    SESSION_NOT_OFFERED = "session_not_offered"
    SCHEDULE_UNAVAILABLE = "schedule_unavailable"
    SCHEDULE_READ_UNFINISHED = "schedule_read_unfinished"
    VISIT_DATE_OUT_OF_SCHEDULE_WINDOW = "visit_date_out_of_schedule_window"
    START_ON_VISIT_DAY_ONLY = "start_on_visit_day_only"
    # The product already decided today that this clinic ended (#138).
    CLINIC_LOOKS_ENDED = "clinic_looks_ended"
    HOSPITAL_CANNOT_FIND_CLINIC = "hospital_cannot_find_clinic"
    HOSPITAL_PAGE_UNREACHABLE = "hospital_page_unreachable"
    # A reading stop holds the hospital: a refusal, or a redirect until midnight.
    HOSPITAL_READING_STOPPED = "hospital_reading_stopped"
    HOSPITAL_READING_PAUSED_TODAY = "hospital_reading_paused_today"


START_REFUSAL_CODES = MappingProxyType(
    {
        RefusalCode.ANOTHER_VISIT_RUNNING: 409,
        RefusalCode.OBSERVATION_UNAVAILABLE: 503,
        RefusalCode.OBSERVATION_STALE: 409,
        RefusalCode.OBSERVATION_SCOPE_MISMATCH: 409,
        RefusalCode.OBSERVATION_UNTRUSTED: 409,
        RefusalCode.OBSERVATION_INVALID: 409,
        RefusalCode.CLINIC_AMBIGUOUS: 409,
        RefusalCode.INELIGIBLE_RECIPIENTS: 409,
        RefusalCode.VISIT_DATE_PAST: 409,
        RefusalCode.CLINIC_NOT_CHOSEN: 409,
        RefusalCode.DOCTOR_NOT_SCHEDULED: 409,
        RefusalCode.CLINIC_COMBO_MISMATCH: 409,
        RefusalCode.CLINIC_CANCELLED_AT_START: 409,
        RefusalCode.SESSION_NOT_OFFERED: 409,
        RefusalCode.SCHEDULE_UNAVAILABLE: 503,
        RefusalCode.SCHEDULE_READ_UNFINISHED: 503,
        RefusalCode.VISIT_DATE_OUT_OF_SCHEDULE_WINDOW: 409,
        RefusalCode.START_ON_VISIT_DAY_ONLY: 409,
        RefusalCode.CLINIC_LOOKS_ENDED: 409,
        RefusalCode.HOSPITAL_CANNOT_FIND_CLINIC: 409,
        RefusalCode.HOSPITAL_PAGE_UNREACHABLE: 503,
        RefusalCode.HOSPITAL_READING_STOPPED: 503,
        RefusalCode.HOSPITAL_READING_PAUSED_TODAY: 503,
    }
)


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

    The visits table's CHECK also admits `recipients_removed` (#244), which joins
    this list with its sentence in the frontend text map.
    """

    ORGANIZER_STOPPED = "organizer_stopped"
    DAY_OVER = "day_over"
    NUMBER_LEFT_LIST = "number_left_list"
    CLINIC_QUIET = "clinic_quiet"


END_REASONS: frozenset[str] = frozenset(m.value for m in EndReason)


class NoticeCode(StrEnum):
    """Environment state the organizer's page shows while it lasts (#160)."""

    # A send interruption is in force.
    SEND_INTERRUPTED = "send_interrupted"


class NoticePlace(StrEnum):
    """Where the page words a notice; each has its own text in the frontend map."""

    HEADER = "header"
    SUMMARY = "summary"
    PANEL_ROW = "panel_row"
    ACTIVE_CARD = "active_card"
    DRAFT_CARD = "draft_card"


NOTICE_PLACES: MappingProxyType[NoticeCode, frozenset[NoticePlace]] = MappingProxyType(
    {NoticeCode.SEND_INTERRUPTED: frozenset(NoticePlace)}
)


class PreLiveReadOutcome(StrEnum):
    """How the captain's pre-live read went (#426); `running` until it ends."""

    RUNNING = "running"
    READ = "read"
    NO_DETAIL_LINK = "no_detail_link"
    # The whole clinic schedule page was read (#427).
    SCHEDULE_READ = "schedule_read"
    FAILED = "failed"
    REFUSED = "refused"
    TIMED_OUT = "timed_out"


class ConfirmedMismatch(StrEnum):
    """The attention reasons that say the hospital confirms a clinic cannot happen.

    Also the cancel causes of the messages a return to draft cancels (#148).
    """

    NOT_SCHEDULED = "clinic_not_scheduled"
    CANCELLED = "clinic_cancelled"
    MOVED = "doctor_moved"


CONFIRMED_MISMATCHES: frozenset[str] = frozenset(m.value for m in ConfirmedMismatch)

# The clinic schedule can now be read for a draft whose clinic is to be chosen
# (#150). Picking the clinic clears it.
CLINIC_TO_BE_CHOSEN = "clinic_to_be_chosen"

# What the visit day's card list shows of a running visit's clinic (#544): an
# unconfirmed problem, so the visit keeps running. The names are apart from the
# source-read reasons `card_not_found` and `substitute_doctor`.
CARD_MISSING = "clinic_card_missing"
CARDS_AMBIGUOUS = "clinic_cards_ambiguous"
SUBSTITUTE_DOCTOR = "clinic_substitute_doctor"

# LINE's monthly allowance is used up, so messages are not sent (#137).
LINE_MONTHLY_LIMIT = "line_monthly_limit"
# A message still had no known outcome after its last try (#137). Its stored
# detail lists who it was for.
LINE_MAY_NOT_HAVE_DELIVERED = "line_may_not_have_delivered"


class ReasonClass(StrEnum):
    """The class of an attention reason (#144)."""

    CONFIRMED_MISMATCH = "confirmed_mismatch"
    DRAFT_ONLY = "draft_only"
    # What the visit-day reads cannot be sure of; a running visit only.
    UNCONFIRMED = "unconfirmed"
    # Page only, never sent as an organizer notice.
    DELIVERY_PROBLEM = "delivery_problem"


# A visit holds at most one reason of these classes: a new one replaces it.
EXCLUSIVE_CLASSES: frozenset[ReasonClass] = frozenset((ReasonClass.CONFIRMED_MISMATCH,))


class ClearedBy(StrEnum):
    """What removes an attention reason from a visit, besides its deletion."""

    SETUP_CHANGE = "setup_change"
    RECHECK_MATCH = "recheck_match"
    # Not on the final message's reason, which is raised after the end.
    VISIT_END = "visit_end"
    # A later LINE send, of any visit, is accepted.
    SEND_ACCEPTED = "send_accepted"
    # The Taipei month it was found in is over.
    MONTH_END = "month_end"


@dataclass(frozen=True, slots=True)
class AttentionRule:
    reason_class: ReasonClass
    cleared_by: frozenset[ClearedBy]
    # Whether the organizer's 知道了 may clear it.
    acknowledgeable: bool = False
    # What found it keeps finding it, so 知道了 keeps its row, marked
    # `ACKNOWLEDGED`, and it is not raised again until something else clears it.
    remembered: bool = False


_MISMATCH = AttentionRule(
    ReasonClass.CONFIRMED_MISMATCH,
    frozenset((ClearedBy.SETUP_CHANGE, ClearedBy.RECHECK_MATCH)),
)

# The stored detail of a remembered reason the organizer answered 知道了 to. Such
# a row is no longer carried: it is not shown and no notice is about it.
ACKNOWLEDGED = '{"acknowledged":true}'

_CARD_PROBLEM = AttentionRule(
    ReasonClass.UNCONFIRMED,
    frozenset((ClearedBy.SETUP_CHANGE, ClearedBy.VISIT_END)),
)

# The attention reasons a visit can carry, in the order they are shown (#130).
# The one place that order and each reason's rule live.
ATTENTION_RULES: MappingProxyType[str, AttentionRule] = MappingProxyType(
    {
        ConfirmedMismatch.NOT_SCHEDULED: _MISMATCH,
        ConfirmedMismatch.CANCELLED: _MISMATCH,
        ConfirmedMismatch.MOVED: _MISMATCH,
        LINE_MONTHLY_LIMIT: AttentionRule(
            ReasonClass.DELIVERY_PROBLEM,
            frozenset((ClearedBy.SEND_ACCEPTED, ClearedBy.MONTH_END)),
        ),
        LINE_MAY_NOT_HAVE_DELIVERED: AttentionRule(
            ReasonClass.DELIVERY_PROBLEM,
            frozenset((ClearedBy.VISIT_END,)),
            acknowledgeable=True,
        ),
        CLINIC_TO_BE_CHOSEN: AttentionRule(
            ReasonClass.DRAFT_ONLY, frozenset((ClearedBy.SETUP_CHANGE,))
        ),
        CARDS_AMBIGUOUS: _CARD_PROBLEM,
        CARD_MISSING: _CARD_PROBLEM,
        SUBSTITUTE_DOCTOR: AttentionRule(
            ReasonClass.UNCONFIRMED,
            frozenset((ClearedBy.SETUP_CHANGE, ClearedBy.VISIT_END)),
            acknowledgeable=True,
            remembered=True,
        ),
    }
)
ATTENTION_REASON_PRIORITY: tuple[str, ...] = tuple(ATTENTION_RULES)
ATTENTION_REASONS: frozenset[str] = frozenset(ATTENTION_RULES)


def reasons_of(*classes: ReasonClass) -> tuple[str, ...]:
    return tuple(
        sorted(c for c, r in ATTENTION_RULES.items() if r.reason_class in classes)
    )


def reasons_cleared_by(event: ClearedBy) -> tuple[str, ...]:
    return tuple(sorted(c for c, r in ATTENTION_RULES.items() if event in r.cleared_by))
