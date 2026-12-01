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


# Question scaffolding and pronouns; any other word names a thing to recall.
_NON_SUBJECT_WORDS = frozenset("""
a an the this that these those it its i me my we you your he she they them
what which who whom whose where when why how is are was were be been being am
do does did done have has had can could would should will shall may might must
there here then than and or but if of on in at to from for with by about into
over under up down out off again earlier previously before remember passed
pass see saw seen look looked say said says tell told written write read
just recently ago now ever any some something thing anything
que quoi qui quel quelle quels quelles ce cet cette ces ca cela c est etait
etaient a ai as avons avez ont le la les un une des du de d l j je tu il elle
nous vous ils elles mon ma mes ton ta tes son sa ses sur dans pour par avec
plus tot auparavant souviens souvenez passe vu vois voit dit ecrit tout heure
lheure qu quest quelque chose y en ne pas
""".split())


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
        r"saw|seen|said|noticed|spotted|"
        r"vu|vus|remarque|croise|avait|avaient|tout a l'heure|tantot|"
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

    # "5 minutes ago" / "il y a 5 minutes": search around that moment.
    ago = re.search(
        r"\b(\d+)\s*(seconds?|minutes?|hours?|secondes?|heures?)\s+ago\b"
        r"|\bil y a\s+(\d+)\s*(secondes?|minutes?|heures?)\b",
        text,
    )
    if ago:
        amount = int(ago.group(1) or ago.group(3))
        unit = ago.group(2) or ago.group(4)
        multiplier = 3600 if unit.startswith(("hour", "heure")) else (
            60 if unit.startswith("minute") else 1
        )
        seconds = amount * multiplier
        if 1 <= seconds <= 86400:
            margin = max(60, seconds // 2)
            return result(
                IntentKind.WINDOW,
                start=anchor - timedelta(seconds=seconds + margin),
                end=min(anchor, anchor - timedelta(seconds=seconds - margin)),
            )
        return clarify()

    # Exact dates, clock times and relative points need explicit interpretation.
    if re.search(
        # "il y a" alone is "there is" ("qu'est-ce qu'il y a devant moi ?");
        # only "il y a longtemps / un moment / une heure" names a time.
        r"\b(yesterday|today|hier|aujourd'hui|ago|between|entre)\b"
        r"|\bil y a (?:longtemps|un moment|quelque temps|peu|une (?:heure|minute|seconde))\b"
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
        # A named thing ("the door", "a cup", "le panneau") identifies what
        # to search for across the day. A bare pronoun ("what was that?")
        # most naturally refers to what the camera saw moments ago, so search
        # recent memory instead of failing the question with a clarification.
        words = set(re.findall(r"[a-z0-9]+", text))
        subject = words - _NON_SUBJECT_WORDS
        return result(
            IntentKind.HISTORY,
            start=anchor - timedelta(seconds=HISTORY_MEMORY_LOOKBACK_SECONDS),
            end=anchor,
        ) if subject else result(
            IntentKind.RECENT,
            start=anchor - timedelta(seconds=RECENT_MEMORY_LOOKBACK_SECONDS),
            end=anchor,
        )
    # Present-tense questions in a live camera session ("what is that?",
    # "que dit ce panneau ?") refer to what the camera sees now.
    return current_view()
