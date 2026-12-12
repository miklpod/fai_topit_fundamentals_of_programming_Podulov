"""Консольный интерфейс и точка входа: python -m course_tracker.

Цикл main() читает строку, разбирает её через shlex и выбирает действие
конструкцией match/case. В ветках только вызовы сервиса и печать: вычисления
находятся в services.py, работа с файлами в storage.py.
"""

import argparse
import contextlib
import logging
import shlex
import tracemalloc

from course_tracker.exceptions import CourseTrackerError, StateError, StorageError, ValidationError
from course_tracker.models import Lab, Student
from course_tracker.services import (
    Course,
    CourseContext,
    build_demo_course,
    compare_list_and_generator,
    logger,
)
from course_tracker.storage import (
    export_csv,
    export_json,
    import_students,
    import_submissions,
    load_state,
    save_state,
)

VERSION = "1.0"
PROMPT = "course-tracker> "

# Команды, меняющие данные: перед ними делается снимок для undo.
MUTATING = {
    ("student", "add"), ("student", "activate"), ("student", "deactivate"),
    ("lab", "add"), ("submission", "accept"), ("submission", "reject"),
    ("import", "students"), ("import", "submissions"), ("snapshot", "restore"),
}
COMMANDS = {
    "help", "exit", "save", "student", "lab", "submit", "submission", "history",
    "report", "top", "import", "export", "snapshot", "undo", "memory",
}

HELP = """Команды:
  help                                             список команд
  exit                                             сохранить и выйти
  save                                             сохранить состояние
  student add <id> "<имя>" <группа>                зарегистрировать студента
  student list [id|name|group]                     список студентов
  student show <id>                                карточка студента
  student deactivate <id> | student activate <id>  сменить активность
  student search <текст>                           поиск без учёта регистра
  lab add <id> "<название>" <макс> <ГГГГ-ММ-ДД> [теги] ["описание"]
  lab list | lab show <id> | lab search <текст>
  submit <студент> <работа> <балл> ["комментарий"] новая попытка
  submission accept <студент> <работа> <№>         принять попытку
  submission reject <студент> <работа> <№> ["причина"]
  history <студент>                                история попыток
  report student <id> | report group | report lab <id> | report missing
  top <N>                                          рейтинг студентов
  import students <файл> | import submissions <файл>
  export json <файл> | export csv <файл>
  snapshot create | snapshot restore | undo
  memory | memory profile [N]

Примеры:
  student add s001 "Анна Смирнова" P3120
  lab add lab_01 "Базовые типы" 100 2026-10-15 python,types
  submit s001 lab_01 87.5 "Первая попытка"
  submission accept s001 lab_01 1
  report student s001"""


# --- вспомогательные функции: разбор чисел и форматирование вывода -------------------

def to_number(text: str, what: str):
    """'100' -> 100, '87,5' -> 87.5, иначе ValidationError."""
    text = text.strip().replace(",", ".")
    for convert in (int, float):
        try:
            return convert(text)
        except ValueError:
            pass
    raise ValidationError(f"{what}: ожидалось число, получено {text!r}")


def to_int(text: str, what: str) -> int:
    try:
        return int(text)
    except ValueError:
        raise ValidationError(f"{what}: ожидалось целое число, получено {text!r}") from None


def pct(value) -> str:
    return "-" if value is None else f"{value:.1f}%"


def lines_or(items, empty: str) -> str:
    return "\n".join(str(item) for item in items) or empty


def format_history(course: Course, student_id: str) -> str:
    lines = [
        f"{s.lab_id}  №{s.attempt}  {s.score:.2f}  {s.status}  {s.submitted_at:%Y-%m-%d %H:%M:%S}"
        + (f'  "{s.comment}"' if s.comment else "")
        for s in course.history(student_id)
    ]
    return "\n".join(lines) or "Попыток нет."


def format_student_report(course: Course, student_id: str) -> str:
    row = course.student_row(student_id)
    best = "-" if row["best_score"] is None else f"{row['best_score']:.2f}/{row['best_max']:g}"
    done = course.completed_labs(student_id)
    lines = [
        row["full_name"],
        f"Выполнено работ: {row['completed']}/{row['total_labs']}",
        f"Лучший результат: {best}",
        f"Средний результат: {pct(row['average_percent'])} ({row['category']})",
        f"Попыток всего: {row['attempts']}",
        "Прогресс по работам:",
    ]
    for lab in course.list_labs():
        state = f"{done[lab.lab_id]:.2f}/{lab.max_score:g}" if lab.lab_id in done else "не сдана"
        lines.append(f"  {lab.lab_id}  {lab.title}: {state}")
    missing = [lab.lab_id for lab in course.missing_labs(student_id)]
    lines.append("Несданные работы: " + (", ".join(missing) or "нет"))
    return "\n".join(lines)


def format_group_report(course: Course) -> str:
    g = course.group_report()
    lines = [
        "Отчёт по курсу",
        f"Студентов: {g['students']}, попыток: {g['attempts']}, принятых результатов: {g['results']}",
        f"Средний результат: {pct(g['average_percent'])}",
        "Распределение результатов:",
    ]
    lines += [f"  {name}: {count}" for name, count in g["distribution"].items()]
    lines.append("По группам:")
    lines += [f"  {name}: студентов {size}, средний результат {pct(avg)}" for name, (size, avg) in g["groups"].items()]
    leaders = ", ".join(f"{r['full_name']} ({pct(r['average_percent'])})" for r in g["leaders"])
    lines.append("Лидеры: " + (leaders or "нет"))
    return "\n".join(lines)


def format_lab_report(course: Course, lab_id: str) -> str:
    r = course.lab_report(lab_id)
    best = "-" if r["best"] is None else f"{r['best'][0]:.2f}/{r['max_score']:g} ({r['best'][1]})"
    lines = [
        f"{r['title']} ({r['lab_id']})",
        f"Попыток: {r['attempts']}",
        f"Приступали: {r['tried']}, сдали: {r['completed']}",
        f"Лучший результат: {best}",
        f"Средний результат: {pct(r['average_percent'])}",
        "Распределение результатов:",
    ]
    return "\n".join(lines + [f"  {name}: {count}" for name, count in r["distribution"].items()])


def format_missing(course: Course) -> str:
    report = course.missing_report()
    lines = [f"{sid} {course.get_student(sid).full_name}: {', '.join(labs)}" for sid, labs in report.items()]
    return "\n".join(lines) or "Несданных работ нет."


def format_top(course: Course, limit: int) -> str:
    rows = course.top(limit)
    lines = [f"{i}. {r['full_name']} ({r['student_id']}) — {pct(r['average_percent'])}" for i, r in enumerate(rows, 1)]
    return "\n".join(lines) or "В рейтинге пока никого нет."


def format_memory(course: Course) -> str:
    students, labs, attempts = course.counts()
    current, peak = tracemalloc.get_traced_memory()
    lines = [f"Студенты: {students}", f"Работы: {labs}", f"Попытки: {attempts}", "Внешние коллекции (sys.getsizeof):"]
    lines += [f"  {name}: {size} Б" for name, size in course.sizes().items()]
    return "\n".join(lines + [f"Текущая память: {current / 1024:.1f} КиБ", f"Пиковая память: {peak / 1024:.1f} КиБ"])


def format_memory_profile(course: Course, size: int) -> str:
    if size <= 0:
        raise ValidationError("Размер демо-курса должен быть положительным")
    lines = ["Один отчёт: список против генератора (пик памяти)."]
    for title, source in (("Текущий курс", course), (f"Демо-курс, {size} студентов", build_demo_course(size))):
        rows, by_list, by_generator = compare_list_and_generator(source)
        lines += [
            f"{title}, строк: {rows}",
            f"  список:    {by_list / 1024:.1f} КиБ",
            f"  генератор: {by_generator / 1024:.1f} КиБ",
        ]
    return "\n".join(lines)


def import_file(course: Course, importer, path: str) -> str:
    try:
        with open(path, encoding="utf-8-sig", newline="") as handle:
            accepted, errors = importer(course, handle)
    except OSError as exc:
        raise StorageError(f"Не удалось прочитать {path}: {exc}") from exc
    lines = [f"Принято записей: {accepted}, отклонено: {len(errors)}."]
    return "\n".join(lines + [f"  строка {number}: {reason}" for number, reason in errors])


def is_mutating(parts: list[str]) -> bool:
    return parts[0] == "submit" or tuple(parts[:2]) in MUTATING


def command_label(parts: list[str]) -> str:
    """Название команды для журнала и сообщения undo."""
    return " ".join(parts[:2]) if tuple(parts[:2]) in MUTATING else parts[0]


# --- главный цикл --------------------------------------------------------------------------

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="course_tracker")
    parser.add_argument("--state", default="data/state.json", help="файл состояния JSON")
    parser.add_argument("--log", default="course_tracker.log", help="файл журнала")
    options = parser.parse_args(argv)

    handler = logging.FileHandler(options.log, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)

    tracemalloc.start()  # до загрузки данных, чтобы память учитывала курс
    try:
        course = load_state(options.state)
    except StorageError as exc:
        print(f"Не удалось загрузить состояние: {exc}")
        print(f"Файл {options.state} не изменён. Исправьте его или укажите другой через --state.")
        return 1

    undo_stack = []         # [(название команды, снимок)]
    manual_snapshot = None  # снимок для snapshot create / restore
    print(f"CourseTracker {VERSION}")
    print("Введите help для просмотра команд.\n")

    while True:
        try:
            line = input(PROMPT)
        except (EOFError, KeyboardInterrupt):  # Ctrl+D / Ctrl+C
            print()
            try:
                save_state(course, options.state)
                print("Ввод прерван, состояние сохранено.")
            except CourseTrackerError as exc:
                print(f"Ввод прерван, состояние НЕ сохранено: {exc}")
            break
        try:
            parts = shlex.split(line)
        except ValueError as exc:  # незакрытая кавычка
            print(f"Ошибка разбора: {exc}\n")
            continue
        if not parts:
            continue

        # Изменяющая команда выполняется в транзакции: при ошибке курс откатывается,
        # при успехе снимок попадает в стек undo. Остальные команды — без снимка.
        guard = CourseContext(course, undo_stack, command_label(parts)) if is_mutating(parts) else contextlib.nullcontext()
        try:
            with guard:
                match parts:
                    case ["help"]:
                        print(HELP)
                    case ["exit"]:
                        save_state(course, options.state)  # при ошибке сессия остаётся открытой
                        print("Работа завершена.")
                        break
                    case ["save"]:
                        save_state(course, options.state)
                        print("Данные сохранены.")

                    case ["student", "add", student_id, full_name, group]:
                        course.add_student(Student(student_id, full_name, group))
                        print(f"Студент {student_id} добавлен.")
                    case ["student", "list", *sort] if len(sort) <= 1:
                        print(lines_or(course.list_students(*sort), "Студентов нет."))
                    case ["student", "show", student_id]:
                        student, row = course.get_student(student_id), course.student_row(student_id)
                        print(f"{student}\nЗарегистрирован: {student.registration_date}")
                        print(f"Попыток: {row['attempts']}, выполнено работ: {row['completed']}/{row['total_labs']}")
                    case ["student", "activate", student_id]:
                        course.set_active(student_id, True)
                        print(f"Студент {student_id} активирован.")
                    case ["student", "deactivate", student_id]:
                        course.set_active(student_id, False)
                        print(f"Студент {student_id} деактивирован (история сохранена).")
                    case ["student", "search", *words] if words:
                        print(lines_or(course.find_students(" ".join(words)), "Ничего не найдено."))

                    case ["lab", "add", lab_id, title, max_score, deadline, *extra] if len(extra) <= 2:
                        tags, description = (extra + ["", ""])[:2]
                        course.add_lab(Lab(lab_id, title, description, to_number(max_score, "Максимум"),
                                           None if deadline == "-" else deadline, tags))
                        print(f"Лабораторная работа {lab_id} добавлена.")
                    case ["lab", "list"]:
                        print(lines_or(course.list_labs(), "Лабораторных нет."))
                    case ["lab", "show", lab_id]:
                        lab = course.get_lab(lab_id)
                        print(f"{lab}\nОписание: {lab.description or '-'}")
                    case ["lab", "search", *words] if words:
                        print(lines_or(course.find_labs(" ".join(words)), "Ничего не найдено."))

                    case ["submit", student_id, lab_id, score, *comment] if len(comment) <= 1:
                        submission = course.submit(student_id, lab_id, to_number(score, "Результат"), *comment)
                        print(f"Сохранена попытка № {submission.attempt}.")
                    case ["submission", "accept", student_id, lab_id, attempt]:
                        course.accept(student_id, lab_id, to_int(attempt, "Номер попытки"))
                        print("Попытка принята.")
                    case ["submission", "reject", student_id, lab_id, attempt, *reason] if len(reason) <= 1:
                        course.reject(student_id, lab_id, to_int(attempt, "Номер попытки"), *reason)
                        print("Попытка отклонена.")
                    case ["history", student_id]:
                        print(format_history(course, student_id))

                    case ["report", "student", student_id]:
                        print(format_student_report(course, student_id))
                    case ["report", "group"]:
                        print(format_group_report(course))
                    case ["report", "lab", lab_id]:
                        print(format_lab_report(course, lab_id))
                    case ["report", "missing"]:
                        print(format_missing(course))
                    case ["top", limit]:
                        print(format_top(course, to_int(limit, "Размер рейтинга")))

                    case ["import", "students", path]:
                        print(import_file(course, import_students, path))
                    case ["import", "submissions", path]:
                        print(import_file(course, import_submissions, path))
                    case ["export", "json", path]:
                        export_json(course, path)
                        print(f"Отчёт записан в {path}.")
                    case ["export", "csv", path]:
                        export_csv(course, path)
                        print(f"Отчёт записан в {path}.")

                    case ["snapshot", "create"]:
                        manual_snapshot = course.snapshot()
                        print("Снимок состояния создан.")
                    case ["snapshot", "restore"]:
                        if manual_snapshot is None:
                            raise StateError("Снимок ещё не создан: выполните 'snapshot create'")
                        course.restore(manual_snapshot)
                        print("Состояние восстановлено из снимка.")
                    case ["undo"]:
                        if not undo_stack:
                            raise StateError("Нечего отменять")
                        label, snapshot = undo_stack.pop()
                        course.restore(snapshot)
                        print(f"Отменено: {label}.")

                    case ["memory"]:
                        print(format_memory(course))
                    case ["memory", "profile", *size] if len(size) <= 1:
                        print(format_memory_profile(course, to_int(size[0], "Размер демо-курса") if size else 2000))

                    case [command, *_] if command in COMMANDS:
                        # известная команда с неверными аргументами; исключение откатывает транзакцию
                        raise ValidationError(f"Неверные аргументы команды '{' '.join(parts[:2])}'. Введите help.")
                    case [command, *_]:
                        print(f"Неизвестная команда '{command}'. Введите help для просмотра команд.")
        except CourseTrackerError as exc:
            print(f"Ошибка: {exc}")
        except Exception:  # непредвиденная ошибка не должна ронять приложение
            logger.exception("непредвиденная ошибка в команде %r", line)
            print("Внутренняя ошибка (подробности в журнале). Состояние курса не изменено.")
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
