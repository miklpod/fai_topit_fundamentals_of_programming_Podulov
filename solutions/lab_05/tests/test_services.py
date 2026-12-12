"""Тесты сервиса и хранилища"""

import pytest

from course_tracker.exceptions import DuplicateError, NotFoundError, StateError, StorageError, ValidationError
from course_tracker.models import Lab, Student
from course_tracker.services import Course, CourseContext
from course_tracker.storage import course_from_dict, course_to_dict, import_students, import_submissions


@pytest.fixture
def course():
    c = Course()
    c.add_student(Student("s001", "Анна Смирнова", "P3120"))
    c.add_student(Student("s002", "Иван Петров", "P3120"))
    c.add_lab(Lab("lab_01", "Базовые типы", max_score=100, tags="python,types"))
    c.add_lab(Lab("lab_02", "Алгоритмы", max_score=50))
    return c


def accepted(course, student_id, lab_id, score):
    """Сдать попытку и сразу принять."""
    course.submit(student_id, lab_id, score).accept()


# --- обязательные проверки -------------------------------------------------------

def test_duplicate_student_is_rejected(course):
    with pytest.raises(DuplicateError):
        course.add_student(Student("s001", "Другой Человек", "P3121"))
    assert len(course) == 2


def test_score_out_of_range_is_rejected(course):
    with pytest.raises(ValidationError):
        course.submit("s001", "lab_02", 51)          # максимум lab_02 равен 50
    assert course.counts() == (2, 2, 0)              # пустых записей не осталось


def test_several_attempts_and_best_score(course):
    for score in (60, 95, 80):
        course.submit("s001", "lab_01", score)
    for attempt in (1, 2, 3):
        course.accept("s001", "lab_01", attempt)

    assert [s.attempt for s in course.history("s001")] == [1, 2, 3]
    assert course.best_score("s001", "lab_01") == 95


def test_average_percent_of_student(course):
    accepted(course, "s001", "lab_01", 80)           # 80 %
    accepted(course, "s001", "lab_02", 25)           # 25 из 50 = 50 %

    assert course.average_percent("s001") == pytest.approx(65.0)


def test_missing_labs(course):
    accepted(course, "s001", "lab_01", 90)
    course.submit("s001", "lab_02", 30)              # не принята -> работа не сдана

    assert [lab.lab_id for lab in course.missing_labs("s001")] == ["lab_02"]
    assert [lab.lab_id for lab in course.missing_labs("s002")] == ["lab_01", "lab_02"]


# --- правила курса -------------------------------------------------------------------

def test_rejected_attempt_does_not_count(course):
    course.submit("s001", "lab_01", 90)
    course.reject("s001", "lab_01", 1, "Не пройдены проверки")

    assert course.best_score("s001", "lab_01") is None


def test_unknown_objects_and_inactive_student(course):
    with pytest.raises(NotFoundError):
        course.submit("s999", "lab_01", 10)
    course.set_active("s002", False)
    with pytest.raises(StateError):
        course.submit("s002", "lab_01", 10)


def test_search_ignores_case(course):
    assert [s.student_id for s in course.find_students("СМИР")] == ["s001"]
    assert [lab.lab_id for lab in course.find_labs("PYTHON")] == ["lab_01"]


def test_top_includes_all_tied_leaders(course):
    course.add_student(Student("s003", "Мария Кузнецова", "P3121"))
    accepted(course, "s001", "lab_01", 90)
    accepted(course, "s002", "lab_01", 90)
    accepted(course, "s003", "lab_01", 80)

    assert [r["student_id"] for r in course.top(1)] == ["s001", "s002"]   # ничья за 1-е место
    assert len(course.top(3)) == 3


# --- итерация -------------------------------------------------------------------------

def test_history_can_be_iterated_repeatedly_and_independently(course):
    course.submit("s001", "lab_01", 50)
    course.submit("s001", "lab_01", 70)
    history = course.history("s001")

    assert [s.attempt for s in history] == [1, 2]
    assert [s.attempt for s in history] == [1, 2]    # повторный обход
    first, second = iter(history), iter(history)
    assert next(first).attempt == 1 and next(first).attempt == 2
    assert next(second).attempt == 1                  # второй итератор не затронут первым


def test_course_special_methods(course):
    assert len(course) == 2 and "s001" in course and "s999" not in course
    assert [s.student_id for s in course] == ["s001", "s002"]


# --- снимки и откат ---------------------------------------------------------------------

def test_snapshot_is_independent_of_current_state(course):
    snapshot = course.snapshot()
    course.add_student(Student("s003", "Мария Кузнецова", "P3121"))
    course.get_student("s001").deactivate()

    assert "s003" not in snapshot["students"]
    assert snapshot["students"]["s001"].is_active is True
    course.restore(snapshot)
    assert "s003" not in course and course.get_student("s001").is_active

    course.get_student("s001").deactivate()           # правка после restore
    assert snapshot["students"]["s001"].is_active is True   # снимок по-прежнему нетронут


def test_transaction_rolls_back_on_error(course):
    undo = []
    with pytest.raises(RuntimeError):
        with CourseContext(course, undo, "тест"):
            course.add_student(Student("s003", "Мария Кузнецова", "P3121"))
            raise RuntimeError("искусственная ошибка")

    assert "s003" not in course and undo == []


def test_successful_transaction_can_be_undone(course):
    undo = []
    with CourseContext(course, undo, "student add"):
        course.add_student(Student("s003", "Мария Кузнецова", "P3121"))

    label, snapshot = undo.pop()
    course.restore(snapshot)
    assert label == "student add" and "s003" not in course


# --- импорт и хранение ---------------------------------------------------------------------

def test_import_continues_after_bad_rows(course):
    accepted_count, errors = import_students(course, [
        "student_id,full_name,group",
        "s010,Пётр Иванов,P3120",
        "s001,Повтор,P3120",            # дубликат
        "s 011,Пробел,P3120",           # пробел в id
        "s013,Ольга Орлова,P3121",
    ])
    assert accepted_count == 2
    assert [number for number, _ in errors] == [3, 4]

    accepted_count, errors = import_submissions(course, [
        "student_id,lab_id,score,status",
        "s001,lab_01,87.5,accepted",
        "s001,lab_01,abc,submitted",    # не число
        "s999,lab_01,50,submitted",     # нет студента
    ])
    assert accepted_count == 1 and len(errors) == 2
    assert course.best_score("s001", "lab_01") == 87.5


def test_import_requires_columns(course):
    with pytest.raises(StorageError):
        import_students(course, ["id,name", "s1,Имя"])


def test_state_round_trip_and_corrupted_data(course):
    accepted(course, "s001", "lab_01", 87.5)

    restored = course_from_dict(course_to_dict(course))
    assert course_to_dict(restored) == course_to_dict(course)

    with pytest.raises(StorageError):
        course_from_dict({"version": 1, "students": [{"student_id": "s1"}], "labs": [], "submissions": []})


# --- сортировка и отчёты --------------------------------------------------------------------

def test_student_list_sorting(course):
    course.add_student(Student("s000", "Яна Ширяева", "P3119"))
    assert [s.student_id for s in course.list_students("id")] == ["s000", "s001", "s002"]
    assert [s.student_id for s in course.list_students("name")] == ["s001", "s002", "s000"]
    assert [s.student_id for s in course.list_students("group")] == ["s000", "s001", "s002"]
    with pytest.raises(ValidationError):
        course.list_students("age")


def test_lab_and_group_reports(course):
    accepted(course, "s001", "lab_01", 90)            # 90 %
    accepted(course, "s001", "lab_02", 25)            # 50 %
    accepted(course, "s002", "lab_01", 75)            # 75 %
    course.submit("s002", "lab_02", 10)               # на проверке, не принята

    lab = course.lab_report("lab_01")
    assert (lab["attempts"], lab["tried"], lab["completed"]) == (2, 2, 2)
    assert lab["best"] == (90, "s001")
    assert lab["average_percent"] == pytest.approx(82.5)

    group = course.group_report()
    assert (group["students"], group["attempts"], group["results"]) == (2, 4, 3)
    assert group["average_percent"] == pytest.approx((90 + 50 + 75) / 3)
    assert group["distribution"]["Отлично"] == 1 and group["distribution"]["Неудовлетворительно"] == 1
    assert [r["student_id"] for r in group["leaders"]] == ["s002"]    # средние: s001 = 70, s002 = 75


def test_missing_report_skips_inactive_students(course):
    accepted(course, "s001", "lab_01", 90)
    course.set_active("s002", False)

    assert course.missing_report() == {"s001": ["lab_02"]}
