"""Хранилище: состояние в JSON (атомарная запись), импорт и экспорт CSV/JSON.

Файл пишется во временный файл рядом с целевым, затем os.replace() подменяет
его одной операцией: при сбое старый файл остаётся целым.
"""

from __future__ import annotations

import contextlib
import csv
import io
import json
import os
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Iterable

from course_tracker.exceptions import CourseTrackerError, StorageError, ValidationError
from course_tracker.models import Lab, Student, Submission
from course_tracker.services import Course, log_call

REPORT_COLUMNS = (
    "student_id", "full_name", "group", "attempts", "completed", "total_labs",
    "best_score", "best_max", "average_percent", "category",
)


# --- состояние курса <-> словарь ---------------------------------------------------

def course_to_dict(course: Course) -> dict:
    return {
        "students": [s.to_dict() for s in course.list_students("id")],
        "labs": [lab.to_dict() for lab in course.list_labs()],
        "submissions": [s.to_dict() for s in course.iter_submissions()],
    }


def course_from_dict(data: dict) -> Course:
    """Любая проблема формата превращается в StorageError."""
    try:
        if not isinstance(data, dict):
            raise StorageError("Неподдерживаемый формат")
        course = Course()
        for item in data["students"]:
            course.add_student(Student.from_dict(item))
        for item in data["labs"]:
            course.add_lab(Lab.from_dict(item))
        for item in data["submissions"]:
            lab = course.get_lab(item["lab_id"])
            course.add_submission(Submission.from_dict(item, lab.max_score))
        return course
    except StorageError:
        raise
    except KeyError as exc:
        raise StorageError(f"В данных отсутствует поле {exc}") from exc
    except (TypeError, AttributeError) as exc:
        raise StorageError(f"Неверная структура данных: {exc}") from exc
    except CourseTrackerError as exc:
        raise StorageError(f"Данные нарушают инварианты: {exc}") from exc


# атомарная запись

def _atomic_write(path: str | Path, text: str) -> None:
    path = Path(path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    except OSError as exc:
        raise StorageError(f"Не удалось подготовить запись {path}: {exc}") from exc
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException as exc:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        if isinstance(exc, OSError):
            raise StorageError(f"Не удалось записать {path}: {exc}") from exc
        raise


@log_call
def save_state(course: Course, path: str | Path) -> None:
    try:
        text = json.dumps(course_to_dict(course), ensure_ascii=False, indent=2)
    except (TypeError, ValueError) as exc:  # до записи: диск не затрагивается
        raise StorageError(f"Состояние не сериализуется в JSON: {exc}") from exc
    _atomic_write(path, text)


@log_call
def load_state(path: str | Path) -> Course:
    """Нет файла (первый запуск) -> пустой курс; повреждён -> StorageError."""
    path = Path(path)
    if not path.exists():
        return Course()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise StorageError(f"Не удалось прочитать {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise StorageError(f"Файл {path} повреждён (не JSON): {exc}") from exc
    return course_from_dict(data)


# --- импорт CSV ---------------------------------------------------------------------------

def _rows(lines: Iterable[str], required: tuple[str, ...]):
    reader = csv.DictReader(lines)
    missing = [c for c in required if c not in (reader.fieldnames or [])]
    if missing:
        raise StorageError(f"В CSV нет обязательных столбцов: {', '.join(missing)}")
    return reader


def import_students(course: Course, lines: Iterable[str]) -> tuple[int, list[tuple[int, str]]]:
    """Столбцы student_id, full_name, group. Возвращает (принято, [(строка, причина)])."""
    reader = _rows(lines, ("student_id", "full_name", "group"))
    accepted, errors = 0, []
    for row in reader:
        try:
            course.add_student(Student(row["student_id"], row["full_name"], row["group"]))
            accepted += 1
        except CourseTrackerError as exc:  # одна плохая строка не останавливает импорт
            errors.append((reader.line_num, str(exc)))
    return accepted, errors


def import_submissions(course: Course, lines: Iterable[str]) -> tuple[int, list[tuple[int, str]]]:
    """Столбцы student_id, lab_id, score [, comment, status]."""
    reader = _rows(lines, ("student_id", "lab_id", "score"))
    accepted, errors = 0, []
    for row in reader:
        try:
            status = (row.get("status") or "submitted").strip().lower()
            if status not in Submission.VALID_STATUSES:
                raise ValidationError(f"Неизвестный статус: {status!r}")
            try:
                score = float(str(row["score"]).replace(",", "."))
            except ValueError:
                raise ValidationError(f"Некорректное число: {row['score']!r}") from None
            submission = course.submit(row["student_id"], row["lab_id"], score, row.get("comment") or "")
            if status == "accepted":
                submission.accept()
            elif status == "rejected":
                submission.reject()
            accepted += 1
        except CourseTrackerError as exc:
            errors.append((reader.line_num, str(exc)))
    return accepted, errors


# --- экспорт ----------------------------------------------------------------------------------

@log_call
def export_json(course: Course, path: str | Path) -> None:
    report = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "group": course.group_report(),
        "students": list(course.iter_report_rows()),
        "labs": [course.lab_report(lab.lab_id) for lab in course.list_labs()],
    }
    _atomic_write(path, json.dumps(report, ensure_ascii=False, indent=2))


@log_call
def export_csv(course: Course, path: str | Path) -> None:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(REPORT_COLUMNS)
    for row in course.iter_report_rows():  # генератор: строки не копятся в списке
        writer.writerow(["" if row[c] is None else row[c] for c in REPORT_COLUMNS])
    _atomic_write(path, buffer.getvalue())
