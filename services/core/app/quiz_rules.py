"""Rules R1 and R2 as pure functions over configuration (LRN-09, spec section 7).

R1 Pass: the pass mark or more, and every critical question right. The next lesson opens.
R2 Repeat: otherwise show the missed part again, then new questions.

The pass mark, the critical rule, and the number of retry questions come from settings
(`CORE_QUIZ_*`). No other module holds these numbers. Rules R3 to R8 are other tickets.
"""

from dataclasses import dataclass

from app.config import Settings


@dataclass(frozen=True)
class QuizRules:
    pass_mark_percent: int
    critical_must_pass: bool
    retry_questions: int
    test_size: int

    @classmethod
    def from_settings(cls, settings: Settings) -> "QuizRules":
        return cls(
            pass_mark_percent=settings.quiz_pass_mark_percent,
            critical_must_pass=settings.quiz_critical_must_pass,
            retry_questions=settings.quiz_retry_questions,
            test_size=settings.quiz_test_size,
        )

    @classmethod
    def from_record(cls, record: dict, test_size: int) -> "QuizRules":
        """Rules as an attempt stored them. Grading an attempt uses these, not today's settings."""
        return cls(
            pass_mark_percent=record["pass_mark_percent"],
            critical_must_pass=record["critical_must_pass"],
            retry_questions=record["retry_questions"],
            test_size=test_size,
        )

    def record(self) -> dict:
        """What an attempt stores, so a later change of settings never rewrites history."""
        return {
            "pass_mark_percent": self.pass_mark_percent,
            "critical_must_pass": self.critical_must_pass,
            "retry_questions": self.retry_questions,
        }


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
    critical_total: int
    critical_missed: int
    passed: bool


def evaluate(outcomes: list[Outcome], rules: QuizRules) -> Verdict:
    """Apply R1 to the graded questions of one attempt. Integer maths only: no rounding luck."""
    total = len(outcomes)
    correct = sum(o.correct for o in outcomes)
    critical_total = sum(o.critical for o in outcomes)
    critical_missed = sum(o.critical and not o.correct for o in outcomes)
    score_percent = correct * 100 // total if total else 0
    reached_mark = total > 0 and correct * 100 >= rules.pass_mark_percent * total
    critical_ok = critical_missed == 0 or not rules.critical_must_pass
    return Verdict(
        correct=correct,
        total=total,
        score_percent=score_percent,
        critical_total=critical_total,
        critical_missed=critical_missed,
        passed=reached_mark and critical_ok,
    )
