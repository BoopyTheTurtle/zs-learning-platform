"""Rules R1 and R2 as pure functions over configuration (LRN-09, spec section 7).

R1 Pass: the pass mark or more, and every critical question right. The next lesson opens.
R2 Repeat: otherwise show the missed part again, then new questions. The retry holds every
critical question the learner missed.

A retry has its own pass mark (`CORE_QUIZ_RETRY_PASS_MARK_PERCENT`, default 67), so three retry
questions need two right, not all three. Every critical question in it must still be right.
The pass mark, the critical rule, and the retry size come from settings (`CORE_QUIZ_*`). No
other module holds these numbers. Rules R3 to R8 are other tickets.
"""

from dataclasses import dataclass
from typing import Literal

from app.config import Settings

Kind = Literal["first", "retry"]


def percent(correct: int, total: int) -> int:
    """The score as a whole percent, halves rounded up (2 of 3 is 67). Integer maths only."""
    return (correct * 200 + total) // (2 * total) if total else 0


@dataclass(frozen=True)
class QuizRules:
    pass_mark_percent: int
    critical_must_pass: bool
    retry_questions: int
    test_size: int
    retry_pass_mark_percent: int = 67

    @classmethod
    def from_settings(cls, settings: Settings) -> "QuizRules":
        return cls(
            pass_mark_percent=settings.quiz_pass_mark_percent,
            critical_must_pass=settings.quiz_critical_must_pass,
            retry_questions=settings.quiz_retry_questions,
            test_size=settings.quiz_test_size,
            retry_pass_mark_percent=settings.quiz_retry_pass_mark_percent,
        )

    @classmethod
    def from_record(cls, record: dict, test_size: int) -> "QuizRules":
        """Rules as an attempt stored them. Grading an attempt uses these, not today's settings."""
        return cls(
            pass_mark_percent=record["pass_mark_percent"],
            critical_must_pass=record["critical_must_pass"],
            retry_questions=record["retry_questions"],
            test_size=test_size,
            retry_pass_mark_percent=record["retry_pass_mark_percent"],
        )

    def record(self) -> dict:
        """What an attempt stores, so a later change of settings never rewrites history."""
        return {
            "pass_mark_percent": self.pass_mark_percent,
            "critical_must_pass": self.critical_must_pass,
            "retry_questions": self.retry_questions,
            "retry_pass_mark_percent": self.retry_pass_mark_percent,
        }

    def mark_for(self, kind: Kind) -> int:
        return self.retry_pass_mark_percent if kind == "retry" else self.pass_mark_percent


@dataclass(frozen=True)
class Outcome:
    """One graded question: was it right, and does it guard a life-saving action."""

    correct: bool
    critical: bool


@dataclass(frozen=True)
class Verdict:
    correct: int
    total: int
    score_percent: int
    pass_mark_percent: int
    critical_total: int
    critical_missed: int
    passed: bool


def evaluate(outcomes: list[Outcome], rules: QuizRules, kind: Kind = "first") -> Verdict:
    """Apply R1 to the graded questions of one attempt, held to the mark of its kind."""
    total = len(outcomes)
    correct = sum(o.correct for o in outcomes)
    critical_total = sum(o.critical for o in outcomes)
    critical_missed = sum(o.critical and not o.correct for o in outcomes)
    score = percent(correct, total)
    mark = rules.mark_for(kind)
    critical_ok = critical_missed == 0 or not rules.critical_must_pass
    return Verdict(
        correct=correct,
        total=total,
        score_percent=score,
        pass_mark_percent=mark,
        critical_total=critical_total,
        critical_missed=critical_missed,
        passed=total > 0 and score >= mark and critical_ok,
    )
