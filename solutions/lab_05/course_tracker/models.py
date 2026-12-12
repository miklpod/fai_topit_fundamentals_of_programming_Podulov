"""Модели предметной области CourseTracker: Student, Lab, Submission.

Модели проверяют собственные инварианты и ничего не знают о хранилище, CLI и
курсе в целом. Все нарушения сообщаются через ValidationError.
"""

from __future__ import annotations

from datetime import date, datetime

from course_tracker.exceptions import ValidationError


def normalize_tags(raw) -> set[str]:
    """'Python, TYPES,,python' -> {'python', 'types'}: без пробелов, регистра, пустых и повторов."""
    if isinstance(raw, str):
        raw = raw.split(",")
    return {tag.strip().lower() for tag in raw if tag.strip()}


def _is_number(value) -> bool:
    """int или float, но не bool (True == 1 — типичная ловушка)."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _check_id(value, what: str) -> None:
    if not isinstance(value, str) or not value or any(ch.isspace() for ch in value):
        raise ValidationError(f"Некорректный ID {what}: {value!r} (не пустой, без пробелов)")


class Student:
    """Студент: идентификатор, имя, группа, дата регистрации, признак активности."""

    def __init__(self, student_id: str, full_name: str, group: str):
        _check_id(student_id, "студента")
        if not isinstance(full_name, str) or not full_name.strip():
            raise ValidationError("Имя студента не может быть пустым")
        if not isinstance(group, str) or not group.strip():
            raise ValidationError("Группа студента не может быть пустой")

        self.student_id = student_id
        self.full_name = full_name.strip()
        self.group = group.strip()
        self.registration_date = date.today()
        self.is_active = True

    @staticmethod
    def is_valid_id(identifier: object) -> bool:
        return isinstance(identifier, str) and bool(identifier) and not any(
            ch.isspace() for ch in identifier
        )

    def deactivate(self) -> None:
        self.is_active = False

    def activate(self) -> None:
        self.is_active = True

    def to_dict(self) -> dict:
        return {
            "student_id": self.student_id,
            "full_name": self.full_name,
            "group": self.group,
            "registration_date": self.registration_date.isoformat(),
            "is_active": self.is_active,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Student":
        student = cls(data["student_id"], data["full_name"], data["group"])
        try:
            student.registration_date = date.fromisoformat(data["registration_date"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValidationError(f"Некорректная дата регистрации: {exc}") from exc
        if not isinstance(data.get("is_active"), bool):
            raise ValidationError("Поле is_active должно быть true/false")
        student.is_active = data["is_active"]
        return student

    def __str__(self) -> str:
        state = "активен" if self.is_active else "деактивирован"
        return f"{self.student_id}  {self.full_name}  {self.group}  ({state})"

    def __repr__(self) -> str:
        return f"Student({self.student_id!r}, {self.full_name!r}, {self.group!r})"


class Lab:
    """Лабораторная работа: идентификатор, название, описание, максимум, срок, теги."""

    def __init__(self, lab_id, title, description="", max_score=100, deadline=None, tags=()):
        _check_id(lab_id, "лабораторной")
        if not isinstance(title, str) or not title.strip():
            raise ValidationError("Название лабораторной не может быть пустым")
        if not _is_number(max_score) or max_score <= 0:
            raise ValidationError("Максимальный результат должен быть положительным числом")

        self.lab_id = lab_id
        self.title = title.strip()
        self.description = description.strip() if isinstance(description, str) else ""
        self.max_score = max_score
        self.deadline = self._parse_deadline(deadline)
        self.tags: set[str] = normalize_tags(tags)

    @staticmethod
    def _parse_deadline(deadline) -> str | None:
        """Срок хранится строкой ISO (ГГГГ-ММ-ДД): так он без преобразований
        попадает в JSON. Формат проверяется при создании."""
        if deadline is None or deadline == "":
            return None
        if isinstance(deadline, datetime):
            deadline = deadline.date()
        if isinstance(deadline, date):
            return deadline.isoformat()
        try:
            return date.fromisoformat(deadline).isoformat()
        except (TypeError, ValueError) as exc:
            raise ValidationError(f"Некорректная дата {deadline!r}, ожидается ГГГГ-ММ-ДД") from exc

    def matches(self, query: str) -> bool:
        """Поиск по названию, описанию и тегам без учёта регистра."""
        needle = query.casefold()
        return (
            needle in self.title.casefold()
            or needle in self.description.casefold()
            or any(needle in tag for tag in self.tags)
        )

    def to_dict(self) -> dict:
        return {
            "lab_id": self.lab_id,
            "title": self.title,
            "description": self.description,
            "max_score": self.max_score,
            "deadline": self.deadline,
            "tags": sorted(self.tags),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Lab":
        return cls(
            data["lab_id"],
            data["title"],
            data.get("description", ""),
            data["max_score"],
            data.get("deadline"),
            data.get("tags", ()),
        )

    def __str__(self) -> str:
        tags = ",".join(sorted(self.tags)) or "-"
        return f"{self.lab_id}  {self.title}  макс. {self.max_score:g}  срок: {self.deadline or '-'}  теги: {tags}"

    def __repr__(self) -> str:
        return f"Lab({self.lab_id!r}, {self.title!r}, max_score={self.max_score!r})"


class Submission:
    """Попытка сдачи. Номер попытки назначает курс (Course.submit), не пользователь."""

    VALID_STATUSES = ("submitted", "accepted", "rejected")

    def __init__(self, student_id, lab_id, attempt, score, comment="", max_score=100):
        _check_id(student_id, "студента")
        _check_id(lab_id, "лабораторной")
        if not isinstance(attempt, int) or isinstance(attempt, bool) or attempt <= 0:
            raise ValidationError("Номер попытки должен быть положительным целым числом")
        if not _is_number(score) or not 0 <= score <= max_score:
            raise ValidationError(f"Результат должен быть числом от 0 до {max_score:g}")

        self.student_id = student_id
        self.lab_id = lab_id
        self.attempt = attempt
        self.score = score
        self.submitted_at = datetime.now()
        self.comment = comment if isinstance(comment, str) else str(comment)
        self.status = "submitted"

    def accept(self) -> None:
        self.status = "accepted"

    def reject(self, comment: str = "") -> None:
        self.status = "rejected"
        if comment:
            self.comment = comment

    @property
    def is_accepted(self) -> bool:
        return self.status == "accepted"

    def to_dict(self) -> dict:
        return {
            "student_id": self.student_id,
            "lab_id": self.lab_id,
            "attempt": self.attempt,
            "score": self.score,
            "submitted_at": self.submitted_at.isoformat(),
            "comment": self.comment,
            "status": self.status,
        }

    @classmethod
    def from_dict(cls, data: dict, max_score=100) -> "Submission":
        sub = cls(
            data["student_id"], data["lab_id"], data["attempt"], data["score"],
            data.get("comment", ""), max_score=max_score,
        )
        try:
            sub.submitted_at = datetime.fromisoformat(data["submitted_at"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValidationError(f"Некорректное время сдачи: {exc}") from exc
        if data.get("status") not in cls.VALID_STATUSES:
            raise ValidationError(f"Неизвестный статус попытки: {data.get('status')!r}")
        sub.status = data["status"]
        return sub

    def __repr__(self) -> str:
        return (
            f"Submission({self.student_id!r}, {self.lab_id!r}, "
            f"attempt={self.attempt!r}, score={self.score!r}, status={self.status!r})"
        )
