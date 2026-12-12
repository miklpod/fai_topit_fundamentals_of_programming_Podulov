from datetime import date, datetime

import pytest

from course_tracker.exceptions import ValidationError
from course_tracker.models import Lab, Student, Submission


def test_student_is_created():
    student = Student("s001", "Анна Смирнова", "P3120")

    assert student.student_id == "s001"
    assert student.full_name == "Анна Смирнова"
    assert student.group == "P3120"
    assert student.is_active is True
    assert isinstance(student.registration_date, date)


@pytest.mark.parametrize(
    ("student_id", "full_name", "group"),
    [
        ("", "Анна Смирнова", "P3120"),
        ("s 001", "Анна Смирнова", "P3120"),
        ("s001", "", "P3120"),
        ("s001", "   ", "P3120"),
        ("s001", "Анна Смирнова", ""),
        ("s001", "Анна Смирнова", "   "),
    ],
)
def test_student_rejects_invalid_fields(student_id, full_name, group):
    with pytest.raises(ValidationError):
        Student(student_id, full_name, group)


def test_student_deactivate_and_activate():
    student = Student("s001", "Анна Смирнова", "P3120")
    student.deactivate()
    assert student.is_active is False
    student.activate()
    assert student.is_active is True


def test_lab_is_created_with_normalized_tags():
    lab = Lab(
        lab_id="lab_01",
        title="Базовые типы",
        description="Знакомство с типами данных",
        max_score=100,
        deadline="2026-10-15",
        tags=[" Python ", "python", "", "  ", "TYPES"],
    )

    assert lab.lab_id == "lab_01"
    assert lab.title == "Базовые типы"
    assert lab.max_score == 100
    assert lab.deadline == "2026-10-15"
    assert lab.tags == {"python", "types"}


@pytest.mark.parametrize(
    ("lab_id", "title", "max_score"),
    [
        ("", "Базовые типы", 100),
        ("lab 01", "Базовые типы", 100),
        ("lab_01", "   ", 100),
        ("lab_01", "Базовые типы", 0),
        ("lab_01", "Базовые типы", -5),
        ("lab_01", "Базовые типы", True),
    ],
)
def test_lab_rejects_invalid_fields(lab_id, title, max_score):
    with pytest.raises(ValidationError):
        Lab(lab_id, title, max_score=max_score)


def test_submission_rejects_too_large_score():
    with pytest.raises(ValidationError):
        Submission(
            student_id="s001",
            lab_id="lab_01",
            attempt=1,
            score=101,
        )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"student_id": "", "lab_id": "lab_01", "attempt": 1, "score": 50},
        {"student_id": "s001", "lab_id": "", "attempt": 1, "score": 50},
        {"student_id": "s001", "lab_id": "lab_01", "attempt": 0, "score": 50},
        {"student_id": "s001", "lab_id": "lab_01", "attempt": 1, "score": -1},
        {"student_id": "s001", "lab_id": "lab_01", "attempt": 1, "score": 60, "max_score": 50},
    ],
)
def test_submission_rejects_invalid_values(kwargs):
    with pytest.raises(ValidationError):
        Submission(**kwargs)


def test_submission_accept_and_reject():
    sub = Submission("s001", "lab_01", attempt=1, score=87.5, comment="Первая попытка")

    assert sub.status == "submitted"
    assert isinstance(sub.submitted_at, datetime)

    sub.accept()
    assert sub.status == "accepted"

    sub.reject("Нужна доработка")
    assert sub.status == "rejected"
    assert sub.comment == "Нужна доработка"
