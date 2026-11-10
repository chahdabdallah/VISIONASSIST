"""Conservative question intent rules; original transcript is preserved."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
import re
import unicodedata

CURRENT_VIEW_LOOKBACK_SECONDS = 120
RECENT_MEMORY_LOOKBACK_SECONDS = 15 * 60
HISTORY_MEMORY_LOOKBACK_SECONDS = 24 * 60 * 60


class IntentKind(str, Enum):
    CURRENT = "current_view"
    RECENT = "recently_passed"
    WINDOW = "explicit_time_window"
    HISTORY = "historical_memory"
    CLARIFY = "clarification_required"


@dataclass(frozen=True)
class QuestionIntent:
    kind: IntentKind
    transcript: str = field(repr=False)
    language: str
    anchor: datetime
    start: datetime | None = None
    end: datetime | None = None
    clarification: str | None = None
    rule_version: str = "deterministic-v1"


def normalized(value):
    value = unicodedata.normalize("NFKD", value.casefold())
    value = "".join(c for c in value if not unicodedata.combining(c))
    return " ".join(value.replace("\u2019", "'").split())


def interpret_question(transcript, language, anchor):
    if language not in {"en", "fr"}:
        raise ValueError("Unsupported question language.")
    if not isinstance(transcript, str) or not transcript.strip() or len(transcript) > 8000:
        raise ValueError("Invalid question transcript.")
    if not isinstance(anchor, datetime) or anchor.utcoffset() is None:
        raise ValueError("Question time must include a timezone.")
    anchor = anchor.astimezone(timezone.utc)
    text = normalized(transcript)

    def result(kind, **kwargs):
        return QuestionIntent(
            kind, transcript, language, anchor, **kwargs,
        )

    def clarify():
        message = (
            "Do you mean the current view or an earlier observation? When?"
            if language == "en" else
            "Parlez-vous de la vue actuelle ou d'une observation "
            "pr\u00e9c\u00e9dente ? \u00c0 quel moment ?"
        )
        return result(IntentKind.CLARIFY, clarification=message)

    def current_view():
        # Anchor frame search to when the audio question was accepted. OCR and
        # detection can finish much later than capture, especially on cold
        # model startup, so retrieval-time freshness alone misses the scene.
        return result(
            IntentKind.CURRENT,
            start=anchor - timedelta(seconds=CURRENT_VIEW_LOOKBACK_SECONDS),
            end=anchor,
        )

    current = bool(re.search(
        r"\b(now|right now|currently|in front of me|current view|"
        r"maintenant|actuellement|devant moi|vue actuelle|"
        r"what (?:do|can) you see|what (?:text|words) (?:do|can) you see|"
        r"what is (?:in front of me|around me)|describe (?:what you see|the scene)|"
        r"qu'est-ce que tu vois|que vois-tu|quel texte (?:vois-tu|voyez-vous)|"
        r"que voyez-vous|decris (?:la scene|ce que tu vois))\b", text,
    ))
    recent = bool(re.search(
        r"\b(just said|just say|just passed|recently passed|"
        r"viens de passer|venons de passer|vient de dire)\b", text,
    ))
    historical = bool(re.search(
        r"\b(earlier|previously|before|remember|passed|was|were|did|"
        r"plus tot|auparavant|souviens|souvenez|etait|etaient|passe)\b",
        text,
    ))

    window = re.search(
        r"\b(?:last|past|dernieres?|derniers?)\s+(\d+)\s*"
        r"(seconds?|minutes?|hours?|secondes?|heures?)\b",
        text,
    )
    if window:
        if current or recent:
            return clarify()
        amount = int(window.group(1))
        unit = window.group(2)
        multiplier = 3600 if unit.startswith(("hour", "heure")) else (
            60 if unit.startswith("minute") else 1
        )
        seconds = amount * multiplier
        if not 1 <= seconds <= 86400:
            return clarify()
        return result(
            IntentKind.WINDOW,
            start=anchor - timedelta(seconds=seconds),
            end=anchor,
        )

    # Exact dates, clock times and relative points need explicit interpretation.
    if re.search(
        r"\b(yesterday|today|hier|aujourd'hui|ago|il y a|between|entre)\b"
        r"|\b\d{1,2}:\d{2}\b|\b\d{4}-\d{2}-\d{2}\b",
        text,
    ):
        return clarify()
    if current and (historical or recent):
        return clarify()
    if recent:
        return result(
            IntentKind.RECENT,
            start=anchor - timedelta(seconds=RECENT_MEMORY_LOOKBACK_SECONDS),
            end=anchor,
        )
    if historical:
        # A bare pronoun does not identify an earlier observation.
        subject = re.search(
            r"\b(sign|door|object|objects|entrance|window|"
            r"panneau|porte|objet|objets|entree|fenetre)\b",
            text,
        )
        return result(
            IntentKind.HISTORY,
            start=anchor - timedelta(seconds=HISTORY_MEMORY_LOOKBACK_SECONDS),
            end=anchor,
        ) if subject else clarify()
    if current:
        return current_view()
    if re.search(r"\b(what is that|what was that|que dit ce panneau|"
                 r"que dit cette affiche|what is this)\b", text):
        return clarify()
    # A plain visual question in an active camera session refers to the
    # current view. Reserve clarification for questions that explicitly ask
    # about an ambiguous point in the past.
    return current_view()
