"""Values that remember where they came from.

Every input and result carries a source, so a report can say which numbers the user typed,
which were read from open data, which are code defaults and which are still missing.
Missing values never quietly become zero.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

# stated   : typed by the user (or their licensed copy of the standard)
# inferred : read for the site's location from data: public datasets or your map layers
#            (the note names the dataset or layer)
# assumed  : a code default or a cautious engineering default
# derived  : calculated here from other values
# missing  : needed but not available; dependent results are missing too
SOURCES = ("stated", "inferred", "assumed", "derived", "missing")


@dataclass
class Value:
    value: Any
    unit: str = ""
    source: str = "assumed"
    note: str = ""

    def __post_init__(self) -> None:
        if self.source not in SOURCES:
            raise ValueError("unknown source %r" % self.source)

    @property
    def missing(self) -> bool:
        return self.source == "missing" or self.value is None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def missing(unit: str = "", note: str = "") -> Value:
    return Value(None, unit, "missing", note)


@dataclass
class Step:
    """One line of a derivation, like a row in a hand calculation."""

    symbol: str
    label: str
    value: Optional[float]
    unit: str = ""
    formula: str = ""
    ref: str = ""
    source: str = "derived"
    note: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class Issue:
    """Something the user must know: outside code scope, missing data, a check to make."""

    level: str  # "info" | "check" | "outside_scope" | "missing"
    message: str
    ref: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class Derivation:
    steps: List[Step] = field(default_factory=list)
    issues: List[Issue] = field(default_factory=list)

    def add(self, *args: Any, **kwargs: Any) -> Optional[float]:
        step = Step(*args, **kwargs)
        self.steps.append(step)
        return step.value

    def issue(self, level: str, message: str, ref: str = "") -> None:
        if not any(i.message == message for i in self.issues):
            self.issues.append(Issue(level, message, ref))
