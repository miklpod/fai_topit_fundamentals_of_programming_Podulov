"""Сервисный слой: курс, транзакция, отчёты, замеры памяти.

Правила подсчёта (в задании не заданы, выбраны здесь):
  * результатом считаются только принятые попытки (accepted);
    результат по работе — лучший балл среди принятых;
  * работа сдана, если есть хотя бы одна принятая попытка;
  * средний результат студента — среднее процентов (балл / максимум работы)
    по сданным работам;
  * в списке несданных не участвуют деактивированные студенты.
"""

import copy
import functools
import logging
import sys
import tracemalloc
from typing import Callable, Iterator

from course_tracker.exceptions import (
    CourseTrackerError,
    DuplicateError,
    NotFoundError,
    StateError,
    ValidationError,
)
from course_tracker.models import Lab, Student, Submission

logger = logging.getLogger("course_tracker")
logger.addHandler(logging.NullHandler())  # без setup_logging журнал никуда не пишется

CATEGORIES = ("Отлично", "Хорошо", "Удовлетворительно", "Неудовлетворительно")
NO_RESULTS = "Нет результатов"
SORT_KEYS = ("id", "name", "group")


def log_call(func: Callable) -> Callable:
    """Декоратор: пишет в журнал вызов, успех и исключение; исключение пробрасывает."""

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        name = func.__qualname__
        logger.info("вызов %s", name)
        try:
            result = func(*args, **kwargs)
        except CourseTrackerError as exc:
            logger.warning("%s отклонено: %s: %s", name, type(exc).__name__, exc)
            raise
        except Exception:
            logger.exception("%s: непредвиденная ошибка", name)
            raise
        logger.info("%s выполнено", name)
        return result

    return wrapper


def mean(values: list[float]) -> float | None:
    """Среднее; для пустого списка None (из lab_03)."""
    return sum(values) / len(values) if values else None


def classify(percent: float | None) -> str:
    """Категория по проценту: >=90, >=75, >=60, иначе низшая (из lab_03)."""
    if percent is None:
        return NO_RESULTS
    if percent >= 90:
        return CATEGORIES[0]
    if percent >= 75:
        return CATEGORIES[1]
    if percent >= 60:
        return CATEGORIES[2]
    return CATEGORIES[3]


def distribution(percents: list[float]) -> dict[str, int]:
    """Сколько результатов попало в каждую категорию."""
    counts = {name: 0 for name in CATEGORIES}
    for percent in percents:
        counts[classify(percent)] += 1
    return counts


class SubmissionHistory:
    """Повторно обходимая история попыток студента.

    Хранит не данные, а способ их получить: каждый обход создаёт новый
    генератор, поэтому историю можно обходить много раз, а два одновременных
    обхода не влияют друг на друга.
    """

    def __init__(self, course: "Course", student_id: str) -> None:
        self._course = course
        self._student_id = student_id

    def __iter__(self) -> Iterator[Submission]:
        return self._course.iter_submissions(self._student_id)


class Course:
    """Учебный курс.

    _students: dict[id -> Student]; _labs: dict[id -> Lab];
    _attempts: dict[student_id -> dict[lab_id -> list[Submission]]] —
    следующий номер попытки это len(список) + 1, история студента берётся
    без просмотра чужих записей.
    """

    def __init__(self) -> None:
        self._students: dict[str, Student] = {}
        self._labs: dict[str, Lab] = {}
        self._attempts: dict[str, dict[str, list[Submission]]] = {}

    def __len__(self) -> int:
        return len(self._students)

    def __iter__(self) -> Iterator[Student]:
        return iter(self._students.values())

    def __contains__(self, student_id: object) -> bool:
        return student_id in self._students

    def __repr__(self) -> str:
        students, labs, attempts = self.counts()
        return f"Course(students={students}, labs={labs}, attempts={attempts})"

    def counts(self) -> tuple[int, int, int]:
        """(студенты, работы, попытки)."""
        attempts = sum(len(items) for by_lab in self._attempts.values() for items in by_lab.values())
        return len(self._students), len(self._labs), attempts

    def sizes(self) -> dict[str, int]:
        """Размеры внешних коллекций, sys.getsizeof (вложенные объекты не считаются)."""
        return {
            "студенты (dict)": sys.getsizeof(self._students),
            "работы (dict)": sys.getsizeof(self._labs),
            "попытки (dict)": sys.getsizeof(self._attempts),
        }

    # студенты и работы

    @log_call
    def add_student(self, student: Student) -> Student:
        if student.student_id in self._students:
            raise DuplicateError(f"Студент {student.student_id} уже зарегистрирован")
        self._students[student.student_id] = student
        return student

    @log_call
    def add_lab(self, lab: Lab) -> Lab:
        if lab.lab_id in self._labs:
            raise DuplicateError(f"Лабораторная {lab.lab_id} уже существует")
        self._labs[lab.lab_id] = lab
        return lab

    def get_student(self, student_id: str) -> Student:
        try:
            return self._students[student_id]
        except KeyError:
            raise NotFoundError(f"Студент {student_id} не найден") from None

    def get_lab(self, lab_id: str) -> Lab:
        try:
            return self._labs[lab_id]
        except KeyError:
            raise NotFoundError(f"Лабораторная {lab_id} не найдена") from None

    @log_call
    def set_active(self, student_id: str, active: bool) -> Student:
        student = self.get_student(student_id)
        student.activate() if active else student.deactivate()
        return student

    def list_students(self, sort_by: str = "id") -> list[Student]:
        keys = {
            "id": lambda s: s.student_id,
            "name": lambda s: (s.full_name.casefold(), s.student_id),
            "group": lambda s: (s.group.casefold(), s.full_name.casefold()),
        }
        if sort_by not in keys:
            raise ValidationError(f"Сортировка '{sort_by}' не поддерживается: {', '.join(SORT_KEYS)}")
        return sorted(self._students.values(), key=keys[sort_by])

    def list_labs(self) -> list[Lab]:
        return sorted(self._labs.values(), key=lambda lab: lab.lab_id)

    def find_students(self, query: str) -> list[Student]:
        """Подстрока без учёта регистра в имени, id или группе."""
        needle = query.casefold()
        found = (
            s for s in self._students.values()
            if needle in s.full_name.casefold() or needle in s.student_id.casefold()
            or needle in s.group.casefold()
        )
        return sorted(found, key=lambda s: s.student_id)

    def find_labs(self, query: str) -> list[Lab]:
        return [lab for lab in self.list_labs() if lab.matches(query)]

    # попытки

    @log_call
    def submit(self, student_id: str, lab_id: str, score: float, comment: str = "") -> Submission:
        """Новая попытка; номер назначает приложение."""
        student = self.get_student(student_id)
        lab = self.get_lab(lab_id)
        if not student.is_active:
            raise StateError(f"Студент {student_id} деактивирован: новые попытки не принимаются")
        number = len(self._attempts.get(student_id, {}).get(lab_id, ())) + 1
        # Объект создаётся (и проверяется) до изменения словаря: при ошибке
        # в _attempts не остаётся пустых записей.
        submission = Submission(student_id, lab_id, number, score, comment, max_score=lab.max_score)
        self._attempts.setdefault(student_id, {}).setdefault(lab_id, []).append(submission)
        return submission

    def add_submission(self, submission: Submission) -> Submission:
        """Добавление готовой попытки при загрузке: проверяет ссылки и нумерацию."""
        lab = self.get_lab(submission.lab_id)
        self.get_student(submission.student_id)
        if not 0 <= submission.score <= lab.max_score:
            raise ValidationError(f"Результат {submission.score} выходит за пределы работы {lab.lab_id}")
        items = self._attempts.setdefault(submission.student_id, {}).setdefault(submission.lab_id, [])
        if submission.attempt != len(items) + 1:
            raise ValidationError(f"Нарушена нумерация попыток {submission.student_id}/{submission.lab_id}")
        items.append(submission)
        return submission

    def get_attempt(self, student_id: str, lab_id: str, attempt: int) -> Submission:
        self.get_student(student_id)
        self.get_lab(lab_id)
        items = self._attempts.get(student_id, {}).get(lab_id, [])
        if not 1 <= attempt <= len(items):
            raise NotFoundError(f"Попытка № {attempt} по {lab_id} у студента {student_id} не найдена")
        return items[attempt - 1]

    @log_call
    def accept(self, student_id: str, lab_id: str, attempt: int) -> Submission:
        submission = self.get_attempt(student_id, lab_id, attempt)
        submission.accept()
        return submission

    @log_call
    def reject(self, student_id: str, lab_id: str, attempt: int, comment: str = "") -> Submission:
        submission = self.get_attempt(student_id, lab_id, attempt)
        submission.reject(comment)
        return submission

    def iter_submissions(self, student_id: str | None = None) -> Iterator[Submission]:
        """Генератор попыток по порядку (студент, работа, номер)."""
        for sid in [student_id] if student_id is not None else sorted(self._attempts):
            by_lab = self._attempts.get(sid, {})
            for lab_id in sorted(by_lab):
                yield from by_lab[lab_id]

    def history(self, student_id: str) -> SubmissionHistory:
        self.get_student(student_id)
        return SubmissionHistory(self, student_id)

    # статистика

    def best_score(self, student_id: str, lab_id: str) -> float | None:
        """Лучший балл среди принятых попыток или None."""
        scores = [s.score for s in self._attempts.get(student_id, {}).get(lab_id, ()) if s.is_accepted]
        return max(scores) if scores else None

    def completed_labs(self, student_id: str) -> dict[str, float]:
        """{lab_id: лучший принятый балл} по сданным работам студента."""
        result = {}
        for lab_id in self._attempts.get(student_id, {}):
            best = self.best_score(student_id, lab_id)
            if best is not None:
                result[lab_id] = best
        return result

    def percents(self, student_id: str) -> dict[str, float]:
        return {
            lab_id: best / self._labs[lab_id].max_score * 100
            for lab_id, best in self.completed_labs(student_id).items()
        }

    def average_percent(self, student_id: str) -> float | None:
        self.get_student(student_id)
        return mean(list(self.percents(student_id).values()))

    def missing_labs(self, student_id: str) -> list[Lab]:
        """Работы курса без принятой попытки у студента."""
        self.get_student(student_id)
        done = self.completed_labs(student_id)
        return [lab for lab in self.list_labs() if lab.lab_id not in done]

    def student_row(self, student_id: str) -> dict:
        """Сводка по студенту (строка отчёта)."""
        student = self.get_student(student_id)
        best = self.completed_labs(student_id)
        percents = self.percents(student_id)
        top_lab = max(percents, key=percents.get) if percents else None
        average = mean(list(percents.values()))
        return {
            "student_id": student.student_id,
            "full_name": student.full_name,
            "group": student.group,
            "attempts": sum(len(items) for items in self._attempts.get(student_id, {}).values()),
            "completed": len(best),
            "total_labs": len(self._labs),
            "best_score": best[top_lab] if top_lab else None,
            "best_max": self._labs[top_lab].max_score if top_lab else None,
            "average_percent": average,
            "category": classify(average),
        }

    def iter_report_rows(self) -> Iterator[dict]:
        """Генератор: одна строка отчёта в памяти за раз."""
        for student_id in sorted(self._students):
            yield self.student_row(student_id)

    def report_rows(self) -> list[dict]:
        """Тот же отчёт списком: все строки в памяти одновременно."""
        return [self.student_row(student_id) for student_id in sorted(self._students)]

    def top(self, limit: int) -> list[dict]:
        """Первые limit строк рейтинга; студенты, равные последнему по результату, тоже включаются."""
        if limit <= 0:
            raise ValidationError("Размер рейтинга должен быть положительным")
        rows = [r for r in self.iter_report_rows() if r["average_percent"] is not None]
        rows.sort(key=lambda r: (-round(r["average_percent"], 6), r["full_name"].casefold()))
        if len(rows) <= limit:
            return rows
        cutoff = round(rows[limit - 1]["average_percent"], 6)
        return [r for r in rows if round(r["average_percent"], 6) >= cutoff]

    def lab_report(self, lab_id: str) -> dict:
        lab = self.get_lab(lab_id)
        attempts = tried = 0
        percents: list[float] = []
        best = None  # (балл, student_id)
        for student_id in self._students:
            items = self._attempts.get(student_id, {}).get(lab_id, [])
            attempts += len(items)
            tried += bool(items)
            score = self.best_score(student_id, lab_id)
            if score is not None:
                percents.append(score / lab.max_score * 100)
                if best is None or score > best[0]:
                    best = (score, student_id)
        return {
            "lab_id": lab.lab_id, "title": lab.title, "max_score": lab.max_score,
            "attempts": attempts, "tried": tried, "completed": len(percents),
            "best": best, "average_percent": mean(percents), "distribution": distribution(percents),
        }

    def group_report(self) -> dict:
        rows = list(self.iter_report_rows())
        percents = [p for row in rows for p in self.percents(row["student_id"]).values()]
        groups: dict[str, list[dict]] = {}
        for row in rows:
            groups.setdefault(row["group"], []).append(row)
        ranked = [r for r in rows if r["average_percent"] is not None]
        top_value = round(max((r["average_percent"] for r in ranked), default=0), 6)
        return {
            "students": len(rows),
            "attempts": sum(r["attempts"] for r in rows),
            "results": len(percents),
            "average_percent": mean(percents),
            "distribution": distribution(percents),
            "groups": {
                name: (len(items), mean([r["average_percent"] for r in items if r["average_percent"] is not None]))
                for name, items in sorted(groups.items())
            },
            "leaders": [r for r in ranked if round(r["average_percent"], 6) == top_value],
        }

    def missing_report(self) -> dict[str, list[str]]:
        """{student_id: [несданные работы]} для активных студентов."""
        report = {}
        for student_id in sorted(self._students):
            if self._students[student_id].is_active:
                missing = [lab.lab_id for lab in self.missing_labs(student_id)]
                if missing:
                    report[student_id] = missing
        return report

    # снимки

    def snapshot(self) -> dict:
        """Независимая глубокая копия состояния."""
        return copy.deepcopy({"students": self._students, "labs": self._labs, "attempts": self._attempts})

    def restore(self, snapshot: dict) -> None:
        """Возврат к снимку. Берётся копия снимка, поэтому он остаётся нетронутым."""
        data = copy.deepcopy(snapshot)
        self._students, self._labs, self._attempts = data["students"], data["labs"], data["attempts"]


class CourseContext:
    """Транзакция над курсом (контекстный менеджер).

    Вход: делается снимок. Выход без ошибки: снимок кладётся в стек undo.
    Выход с исключением: курс возвращается к снимку, исключение идёт дальше.
    """

    def __init__(self, course: Course, undo_stack: list, label: str = "", limit: int = 20) -> None:
        self._course = course
        self._stack = undo_stack
        self._label = label
        self._limit = limit
        self._snapshot: dict | None = None

    def __enter__(self) -> Course:
        self._snapshot = self._course.snapshot()
        return self._course

    def __exit__(self, exc_type, exc, tb) -> bool:
        if exc_type is None:
            self._stack.append((self._label, self._snapshot))
            del self._stack[:-self._limit]  # хранится не больше limit снимков
        else:
            self._course.restore(self._snapshot)
            logger.warning("откат '%s' из-за %s: %s", self._label, exc_type.__name__, exc)
        return False


# память

def peak_memory(func: Callable[[], object]) -> int:
    """Пик памяти (байты) за время вызова func по tracemalloc."""
    started_here = not tracemalloc.is_tracing()
    if started_here:
        tracemalloc.start()
    baseline = tracemalloc.get_traced_memory()[0]
    tracemalloc.reset_peak()
    func()
    peak = tracemalloc.get_traced_memory()[1] - baseline
    if started_here:
        tracemalloc.stop()
    return peak


def build_demo_course(size: int) -> Course:
    """Создаёт демо-курс из size студентов и 5 лабораторных работ для профилирования памяти."""
    if size <= 0:
        raise ValidationError("Размер демо-курса должен быть положительным")
    demo = Course()
    for lab_index in range(1, 6):
        demo.add_lab(Lab(f"lab_{lab_index:02d}", f"Работа {lab_index}", max_score=100))
    for student_index in range(1, size + 1):
        student_id = f"s{student_index:04d}"
        demo.add_student(Student(student_id, f"Студент {student_index}", f"P31{student_index % 10}"))
        for lab_index in range(1, 6):
            lab_id = f"lab_{lab_index:02d}"
            score = 60 + (student_index + lab_index * 7) % 41
            demo.submit(student_id, lab_id, score)
            demo.accept(student_id, lab_id, 1)
    return demo

def compare_list_and_generator(course: Course) -> tuple[int, int, int]:
    """(строк в отчёте, пик списком, пик генератором) для одного и того же отчёта."""
    by_list = peak_memory(lambda: sum(r["attempts"] for r in course.report_rows()))
    by_generator = peak_memory(lambda: sum(r["attempts"] for r in course.iter_report_rows()))
    return len(course), by_list, by_generator
