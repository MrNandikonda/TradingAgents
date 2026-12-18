"""Quality checks on a finished run.

A model can fail in ways that still produce a tidy memo. A small model may
repeat the previous speaker word for word instead of arguing its own side, or
file a report without looking anything up. These checks catch the failures
that can be detected with certainty from the run's own sections and counters,
and say so in plain words. They never change a rating, never block anything
and never call a model.

The contract is the section "Run quality checks" in ``API.md``. The checks are
pure functions of a run in detail form, so they are computed when a run is
read and apply to runs made before a check existed.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from difflib import SequenceMatcher
from typing import Any

from counterthesis.contracts import SECTION_BY_KEY, SECTIONS

SEVERITY = "warning"

DUPLICATE_SECTIONS = "duplicate_sections"
NO_DATA_LOOKUPS = "no_data_lookups"
NO_VERDICT = "no_verdict"
THIN_SECTION = "thin_section"

# Two debate sections at least this similar are reported as duplicates.
SIMILARITY_THRESHOLD = 0.9
# A filed section shorter than this is reported as thin.
THIN_SECTION_CHARS = 200
# Sections are compared word by word over at most this many words each, which
# bounds the work on very long sections.
_COMPARE_WORDS = 1500

# Sections that argue against each other. A section is only ever compared with
# the others of its own debate: a trader restating the research verdict is
# normal, a bear repeating the bull is not.
_DEBATES: tuple[tuple[str, ...], ...] = (
    ("bull_case", "bear_case"),
    ("risk_aggressive", "risk_conservative", "risk_neutral"),
)

# The adapter sets each debate turn under a "Round N" heading; the headings are
# the same on both sides and say nothing about the text.
_ROUND_HEADING = re.compile(r"^#{1,6}\s*round\s+\d+\s*$", re.IGNORECASE | re.MULTILINE)

_REPEATED_SPEAKER = (
    "The model most likely repeated the previous speaker instead of arguing its own side, "
    "which small models often do. Treat this memo as unreliable and consider a stronger model."
)


def assess_run(run: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The quality warnings of a run in detail form; an empty list when nothing was found.

    ``run`` needs ``status``, ``rating``, ``is_demo``, ``stats``, ``params`` and
    ``sections`` (the list of ``{"key", "content"}`` objects of the API). Runs
    that did not complete and sample runs are never assessed.
    """
    if run.get("status") != "completed" or run.get("is_demo"):
        return []
    sections = {
        str(section["key"]): str(section.get("content") or "")
        for section in run.get("sections") or ()
        if isinstance(section, Mapping) and section.get("key")
    }
    stats = run.get("stats") or {}
    params = run.get("params") or {}
    return assess(
        sections=sections,
        rating=run.get("rating"),
        tool_calls=stats.get("tool_calls") if isinstance(stats, Mapping) else None,
        analysts=params.get("analysts") or () if isinstance(params, Mapping) else (),
    )


def assess(
    *,
    sections: Mapping[str, str],
    rating: str | None,
    tool_calls: int | None,
    analysts: Sequence[str],
) -> list[dict[str, Any]]:
    """The warnings for a completed run of a real ticker, in a stable order."""
    warnings: list[dict[str, Any]] = []
    warnings.extend(_duplicate_sections(sections))
    if analysts and tool_calls == 0:
        warnings.append(
            _warning(
                NO_DATA_LOOKUPS,
                "No data lookup was made in this run: the analysts wrote their reports without "
                "fetching prices, news or filings. Figures in them may be invented.",
            )
        )
    if rating is None:
        warnings.append(
            _warning(
                NO_VERDICT,
                "The decision did not end in one of the five ratings, so this run has no verdict "
                "and the track record cannot score it. Read the memo itself.",
            )
        )
    warnings.extend(_thin_sections(sections))
    return warnings


def similarity(first: str, second: str) -> float:
    """How alike two sections are, from 0 to 1, comparing words and ignoring case, spacing and round headings."""
    left, right = _words(first), _words(second)
    if not left or not right:
        return 0.0
    if left == right:
        return 1.0
    left, right = left[:_COMPARE_WORDS], right[:_COMPARE_WORDS]
    matcher = SequenceMatcher(None, left, right, autojunk=False)
    # Two cheap upper bounds first: most honest pairs stop here.
    if matcher.real_quick_ratio() < SIMILARITY_THRESHOLD or matcher.quick_ratio() < SIMILARITY_THRESHOLD:
        return min(matcher.real_quick_ratio(), matcher.quick_ratio())
    return matcher.ratio()


def _duplicate_sections(sections: Mapping[str, str]) -> list[dict[str, Any]]:
    warnings = []
    for debate in _DEBATES:
        filed = [key for key in debate if len(sections.get(key, "").strip()) >= THIN_SECTION_CHARS]
        for group in _groups_of_duplicates(filed, sections):
            exact = len({tuple(_words(sections[key])) for key in group}) == 1
            names = _join([f'"{SECTION_BY_KEY[key].title}"' for key in group])
            how = "word-for-word the same" if exact else "almost identical"
            warnings.append(
                _warning(DUPLICATE_SECTIONS, f"{names} are {how}. {_REPEATED_SPEAKER}", sections=list(group))
            )
    return warnings


def _groups_of_duplicates(keys: Sequence[str], sections: Mapping[str, str]) -> list[tuple[str, ...]]:
    """Sets of sections that duplicate each other, each in debate order; a section joins at most one set."""
    groups: list[list[str]] = []
    for key in keys:
        for group in groups:
            if any(similarity(sections[key], sections[member]) >= SIMILARITY_THRESHOLD for member in group):
                group.append(key)
                break
        else:
            groups.append([key])
    return [tuple(group) for group in groups if len(group) > 1]


def _thin_sections(sections: Mapping[str, str]) -> list[dict[str, Any]]:
    warnings = []
    for section in SECTIONS:
        length = len(sections.get(section.key, "").strip())
        if 0 < length < THIN_SECTION_CHARS:
            warnings.append(
                _warning(
                    THIN_SECTION,
                    f'"{section.title}" is only {length} characters long. '
                    "The model may have been cut off or may have declined to answer.",
                    sections=[section.key],
                )
            )
    return warnings


def _words(text: str) -> list[str]:
    return _ROUND_HEADING.sub(" ", text).lower().split()


def _join(names: Sequence[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _warning(code: str, message: str, sections: Sequence[str] | None = None) -> dict[str, Any]:
    warning: dict[str, Any] = {"code": code, "severity": SEVERITY, "message": message}
    if sections:
        warning["sections"] = list(sections)
    return warning
