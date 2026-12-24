"""Who is asking, and may they do this (the access module).

One place turns a request's session into an actor (recipient, organizer or
captain) and answers whether that actor may take an action, with a refusal
code when not. Routes ask here and never compare a role string themselves, so
a later rule (captain-only interruption, a new organizer sign-in) changes
this module only.

The captain is an organizer who is also named by a per-environment secret
holding the captain's LINE ID. With no secret set, no one is the captain.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from next_is_you.auth import AuthError, SessionClaims, require_csrf, verify_session
from next_is_you.identity import IdentityRepository

# Role strings inside a signed session. Only this module reads them back;
# the login callback writes them through `session_role`.
_ORGANIZER_ROLE = "organizer"
_RECIPIENT_ROLE = "recipient"


class ActorKind(StrEnum):
    RECIPIENT = "recipient"
    ORGANIZER = "organizer"
    CAPTAIN = "captain"


class Action(StrEnum):
    """What a route lets an actor do. Add a member when a rule needs its own."""

    ORGANIZE = "organize"
    ACT_AS_RECIPIENT = "act_as_recipient"


class Refusal(StrEnum):
    LOGIN_NOT_CONFIGURED = "login_not_configured"
    SIGNED_OUT = "signed_out"
    NOT_ALLOWED = "not_allowed"
    CSRF_REJECTED = "csrf_rejected"
    IDENTITY_UNAVAILABLE = "identity_unavailable"
    NOT_AN_ACTIVE_RECIPIENT = "not_an_active_recipient"


class CaptainUnavailableReason(StrEnum):
    """Why no one can act as the captain in this environment."""

    NOT_SET = "captain_not_set"
    NOT_ORGANIZER = "captain_not_organizer"


def organizer_subjects(raw: object) -> frozenset[str]:
    """The organizer list as configured: comma-separated text or a collection."""
    if isinstance(raw, str):
        return frozenset(part.strip() for part in raw.split(",") if part.strip())
    if isinstance(raw, (list, tuple, set, frozenset)):
        return frozenset(
            subject.strip()
            for subject in raw
            if isinstance(subject, str) and subject.strip()
        )
    return frozenset()


def captain_unavailable_reason(
    captain: str, organizers: frozenset[str]
) -> CaptainUnavailableReason | None:
    """None when the captain is set and is on this environment's organizer list.

    LINE user IDs are opaque per provider, so an ID from another environment's
    provider cannot be told apart and counts as not set.
    """
    if not captain:
        return CaptainUnavailableReason.NOT_SET
    if captain not in organizers:
        return CaptainUnavailableReason.NOT_ORGANIZER
    return None


@dataclass(frozen=True, slots=True)
class AccessConfig:
    session_secret: str
    organizer_subjects: frozenset[str]
    captain_subject: str = ""
    login_ready: bool = True

    @property
    def captain_unavailable_reason(self) -> CaptainUnavailableReason | None:
        return captain_unavailable_reason(self.captain_subject, self.organizer_subjects)


@dataclass(frozen=True, slots=True)
class Actor:
    kind: ActorKind
    claims: SessionClaims

    @property
    def subject(self) -> str:
        return self.claims.subject

    @property
    def is_captain(self) -> bool:
        return self.kind is ActorKind.CAPTAIN

    @property
    def is_organizer(self) -> bool:
        return self.kind in (ActorKind.ORGANIZER, ActorKind.CAPTAIN)


@dataclass(frozen=True, slots=True)
class Decision:
    actor: Actor | None
    refusal: Refusal | None

    @property
    def allowed(self) -> bool:
        return self.refusal is None


def session_role(kind: ActorKind) -> str:
    """The role string a new session carries for an actor kind."""
    return _RECIPIENT_ROLE if kind is ActorKind.RECIPIENT else _ORGANIZER_ROLE


def may_sign_in_as_organizer(subject: str, config: AccessConfig) -> bool:
    """Whether a LINE subject may start an organizer session (the captain too)."""
    return subject in config.organizer_subjects


def resolve_actor(claims: SessionClaims, config: AccessConfig) -> Actor | None:
    """The actor a verified session stands for, or None when it stands for no one.

    An organizer session counts only while its subject is still on the
    organizer list. The captain is an organizer, never instead of one.
    """
    if claims.role == _RECIPIENT_ROLE:
        return Actor(ActorKind.RECIPIENT, claims)
    if claims.role == _ORGANIZER_ROLE and claims.subject in config.organizer_subjects:
        is_captain = bool(config.captain_subject) and (
            claims.subject == config.captain_subject
        )
        return Actor(ActorKind.CAPTAIN if is_captain else ActorKind.ORGANIZER, claims)
    return None


def _may(actor: Actor, action: Action) -> bool:
    if action is Action.ORGANIZE:
        return actor.is_organizer
    return actor.kind is ActorKind.RECIPIENT


async def authorize(
    action: Action,
    *,
    config: AccessConfig,
    session_cookie: str,
    csrf_header: str | None,
    now: int,
    csrf: bool,
    identity: IdentityRepository | None = None,
    allow_pending: bool = False,
) -> Decision:
    if not config.login_ready:
        return Decision(None, Refusal.LOGIN_NOT_CONFIGURED)
    try:
        claims = verify_session(session_cookie, config.session_secret, now=now)
    except AuthError:
        return Decision(None, Refusal.SIGNED_OUT)
    actor = resolve_actor(claims, config)
    if actor is None or not _may(actor, action):
        return Decision(None, Refusal.NOT_ALLOWED)
    if csrf:
        try:
            require_csrf(claims, csrf_header)
        except AuthError:
            return Decision(None, Refusal.CSRF_REJECTED)
    if action is Action.ACT_AS_RECIPIENT:
        if identity is None:
            return Decision(None, Refusal.IDENTITY_UNAVAILABLE)
        active = await identity.recipient_is_active(claims.subject)
        pending = allow_pending and await identity.recipient_is_pending(claims.subject)
        if not active and not pending:
            return Decision(None, Refusal.NOT_AN_ACTIVE_RECIPIENT)
    return Decision(actor, None)


def may_sign_out(
    *,
    session_secret: str,
    session_cookie: str,
    csrf_header: str | None,
    now: int,
) -> bool:
    """False only for a live session whose CSRF token does not match.

    With no session, or a lapsed one, there is nothing left to protect. Ending a
    session is open to everyone holding one, whatever their role or whether they
    are still on the organizer list, so this resolves no actor.
    """
    try:
        claims = verify_session(session_cookie, session_secret, now=now)
    except AuthError:
        return True
    try:
        require_csrf(claims, csrf_header)
    except AuthError:
        return False
    return True
