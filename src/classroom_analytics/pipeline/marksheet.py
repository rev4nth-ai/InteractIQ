"""Read marks pasted from a spreadsheet, and say exactly what is wrong with them.

Nothing is guessed. A letter grade is not turned into a number, a missing mark is not a
zero, and a name that only looks like a known student is shown to the teacher.
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from collections import defaultdict
from typing import Any

from classroom_analytics.pipeline.lesson_analytics import fold

MAX_ROWS = 500
MAX_ITEMS = 100
MAX_PROBLEMS = 30

_NAME = {"student", "name", "student name", "full name", "pupil", "pupil name", "learner", "student's name", "name of student"}
_FIRST = {"first name", "firstname", "given name"}
_LAST = {"last name", "lastname", "surname", "family name"}
_REF = {
    "ref", "roll", "roll no", "roll no.", "roll number", "id", "student id", "admission no", "admission number", "reg no",
    "registration no", "registration number", "no", "no.", "number", "s.no", "sr no",
}
_SUMMARY = {
    "total", "total marks", "grand total", "average", "avg", "percentage", "percent", "%", "rank", "grade", "result",
    "remarks", "remark", "comment", "comments", "position", "pass/fail", "status",
}
_MAXIMUM = {"max", "maximum", "max marks", "maximum marks", "out of", "full marks", "total marks", "max. marks"}
_CLASS_ROWS = {"average", "class average", "mean", "total", "highest", "lowest", "median", "maximum mark", "minimum mark"}
_ABSENT = {"ab", "abs", "absent", "-", "--", "\u2013", "\u2014", "n/a", "na", "ex", "exempt", "exempted", "not assessed"}
_GRADE = re.compile(r"^[A-F][+\-*]?$", re.I)
_TOPIC_MAX = re.compile(
    r"^(?P<topic>.*?\S)\s*(?:/|\bout of\b|[(\[]\s*(?:/|out of|max\.?|marks?:?)?)\s*(?P<max>\d+(?:[.,]\d+)?)\s*(?:marks?)?\s*[)\]]?$", re.I
)
_TOPIC_PERCENT = re.compile(r"^(?P<topic>.*?\S)\s*(?:[(\[]\s*%\s*[)\]]|%|\bpercent(?:age)?)$", re.I)
_GARBLED = re.compile("\ufffd|\u00c3[\u0080-\u00bf]|\u00e2\u20ac")


class MarksheetError(ValueError):
    """The uploaded marks cannot be used. Nothing is saved."""


def tidy(text: Any) -> str:
    """One spelling for one name: composed letters and single spaces."""
    return " ".join(unicodedata.normalize("NFC", str(text or "")).split())


def name_key(name: str) -> str:
    return tidy(unicodedata.normalize("NFKC", str(name or ""))).casefold()


def topic_key(topic: str) -> str:
    return " ".join(fold(word) for word in name_key(topic).split())


def _plain(name: str) -> str:
    """Without accents, punctuation, or word order, to compare spellings."""
    letters = "".join(c for c in unicodedata.normalize("NFKD", name_key(name)) if not unicodedata.combining(c))
    return " ".join(sorted(re.findall(r"\w+", letters)))


def _edits(a: str, b: str, limit: int) -> int:
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, start=1):
        previous, row[0] = row[0], i
        for j, y in enumerate(b, start=1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (x != y))
    return row[-1]


def looks_like(a: str, b: str) -> bool:
    """Probably two spellings of one name. "Ben" and "Chen" are two people."""
    a, b = _plain(a), _plain(b)
    limit = 2 if min(len(a), len(b)) >= 12 else 1 if min(len(a), len(b)) >= 6 else 0
    return a == b or (limit > 0 and _edits(a, b, limit) <= limit)


def _read_table(text: str) -> tuple[list[tuple[int, list[str]]], str]:
    text = text.lstrip("\ufeff")
    first = next((line for line in text.splitlines() if line.strip()), "")
    delimiter = max((",", ";", "\t"), key=lambda d: (first.count(d), d == ","))
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    try:
        rows = [(reader.line_num, [tidy(cell) for cell in row]) for row in reader]
    except csv.Error as exc:
        raise MarksheetError("The text could not be read as a table. Copy it from a spreadsheet or save it as CSV.") from exc
    return [(number, row) for number, row in rows if any(row)], delimiter


def _number(cell: str, decimal_comma: bool) -> float | None:
    if decimal_comma and re.fullmatch(r"\d+,\d+", cell):
        cell = cell.replace(",", ".")
    return float(cell) if re.fullmatch(r"\d+(?:\.\d+)?|\.\d+", cell) else None


def read_marksheet(text: str) -> dict[str, Any]:
    """
    Read ``Student, Ref, Fractions/10, Decimals/5`` and the usual variations of it.

    Returns items, students, and every error and warning. The marks may be used only when
    there are no errors. A blank mark means not assessed.
    """
    errors: list[str] = []
    warnings: list[str] = []
    empty = {"items": [], "students": [], "errors": errors, "warnings": warnings}
    try:
        rows, delimiter = _read_table(text)
    except MarksheetError as exc:
        errors.append(str(exc))
        return empty
    if len(rows) < 2:
        errors.append("The file needs a header row and at least one student row.")
        return empty
    if _GARBLED.search(text):
        errors.append('Some letters are garbled. In Excel, save the file as "CSV UTF-8" and choose it again.')
        return empty

    header = [cell.casefold() for cell in rows[0][1]]
    names = [i for i, cell in enumerate(header) if cell in _NAME][:1]
    if not names and set(header) & _FIRST and set(header) & _LAST:
        names = [next(i for i, c in enumerate(header) if c in _FIRST), next(i for i, c in enumerate(header) if c in _LAST)]
    refs = [i for i, cell in enumerate(header) if cell in _REF][:1]
    if not names or min(names) > 2:
        errors.append('The first column must be named "Student".')
        return empty
    body = rows[1:]
    maximum_row: list[str] = []
    if tidy(body[0][1][names[0]] if names[0] < len(body[0][1]) else "").casefold() in _MAXIMUM or body[0][1][0].casefold() in _MAXIMUM:
        maximum_row, body = body[0][1], body[1:]

    decimal_comma = delimiter != ","
    items: list[dict[str, Any]] = []
    columns: list[int] = []
    ignored = []
    for i, cell in enumerate(rows[0][1]):
        if i in names or i in refs:
            continue
        if not cell:
            if any(i < len(row) and row[i] for _, row in body):
                errors.append(f"Column {i + 1} has marks but no heading.")
            continue
        if cell.casefold() in _SUMMARY:
            ignored.append(cell)
            continue
        found = _TOPIC_MAX.match(cell)
        percent = None if found else _TOPIC_PERCENT.match(cell)
        given = _number(maximum_row[i], decimal_comma) if i < len(maximum_row) else None
        maximum = _number(found["max"].replace(",", "."), False) if found else 100.0 if percent else given
        topic = tidy((found or percent)["topic"] if (found or percent) else cell)[:120]
        if maximum is None or not 0 < maximum <= 1000 or not re.search(r"\w", topic):
            errors.append(f'Column {i + 1} must look like "Topic/10" (topic, then maximum marks up to 1000).')
            continue
        items.append({"topic": topic, "max_marks": maximum})
        columns.append(i)
    if ignored:
        warnings.append(f"Not used, because InteractIQ works them out itself: {', '.join(ignored)}.")
    if not items and not errors:
        errors.append("Add at least one marks column, for example Fractions/10.")
    if len(items) > MAX_ITEMS or len(body) > MAX_ROWS:
        errors.append(f"A file can hold up to {MAX_ITEMS} columns of marks and {MAX_ROWS} students.")
    if errors:
        return empty

    # In a column of marks a lone "A" means absent. Beside a "B+" it is a grade.
    graded = set()
    for i in columns:
        cells = [row[i] for _, row in body if i < len(row) and row[i]]
        letters = [c for c in cells if _GRADE.match(c)]
        if any(c.casefold() != "a" for c in letters) or (letters and len(letters) == len(cells)):
            graded.add(i)
            errors.append(f'Column {i + 1} has letter grades. They cannot be turned into marks without guessing, so enter the marks.')

    students: list[dict[str, Any]] = []
    absent = 0
    seen: dict[str, tuple[int, str | None]] = {}
    for number, row in body:
        cells = row + [""] * (len(header) - len(row))
        name = tidy(" ".join(cells[i] for i in names))[:160]
        ref = (cells[refs[0]][:80] or None) if refs else None
        if any(cells[len(header) :]):
            errors.append(f"Row {number} has more cells than the header.")
            continue
        if not name:
            errors.append(f"Row {number} has no student name.")
            continue
        if name.casefold() in _CLASS_ROWS:
            warnings.append(f'Row {number} ("{name}") is not a student and was left out.')
            continue
        key = name_key(name)
        if key in seen and (ref is None or seen[key][1] is None or seen[key][1].casefold() == ref.casefold()):
            errors.append(f"Row {number} repeats a student ({name}, also in row {seen[key][0]}). Add a Ref column to tell them apart.")
            continue
        seen[key] = (number, ref)
        marks: list[float | None] = []
        for item, i in zip(items, columns):
            cell = cells[i]
            if not cell or cell.casefold() in _ABSENT or (cell.casefold() == "a" and i not in graded):
                absent += bool(cell)
                marks.append(None)
                continue
            if i in graded:
                marks.append(None)
                continue
            value = _number(cell, decimal_comma)
            if value is None and cell.endswith("%"):
                share = _number(cell[:-1].strip(), decimal_comma)
                value = None if share is None or share > 100 else round(share * item["max_marks"] / 100, 4)
            fraction = re.fullmatch(r"(\S+)\s*/\s*(\S+)", cell)
            if value is None and fraction and _number(fraction[2], decimal_comma) == item["max_marks"]:
                value = _number(fraction[1], decimal_comma)
            if value is None or not 0 <= value <= item["max_marks"]:
                errors.append(f"Row {number}, {name}: {item['topic']} must be a number from 0 to {item['max_marks']:g}, or blank. It says \"{cell[:20]}\".")
            marks.append(value)
        students.append({"display_name": name, "external_ref": ref, "marks": marks, "row": number})
    if absent:
        warnings.append(f"{absent} cell{'' if absent == 1 else 's'} marked absent or exempt {'counts' if absent == 1 else 'count'} as not assessed, never as zero.")
    if not students and not errors:
        errors.append("The file needs a header row and at least one student row.")
    return {"items": items, "students": students, "errors": errors, "warnings": warnings}


def read_names(text: str) -> tuple[list[dict[str, Any]], list[str]]:
    """A class list: one student on each line, with an optional ref. A header row is optional."""
    try:
        rows, _ = _read_table(text)
    except MarksheetError as exc:
        return [], [str(exc)]
    if _GARBLED.search(text):
        return [], ['Some letters are garbled. In Excel, save the file as "CSV UTF-8" and choose it again.']
    if rows and rows[0][1][0].casefold() in _NAME:
        rows = rows[1:]
    errors: list[str] = []
    out: list[dict[str, Any]] = []
    seen: dict[tuple[str, str], int] = {}
    if len(rows) > MAX_ROWS:
        return [], [f"A class list can hold up to {MAX_ROWS} students."]
    for number, row in rows:
        name, ref = row[0][:160], (row[1][:80] or None) if len(row) > 1 else None
        key = (name_key(name), (ref or "").casefold())
        if not name or not re.search(r"[^\W\d_]", name):
            errors.append(f"Row {number} has no student name.")
        elif key in seen:
            errors.append(f"Row {number} repeats {name} from row {seen[key]}.")
        else:
            seen[key] = number
            out.append({"display_name": name, "external_ref": ref, "row": number})
    if not out and not errors:
        errors.append("Enter at least one student name.")
    return out, errors


def read_answers(text: str, option_counts: list[int]) -> dict[str, Any]:
    """Read ``Student, Ref, Q1, Q2`` with the letter each student chose. A blank means no answer."""
    errors: list[str] = []
    try:
        rows, _ = _read_table(text)
    except MarksheetError as exc:
        return {"students": [], "errors": [str(exc)]}
    header = [cell.casefold() for cell in rows[0][1]] if rows else []
    if len(rows) < 2 or header[0] not in _NAME:
        return {"students": [], "errors": ['Start with a header row such as "Student,Q1,Q2", then one row for each student.']}
    first = 2 if len(header) > 1 and header[1] in _REF else 1
    if len(header) - first != len(option_counts):
        return {"students": [], "errors": [f"This quiz has {len(option_counts)} questions, but the header names {len(header) - first}."]}
    students = []
    for number, row in rows[1:]:
        cells = row + [""] * (len(header) - len(row))
        if not cells[0]:
            errors.append(f"Row {number} has no student name.")
            continue
        answers: list[int | None] = []
        for question, (cell, options) in enumerate(zip(cells[first:], option_counts), start=1):
            letter = cell.strip("().").upper()
            choice = ord(letter) - 65 if len(letter) == 1 else -1
            if not cell or cell.casefold() in _ABSENT:
                answers.append(None)
            elif 0 <= choice < options:
                answers.append(choice)
            else:
                errors.append(f"Row {number}, {cells[0]}: question {question} must be a letter from A to {chr(64 + options)}, or blank.")
        students.append({"display_name": cells[0][:160], "external_ref": (cells[1][:80] or None) if first == 2 else None, "answers": answers, "row": number})
    return {"students": students, "errors": errors}


def explain(errors: list[str]) -> str:
    more = len(errors) - 3
    return " ".join(errors[:3]) + (f" And {more} more problem{'' if more == 1 else 's'}." if more > 0 else "")


def parse_marksheet(text: str) -> dict[str, Any]:
    """The marks, or ``MarksheetError``. A partly wrong sheet is never half used."""
    sheet = read_marksheet(text)
    if sheet["errors"]:
        raise MarksheetError(explain(sheet["errors"]))
    return sheet


def match_students(rows: list[dict[str, Any]], existing: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
    """
    Decide which row is which student of the class. Returns one match per row, and errors.

    A ref decides first, then the exact name. A similar spelling is only reported, because
    two students can have almost the same name.
    """
    by_ref = {str(s["external_ref"]).casefold(): s for s in existing if s.get("external_ref")}
    by_name: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for student in existing:
        by_name[name_key(student["display_name"])].append(student)
    matches: list[dict[str, Any]] = []
    errors: list[str] = []
    taken: dict[str, int] = {}
    for row in rows:
        name, ref, number = row["display_name"], row.get("external_ref"), row.get("row", 0)
        found: dict[str, Any] | None = None
        similar: dict[str, Any] | None = None
        if ref and ref.casefold() in by_ref:
            found = by_ref[ref.casefold()]
            if not looks_like(found["display_name"], name) and not set(_plain(name).split()) & set(_plain(found["display_name"]).split()):
                errors.append(f"Row {number}: ref {ref} belongs to {found['display_name']} in this class, not {name}. Correct the ref or the name.")
        else:
            same = by_name.get(name_key(name), [])
            free = [s for s in same if not s.get("external_ref")] if ref else same
            if len(free) == 1:
                found = free[0]
            elif len(free) > 1:
                errors.append(f"Row {number}: more than one student is called {name}. Add a Ref column with their numbers.")
            elif not same:
                similar = next((s for s in existing if looks_like(s["display_name"], name) and not (ref and s.get("external_ref"))), None)
        if found is not None:
            if found["student_id"] in taken:
                errors.append(f"Rows {taken[found['student_id']]} and {number} are the same student, {found['display_name']}.")
            taken[found["student_id"]] = number
        matches.append(
            {
                "row": number,
                "display_name": name,
                "student_id": found["student_id"] if found else None,
                "status": "known" if found else "similar" if similar else "new",
                "similar_to": {k: similar[k] for k in ("student_id", "display_name")} if similar else None,
            }
        )
    return matches, errors


def match_topics(items: list[dict[str, Any]], known: list[str]) -> list[dict[str, Any]]:
    """Use the spelling a classroom already has, and point out near misses."""
    by_key = {topic_key(topic): topic for topic in reversed(known)}
    out = []
    for item in items:
        same = by_key.get(topic_key(item["topic"]))
        similar = None if same else next((topic for topic in known if looks_like(topic, item["topic"])), None)
        out.append({**item, "topic": same or item["topic"], "similar_to": similar})
    return out
