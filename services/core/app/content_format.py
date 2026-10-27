"""The content file format: parsing and checks for `content/` (CNT-01, CNT-03, LRN-10).

This module is the one definition of the format. `scripts/validate_content.py` (CI) and
`app.content_loader` (core) both call it, so a file that passes the check also loads.
It needs only PyYAML and Pydantic. The layout is described in `content/README.md`.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

LANGS = ("lv", "en")
MAX_STEPS = 7  # LRN-10: a lesson shows at most seven steps
BLOCKS = ("key_point", "explanation", "steps", "picture", "common_mistake", "remember")

SLUG = r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$"
LESSON_ID = r"^\d{1,2}\.\d{1,2}$"
MODULE_ID = r"^module-\d{2}$"
QUESTION_ID = r"^q-\d{1,2}\.\d{1,2}-\d{2}$"
OBJECTIVE_ID = r"^ELO-\d{2}$"
IMAGE_PATH = r"^images/[a-z0-9][a-z0-9._-]*\.(png|jpg|jpeg|svg|webp)$"
APPROVER_ID = r"^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$"  # a pseudonymous ID, never a name

# A placeholder stands where the content owner has not yet supplied approved text.
PLACEHOLDER = re.compile(r"<[A-Za-z][^<>\n]*>")


Slug = Annotated[str, Field(pattern=SLUG)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LText(Strict):
    lv: str = Field(min_length=1)
    en: str = Field(min_length=1)


class Source(Strict):
    """Where a fact comes from (CNT-03)."""

    doc: str = Field(min_length=1)
    date: dt.date
    section: str = Field(min_length=1)


class Item(Strict):
    """Fields every reviewed item carries. Only `approved` items reach learners."""

    status: Literal["draft", "approved"]
    approved_by: str | None = Field(default=None, pattern=APPROVER_ID)
    approved_at: dt.datetime | None = None

    @model_validator(mode="after")
    def _approval_fields(self):
        has = self.approved_by is not None and self.approved_at is not None
        if self.status == "approved" and not has:
            raise ValueError("an approved item needs approved_by and approved_at")
        if self.status == "draft" and (self.approved_by or self.approved_at):
            raise ValueError("a draft carries no approval; remove approved_by and approved_at")
        return self


class Term(Item):
    id: str = Field(pattern=SLUG)
    en: str = Field(min_length=1)
    lv: str = Field(min_length=1)
    source: Source | None = None


class Course(Item):
    id: str = Field(pattern=SLUG)
    title: LText
    safety_critical: bool
    source: Source | None = None


class TopicEntry(Strict):
    id: str = Field(pattern=SLUG)
    title: LText


class Module(Item):
    """A module and its topics. Topics inherit the module's status and approval."""

    id: str = Field(pattern=MODULE_ID)
    course: str = Field(pattern=SLUG)
    title: LText
    topics: list[TopicEntry] = Field(min_length=1)
    source: Source | None = None


class LessonMeta(Item):
    id: str = Field(pattern=LESSON_ID)
    module: str = Field(pattern=MODULE_ID)
    topic: str = Field(pattern=SLUG)
    tier: Literal["CLS", "medic"]
    title: LText
    source: Source
    terms: list[Slug] = Field(default_factory=list)


class Picture(Strict):
    path: str = Field(pattern=IMAGE_PATH)
    alt: str = Field(min_length=1)


class LessonBlocks(Strict):
    key_point: str = Field(min_length=1)
    explanation: str = Field(min_length=1)
    steps: list[str] = Field(min_length=1, max_length=MAX_STEPS)
    picture: Picture
    common_mistake: str = Field(min_length=1)
    remember: str = Field(min_length=1)


class Lesson(Strict):
    meta: LessonMeta
    blocks: dict[Literal["lv", "en"], LessonBlocks]


class Area(Strict):
    """A rectangle on a picture, in percent of its width and height (top left is 0, 0)."""

    x: float = Field(ge=0, le=100)
    y: float = Field(ge=0, le=100)
    w: float = Field(gt=0, le=100)
    h: float = Field(gt=0, le=100)

    @model_validator(mode="after")
    def _inside_picture(self):
        if self.x + self.w > 100 or self.y + self.h > 100:
            raise ValueError("an area must lie inside the picture (x + w and y + h at most 100)")
        return self


class Option(Strict):
    """A choice, an item to put in order, or (with `area`) a tap target on a picture."""

    id: str = Field(pattern=SLUG)
    text: LText
    area: Area | None = None


LessonBlock = Literal["key_point", "explanation", "steps", "picture", "common_mistake", "remember"]


class Question(Item):
    id: str = Field(pattern=QUESTION_ID)
    lesson: str = Field(pattern=LESSON_ID)
    objective: str = Field(pattern=OBJECTIVE_ID)
    type: Literal[
        "single_choice",
        "multiple_choice",
        "true_false",
        "order",
        "tap_on_picture",
        "match_pairs",
        "short_situation",
    ]
    critical: bool
    tier: Literal["CLS", "medic"]
    source: Source
    image: str | None = Field(default=None, pattern=IMAGE_PATH)
    text: LText
    options: list[Option] = Field(default_factory=list)
    answer: dict[str, Any] = Field(min_length=1)
    explanation: LText
    topics: list[Slug] = Field(min_length=1)
    terms: list[Slug] = Field(default_factory=list)
    # The lesson blocks this question tests (LRN-09, rule R2). Optional: without it, a wrong
    # answer sends the learner back to the whole lesson.
    blocks: list[LessonBlock] = Field(default_factory=list)

    @model_validator(mode="after")
    def _answer_matches_type(self):
        ids = [o.id for o in self.options]
        if len(ids) != len(set(ids)):
            raise ValueError("option IDs must be unique")
        if len(self.blocks) != len(set(self.blocks)):
            raise ValueError("blocks must not repeat")
        if self.type != "tap_on_picture" and any(o.area for o in self.options):
            raise ValueError("only tap_on_picture options take an area")
        a = self.answer
        if self.type == "single_choice":
            if len(ids) < 2 or set(a) != {"option"} or a["option"] not in ids:
                raise ValueError("single_choice needs 2+ options and answer: {option: <option id>}")
        elif self.type == "multiple_choice":
            chosen = a.get("options")
            if (
                len(ids) < 2
                or set(a) != {"options"}
                or not isinstance(chosen, list)
                or not chosen
                or len(set(chosen)) != len(chosen)
                or not set(chosen) <= set(ids)
            ):
                raise ValueError(
                    "multiple_choice needs 2+ options and answer: {options: [<option id>, ...]}"
                )
        elif self.type == "true_false":
            if self.options or set(a) != {"value"} or not isinstance(a["value"], bool):
                raise ValueError("true_false takes no options and answer: {value: true|false}")
        elif self.type == "order":
            if len(ids) < 2 or set(a) != {"order"} or sorted(a["order"] or []) != sorted(ids):
                raise ValueError("order needs 2+ options and answer: {order: [every option id]}")
        elif self.type == "tap_on_picture":
            zone = a.get("zone")
            if self.image is None or set(a) != {"zone"} or not isinstance(zone, str) or not zone:
                raise ValueError("tap_on_picture needs an image and answer: {zone: <zone name>}")
            # The options are the tap areas. A draft may leave them out until the content owner
            # draws the areas; an approved question must have them, or no learner can answer it.
            if self.options or self.status == "approved":
                if len(ids) < 2 or not all(o.area for o in self.options):
                    raise ValueError("tap_on_picture needs 2+ options, each with an area")
                if zone not in ids:
                    raise ValueError("tap_on_picture: the answer zone must be one of the options")
        # match_pairs and short_situation: the answer shape is fixed when the first one is written.
        return self


@dataclass(frozen=True)
class Issue:
    path: str
    message: str
    level: Literal["error", "warning"] = "error"

    def __str__(self) -> str:
        return f"{self.level.upper()}: {self.path}: {self.message}"


@dataclass
class Entry:
    path: str  # relative to the content root, with forward slashes
    model: Any


@dataclass
class ContentSet:
    root: Path
    glossary: list[Entry] = field(default_factory=list)
    courses: list[Entry] = field(default_factory=list)
    modules: list[Entry] = field(default_factory=list)
    lessons: list[Entry] = field(default_factory=list)
    questions: list[Entry] = field(default_factory=list)


def content_hash(payload: Any) -> str:
    """A stable hash of parsed content, so whitespace-only edits change nothing."""
    text = json.dumps(
        payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str
    )
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def dump(model: BaseModel) -> dict[str, Any]:
    return model.model_dump(mode="json")


def has_placeholder(value: Any) -> bool:
    if isinstance(value, str):
        return PLACEHOLDER.search(value) is not None
    if isinstance(value, dict):
        return any(has_placeholder(v) for v in value.values())
    if isinstance(value, list):
        return any(has_placeholder(v) for v in value)
    return False


# --- parsing ---------------------------------------------------------------------------------


def _pydantic_issues(path: str, exc: ValidationError) -> list[Issue]:
    out = []
    for err in exc.errors():
        where = ".".join(str(p) for p in err["loc"])
        out.append(Issue(path, f"{where}: {err['msg']}" if where else err["msg"]))
    return out


def _read_yaml(full: Path, rel: str, issues: list[Issue]) -> Any:
    try:
        return yaml.safe_load(full.read_text(encoding="utf-8"))
    except (yaml.YAMLError, UnicodeDecodeError) as exc:
        issues.append(Issue(rel, f"cannot read YAML: {str(exc).splitlines()[0]}"))
        return None


def _validate(model: type[BaseModel], data: Any, rel: str, issues: list[Issue]) -> Any:
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        issues.extend(_pydantic_issues(rel, exc))
        return None


_FRONT = re.compile(r"\A---\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)(.*)\Z", re.S)
_LANG_HEADING = re.compile(r"^# (lv|en)\s*$")
_BLOCK_HEADING = re.compile(r"^## ([a-z][a-z-]*)\s*$")
_STEP = re.compile(r"^(\d+)\.\s+(\S.*)$")
_IMAGE = re.compile(r"^!\[(.*)\]\((\S+)\)$")


def _paragraphs(lines: list[str]) -> str:
    paras: list[str] = []
    current: list[str] = []
    for line in lines:
        if line.strip():
            current.append(line.strip())
        elif current:
            paras.append(" ".join(current))
            current = []
    if current:
        paras.append(" ".join(current))
    return "\n\n".join(paras)


def _split_body(body: str, rel: str, issues: list[Issue]) -> dict[str, dict[str, list[str]]]:
    """Split the Markdown body into {lang: {block: lines}}."""
    langs: dict[str, dict[str, list[str]]] = {}
    lang: str | None = None
    block: str | None = None
    for number, line in enumerate(body.splitlines(), start=1):
        if m := _LANG_HEADING.match(line):
            lang, block = m.group(1), None
            if lang in langs:
                issues.append(Issue(rel, f"line {number}: language '{lang}' appears twice"))
            langs.setdefault(lang, {})
        elif m := _BLOCK_HEADING.match(line):
            name = m.group(1).replace("-", "_")
            if lang is None:
                issues.append(Issue(rel, f"line {number}: block before a '# lv' or '# en' heading"))
            elif name not in BLOCKS:
                issues.append(Issue(rel, f"line {number}: unknown block '{m.group(1)}'"))
                block = None
            elif name in langs[lang]:
                issues.append(Issue(rel, f"line {number}: block '{m.group(1)}' appears twice"))
                block = None
            else:
                block = name
                langs[lang][name] = []
        elif block is not None and lang is not None:
            langs[lang][block].append(line)
        elif line.strip():
            issues.append(Issue(rel, f"line {number}: text outside a block"))
    return langs


def _build_blocks(
    lang: str, raw: dict[str, list[str]], rel: str, issues: list[Issue]
) -> dict[str, Any] | None:
    ok = True
    for name in BLOCKS:
        if name not in raw:
            issues.append(Issue(rel, f"[{lang}] missing block '{name.replace('_', '-')}'"))
            ok = False
    if not ok:
        return None
    out: dict[str, Any] = {}
    for name in ("key_point", "explanation", "common_mistake", "remember"):
        out[name] = _paragraphs(raw[name])
    steps = []
    for line in (ln for ln in raw["steps"] if ln.strip()):
        m = _STEP.match(line.strip())
        if not m:
            issues.append(Issue(rel, f"[{lang}] steps: '{line.strip()[:40]}' is not '<n>. text'"))
            ok = False
        elif int(m.group(1)) != len(steps) + 1:
            issues.append(Issue(rel, f"[{lang}] steps: number {m.group(1)} out of order"))
            ok = False
        else:
            steps.append(m.group(2).strip())
    out["steps"] = steps
    pic_lines = [ln.strip() for ln in raw["picture"] if ln.strip()]
    m = _IMAGE.match(pic_lines[0]) if len(pic_lines) == 1 else None
    if m is None:
        issues.append(
            Issue(rel, f"[{lang}] picture: write one line '![alt text](images/name.png)'")
        )
        ok = False
    else:
        out["picture"] = {"alt": m.group(1).strip(), "path": m.group(2)}
    return out if ok else None


def parse_lesson(full: Path, rel: str, issues: list[Issue]) -> Lesson | None:
    try:
        text = full.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        issues.append(Issue(rel, "file is not UTF-8"))
        return None
    m = _FRONT.match(text)
    if not m:
        issues.append(Issue(rel, "missing front matter: start the file with '---' lines"))
        return None
    try:
        meta = yaml.safe_load(m.group(1))
    except yaml.YAMLError as exc:
        issues.append(Issue(rel, f"cannot read front matter: {str(exc).splitlines()[0]}"))
        return None
    before = len(issues)
    langs = _split_body(m.group(2), rel, issues)
    blocks: dict[str, Any] = {}
    for lang in LANGS:
        if lang not in langs:
            issues.append(Issue(rel, f"missing '# {lang}' section"))
        elif built := _build_blocks(lang, langs[lang], rel, issues):
            blocks[lang] = built
    if len(blocks) == len(LANGS):
        lv, en = blocks["lv"], blocks["en"]
        if lv["picture"]["path"] != en["picture"]["path"]:
            issues.append(Issue(rel, "picture path differs between lv and en"))
        if len(lv["steps"]) != len(en["steps"]):
            issues.append(Issue(rel, "lv and en have a different number of steps"))
    if len(issues) > before:
        return None
    return _validate(Lesson, {"meta": meta, "blocks": blocks}, rel, issues)


def load_directory(root: Path) -> tuple[ContentSet, list[Issue]]:
    """Read every content file under `root`. Format problems come back as issues."""
    issues: list[Issue] = []
    cs = ContentSet(root=root)
    if not root.is_dir():
        return cs, [Issue(str(root), "content directory not found")]

    def rel(p: Path) -> str:
        return p.relative_to(root).as_posix()

    glossary = root / "glossary.yaml"
    if glossary.is_file():
        data = _read_yaml(glossary, "glossary.yaml", issues)
        if (
            not isinstance(data, dict)
            or set(data) != {"terms"}
            or not isinstance(data["terms"], list)
        ):
            issues.append(Issue("glossary.yaml", "expected a mapping with one key: terms (a list)"))
        else:
            for i, raw in enumerate(data["terms"]):
                if term := _validate(Term, raw, f"glossary.yaml[{i}]", issues):
                    cs.glossary.append(Entry(f"glossary.yaml[{i}]", term))
    else:
        issues.append(Issue("glossary.yaml", "missing"))

    course = root / "course.yaml"
    if course.is_file():
        if model := _validate(
            Course, _read_yaml(course, "course.yaml", issues), "course.yaml", issues
        ):
            cs.courses.append(Entry("course.yaml", model))
    else:
        issues.append(Issue("course.yaml", "missing"))

    for mdir in sorted(p for p in root.glob("module-*") if p.is_dir()):
        mfile = mdir / "module.yaml"
        if mfile.is_file():
            data = _read_yaml(mfile, rel(mfile), issues)
            if model := _validate(Module, data, rel(mfile), issues):
                cs.modules.append(Entry(rel(mfile), model))
        else:
            issues.append(Issue(rel(mdir), "missing module.yaml"))
        for sub, suffix in (("lessons", ".md"), ("questions", ".yaml")):
            folder = mdir / sub
            if not folder.is_dir():
                continue
            for f in sorted(folder.iterdir()):
                if f.name.startswith(".") or f.name == "README.md":
                    continue
                if not f.is_file() or f.suffix != suffix:
                    issues.append(Issue(rel(f), f"unexpected file; {sub}/ holds only *{suffix}"))
                elif sub == "lessons":
                    if lesson := parse_lesson(f, rel(f), issues):
                        cs.lessons.append(Entry(rel(f), lesson))
                else:
                    data = _read_yaml(f, rel(f), issues)
                    if not isinstance(data, list):
                        issues.append(Issue(rel(f), "expected a list of questions"))
                        continue
                    for i, raw in enumerate(data):
                        if q := _validate(Question, raw, f"{rel(f)}[{i}]", issues):
                            cs.questions.append(Entry(f"{rel(f)}[{i}]", q))
    return cs, issues


# --- cross-file checks -----------------------------------------------------------------------


def _duplicates(entries: list[Entry], key, kind: str, issues: list[Issue]) -> None:
    seen: dict[str, str] = {}
    for e in entries:
        k = key(e.model)
        if k in seen:
            issues.append(Issue(e.path, f"duplicate {kind} ID '{k}' (also in {seen[k]})"))
        seen.setdefault(k, e.path)


def check_set(cs: ContentSet) -> list[Issue]:
    """Rules that span files: IDs, references, glossary terms, approval, placeholders."""
    issues: list[Issue] = []
    _duplicates(cs.glossary, lambda m: m.id, "term", issues)
    _duplicates(cs.modules, lambda m: m.id, "module", issues)
    _duplicates(cs.lessons, lambda m: m.meta.id, "lesson", issues)
    _duplicates(cs.questions, lambda m: m.id, "question", issues)

    terms = {e.model.id: e.model for e in cs.glossary}
    courses = {e.model.id: e.model for e in cs.courses}
    modules = {e.model.id: e.model for e in cs.modules}
    topics: dict[str, str] = {}  # topic id -> module id
    for e in cs.modules:
        for t in e.model.topics:
            if t.id in topics:
                issues.append(Issue(e.path, f"duplicate topic ID '{t.id}'"))
            topics[t.id] = e.model.id
    lessons = {e.model.meta.id: e.model for e in cs.lessons}

    def approved(item: Item | None) -> bool:
        return item is not None and item.status == "approved"

    def check_terms(path: str, item: Item, used: list[str]) -> None:
        for term_id in used:
            term = terms.get(term_id)
            if term is None:
                issues.append(Issue(path, f"term '{term_id}' is not in glossary.yaml"))
            elif approved(item) and not approved(term):
                issues.append(Issue(path, f"approved item uses draft glossary term '{term_id}'"))

    def check_approved(path: str, item: Item, payload: Any, images: list[str], module: str) -> None:
        if not approved(item):
            for img in images:
                if not (cs.root / module / img).is_file():
                    issues.append(Issue(path, f"image {module}/{img} not found yet", "warning"))
            return
        if has_placeholder(payload):
            issues.append(Issue(path, "approved item still contains a <placeholder>"))
        for img in images:
            if not (cs.root / module / img).is_file():
                issues.append(Issue(path, f"image {module}/{img} not found"))

    for e in cs.modules:
        m = e.model
        if Path(e.path).parent.name != m.id:
            issues.append(Issue(e.path, f"module ID '{m.id}' must match its directory name"))
        course = courses.get(m.course)
        if course is None:
            issues.append(Issue(e.path, f"unknown course '{m.course}'"))
        elif approved(m) and not approved(course):
            issues.append(Issue(e.path, f"approved module under draft course '{m.course}'"))
        check_approved(e.path, m, dump(m), [], m.id)
    for e in cs.courses:
        check_approved(e.path, e.model, dump(e.model), [], "")
    for e in cs.glossary:
        check_approved(e.path, e.model, dump(e.model), [], "")

    for e in cs.lessons:
        meta = e.model.meta
        parts = Path(e.path).parts
        if parts[0] != meta.module:
            issues.append(
                Issue(e.path, f"lesson says module '{meta.module}' but sits in {parts[0]}/")
            )
        if int(meta.id.split(".")[0]) != int(meta.module[-2:]):
            issues.append(Issue(e.path, f"lesson ID '{meta.id}' does not belong to {meta.module}"))
        if not Path(e.path).name.startswith(f"{meta.id}-"):
            issues.append(Issue(e.path, f"file name must start with '{meta.id}-'"))
        module = modules.get(meta.module)
        if module is None:
            issues.append(Issue(e.path, f"unknown module '{meta.module}'"))
        elif topics.get(meta.topic) != meta.module:
            issues.append(Issue(e.path, f"topic '{meta.topic}' is not a topic of {meta.module}"))
        elif approved(meta) and not approved(module):
            issues.append(Issue(e.path, f"approved lesson under draft module '{meta.module}'"))
        check_terms(e.path, meta, meta.terms)
        check_approved(
            e.path, meta, dump(e.model), [e.model.blocks["lv"].picture.path], meta.module
        )

    for e in cs.questions:
        q = e.model
        file_part = e.path.split("[")[0]
        parts = Path(file_part).parts
        lesson = lessons.get(q.lesson)
        if Path(file_part).stem != q.lesson:
            issues.append(Issue(e.path, f"question file must be named '{q.lesson}.yaml'"))
        if lesson is None:
            issues.append(Issue(e.path, f"unknown lesson '{q.lesson}'"))
        elif lesson.meta.module != parts[0]:
            issues.append(
                Issue(e.path, f"lesson '{q.lesson}' is in {lesson.meta.module}, not {parts[0]}")
            )
        elif approved(q) and not approved(lesson.meta):
            issues.append(Issue(e.path, f"approved question under draft lesson '{q.lesson}'"))
        if q.id.split("-")[1] != q.lesson:
            issues.append(
                Issue(e.path, f"question ID '{q.id}' does not belong to lesson {q.lesson}")
            )
        check_terms(e.path, q, q.terms)
        check_approved(e.path, q, dump(q), [q.image] if q.image else [], parts[0])
    return issues


def validate_directory(root: Path) -> tuple[ContentSet, list[Issue]]:
    cs, issues = load_directory(root)
    return cs, issues + check_set(cs)


def errors(issues: list[Issue]) -> list[Issue]:
    return [i for i in issues if i.level == "error"]
