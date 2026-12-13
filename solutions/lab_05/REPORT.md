# Лабораторная работа № 5. Итоговое консольное приложение «CourseTracker»

## Общая информация

**Охватываемые разделы:** все разделы курса.  
**Итоговый результат:** работающее многофайловое консольное приложение с автоматическими тестами и документацией.

## 1. Постановка задачи

Необходимо разработать большое консольное приложение **CourseTracker** для управления учебным курсом и сдачей лабораторных работ.

Приложение должно позволять:

- регистрировать студентов;
- создавать лабораторные работы;
- сохранять несколько попыток сдачи;
- рассчитывать индивидуальную и групповую статистику;
- искать студентов и работы по различным критериям;
- импортировать и экспортировать данные;
- сохранять состояние между запусками;
- отменять изменения при ошибке;
- анализировать потребление памяти;
- вести журнал работы;
- работать через интерактивный консольный интерфейс.

Все требования реализуются в рамках **одного приложения**. Не следует создавать отдельные несвязанные программы для демонстрации каждой темы.

## 2. Цель работы

Объединить основные механизмы Python в законченном программном продукте: от типов данных, ссылочной модели и алгоритмов до итераторов, объектной модели, исключений, файлов, тестирования и организации проекта.

## 3. Архитектура проекта

Проект разделён на модули, каждый из которых отвечает за отдельную часть приложения.

| Модуль | Назначение |
|---|---|
| `course_tracker/exceptions.py` | Иерархия доменных исключений (`CourseTrackerError` и подклассы) |
| `course_tracker/models.py` | Классы `Student`, `Lab`, `Submission` и проверка их инвариантов |
| `course_tracker/services.py` | Класс `Course`, `SubmissionHistory`, `CourseContext`, отчёты, логирование и анализ памяти |
| `course_tracker/storage.py` | Атомарное сохранение/загрузка JSON, импорт и экспорт CSV/JSON |
| `course_tracker/__main__.py` | Обработка команд пользователя (`shlex` + `match/case`) и запуск через `python -m course_tracker` |
| `tests/` | Автоматические модульные тесты (`test_models.py`, `test_services.py`) |

### 3.1. Основные классы

```mermaid
classDiagram
    class Student {
        +str student_id
        +str full_name
        +str group
        +date registration_date
        +bool is_active
        +deactivate()
        +activate()
        +to_dict() dict
        +from_dict(data) Student
    }

    class Lab {
        +str lab_id
        +str title
        +str description
        +float max_score
        +str deadline
        +set~str~ tags
        +matches(query) bool
        +to_dict() dict
        +from_dict(data) Lab
    }

    class Submission {
        +str student_id
        +str lab_id
        +int attempt
        +float score
        +datetime submitted_at
        +str comment
        +str status
        +bool is_accepted
        +accept()
        +reject(comment)
        +to_dict() dict
        +from_dict(data, max_score) Submission
    }

    class Course {
        -dict~str, Student~ _students
        -dict~str, Lab~ _labs
        -dict~str, dict~ _attempts
        +add_student(student) Student
        +add_lab(lab) Lab
        +submit(student_id, lab_id, score, comment) Submission
        +accept(student_id, lab_id, attempt) Submission
        +reject(student_id, lab_id, attempt, comment) Submission
        +history(student_id) SubmissionHistory
        +iter_report_rows() Iterator~dict~
        +report_rows() list~dict~
        +snapshot() dict
        +restore(snapshot)
    }

    class SubmissionHistory {
        -Course _course
        -str _student_id
        +__iter__() Iterator~Submission~
    }

    class CourseContext {
        -Course _course
        -list _stack
        -str _label
        -int _limit
        -dict _snapshot
        +__enter__() Course
        +__exit__(exc_type, exc, tb) bool
    }

    Course "1" *-- "0..*" Student : хранит
    Course "1" *-- "0..*" Lab : хранит
    Course "1" *-- "0..*" Submission : _attempts
    Course ..> SubmissionHistory : создаёт
    CourseContext ..> Course : управляет транзакцией
```

### 3.2. Связи между объектами

- `Course` хранит коллекции зарегистрированных студентов (`_students`), лабораторных работ (`_labs`) и попыток сдачи (`_attempts`), сгруппированных по `(student_id, lab_id)`.
- `Submission` ссылается на студента и лабораторную работу по строковым идентификаторам `student_id` и `lab_id`; корректность этих ссылок и сквозная нумерация попыток контролируются классом `Course`.
- `SubmissionHistory` не копирует список попыток, а хранит ссылку на `Course` и `student_id`, создавая при каждом `__iter__()` новый генератор `iter_submissions()`.
- `CourseContext` оборачивает изменяющую операцию в транзакцию, сохраняя снимок `Course.snapshot()` при входе и вызывая `Course.restore()` при исключении.

### 3.3. Зависимости модулей

```mermaid
flowchart TD
    Main["course_tracker/__main__.py"] --> Exceptions["course_tracker/exceptions.py"]
    Main --> Models["course_tracker/models.py"]
    Main --> Services["course_tracker/services.py"]
    Main --> Storage["course_tracker/storage.py"]
    Storage --> Exceptions
    Storage --> Models
    Storage --> Services
    Services --> Exceptions
    Services --> Models
    Models --> Exceptions
```

Зависимости направлены строго сверху вниз (от CLI и хранилища к сервисам, моделям и исключениям), циклические импорты отсутствуют.

## 4. Используемые структуры данных

| Структура данных | Где используется | Обоснование выбора |
|---|---|---|
| `dict[str, Student]` | `Course._students` | Поиск, проверка дубликата и получение студента по `student_id` за $O(1)$ в среднем. |
| `dict[str, Lab]` | `Course._labs` | Мгновенный доступ и контроль уникальности `lab_id` за $O(1)$. |
| `dict[str, dict[str, list[Submission]]]` | `Course._attempts` | Быстрый доступ к истории конкретного студента и работы за $O(1)$, а номер следующей попытки вычисляется как `len(items) + 1`. |
| `list[Submission]` | Внутренний список попыток по `(student_id, lab_id)` | Сохраняет хронологический порядок попыток и даёт добавление в конец за амортизированное $O(1)$ и доступ по номеру `items[attempt - 1]` за $O(1)$. |
| `set[str]` | `Lab.tags` | Автоматически исключает дубликаты тегов и обеспечивает проверку вхождения за $O(1)$. |
| `list[tuple[str, dict]]` | `undo_stack` в `__main__.py` | Работает как стек LIFO (`append` / `pop`) с ограничением глубины `limit = 20`. |

## 5. Описание алгоритмов и оценка сложности

### 5.1. Поиск студента по идентификатору

Используется в `Course.get_student(student_id)` и при проверках в `submit()`, `accept()`, `reject()`, `student_row()`.

**Псевдокод:**

```text
функция get_student(course, student_id):
    если student_id содержится в словаре course._students:
        вернуть course._students[student_id]
    иначе:
        выбросить NotFoundError("Студент не найден")
```

**Оценка сложности:**
- Временная сложность: $O(1)$ в среднем за счёт хеш-таблицы `dict` (в худшем случае при коллизиях — $O(N)$).
- Пространственная сложность: $O(1)$ дополнительной памяти.

### 5.2. Вычисление среднего принятого балла студента

Реализовано через `Course.completed_labs()`, `Course.percents()` и `Course.average_percent()`. В зачёт идут только попытки со статусом `accepted`; по каждой сданной работе берётся лучший принятый балл, переводится в проценты от `lab.max_score`, затем вычисляется среднее арифметическое.

**Псевдокод:**

```text
функция average_percent(course, student_id):
    проверить существование студента get_student(student_id)
    by_lab ← course._attempts.get(student_id, пустой словарь)
    percents ← пустой список
    для каждого (lab_id, attempts) в by_lab:
        best ← None
        для каждой sub в attempts:
            если sub.status == "accepted":
                если best is None или sub.score > best:
                    best ← sub.score
        если best is not None:
            max_score ← course._labs[lab_id].max_score
            добавить (best / max_score * 100) в percents
    если percents пуст:
        вернуть None
    вернуть sum(percents) / len(percents)
```

**Оценка сложности:**
- Временная сложность: $O(A_s)$, где $A_s$ — общее число попыток данного студента (чужие записи в `_attempts` не просматриваются).
- Пространственная сложность: $O(L_s)$, где $L_s \le |\text{Labs}|$ — число сданных студентом лабораторных работ.

## 6. Сохранение и восстановление данных

Для постоянного хранения состояния используется JSON-файл (`data/state.json`, версия формата `FORMAT_VERSION = 1`). При запуске приложение загружает сохранённые данные функцией `load_state()`, а при отсутствии файла создаёт пустой `Course()`.

**Атомарное сохранение (`_atomic_write` в `storage.py`):**
1. Перед записью состояние сериализуется в JSON в памяти (`json.dumps`); если сериализация падает, файл на диске не затрагивается.
2. В той же директории создаётся временный файл через `tempfile.mkstemp()`.
3. Данные записываются в кодировке UTF-8, буфер сбрасывается через `flush()` и `os.fsync()`.
4. Выполняется атомарная замена целевого файла через `os.replace(tmp, path)`. При любом сбое временный файл удаляется, а предыдущий `state.json` остаётся неповреждённым.

**Транзакция (`CourseContext` в `services.py`):**
- Перед выполнением изменяющей команды (`MUTATING` или `submit`) в `__enter__` создаётся глубокий снимок курса `course.snapshot()`.
- При успешном завершении блока `with` (`exc_type is None`) снимок помещается в `undo_stack` (хранятся последние 20 снимков).
- При возникновении любого исключения `__exit__` автоматически вызывает `course.restore(self._snapshot)` и возвращает `False`, пробрасывая исключение обработчику CLI.

Также реализованы импорт из CSV (`import_students`, `import_submissions`) с продолжением работы при ошибочных строках и экспорт отчётов в JSON и CSV (`export_json`, `export_csv`).

## 7. Снимки состояния и отмена изменений

Снимок состояния создаётся методом `Course.snapshot()` с помощью `copy.deepcopy({"students": self._students, "labs": self._labs, "attempts": self._attempts})`. Восстановление `Course.restore(snapshot)` также использует `copy.deepcopy(snapshot)`, поэтому сам сохранённый снимок остаётся неизменным и может использоваться повторно.

**Схема ссылок текущего состояния и снимка:**

```text
Текущий Course                      Снимок (snapshot = deepcopy)
├── _students ──▶ dict_1            ├── "students" ──▶ dict_2 (копия)
│                 └── "s001": S1    │                  └── "s001": S1' (независимый объект)
├── _labs     ──▶ dict_3            ├── "labs"     ──▶ dict_4 (копия)
│                 └── "lab_01": L1  │                  └── "lab_01": L1' (независимый объект)
└── _attempts ──▶ dict_5            └── "attempts" ──▶ dict_6 (копия)
                  └── [Sub1]                           └── [Sub1'] (независимые списки и объекты)
```

Благодаря полной изоляции по ссылкам деактивация студента, добавление попытки или смена статуса в текущем `Course` не затрагивают объекты внутри снимка и стека `undo`.

## 8. Обработка ошибок и логирование

В модуле `course_tracker/exceptions.py` реализована иерархия исключений:

```text
CourseTrackerError (базовое исключение приложения)
├── ValidationError (+ ValueError) — нарушение инвариантов моделей и некорректные аргументы
├── DuplicateError                 — повторная регистрация student_id или lab_id
├── NotFoundError (+ LookupError)  — отсутствие студента, работы или попытки
├── StateError                     — недопустимая операция в текущем состоянии (деактивированный студент, пустой undo)
└── StorageError                   — ошибки чтения/записи файлов, формата JSON/CSV и отката
```

Наследование `ValidationError` от `ValueError` и `NotFoundError` от `LookupError` сохраняет совместимость со стандартными перехватами. В CLI (`__main__.py`) перехватывается базовый `CourseTrackerError` (выводится понятное сообщение пользователю) и общий `Exception` (записывается в лог без аварийного завершения цикла).

Для логирования используется стандартный модуль `logging` (логгер `course_tracker`, файл `course_tracker.log` в кодировке UTF-8) и декоратор `@log_call` в `services.py` и `storage.py`, который фиксирует вызов функции (`INFO`), успешное завершение (`INFO`), доменные отказы (`WARNING`) и непредвиденные исключения (`ERROR` со стектрейсом).

## 9. Анализ использования памяти

Для анализа памяти используются `sys.getsizeof()` (размер внешних словарей `_students`, `_labs`, `_attempts` в команде `memory`) и модуль `tracemalloc` (текущее и пиковое потребление памяти).

В команде `memory profile [N]` сравнивается два способа получения одного и того же отчёта по курсу в `compare_list_and_generator()`:
- `course.report_rows()` — формирует и удерживает в памяти весь `list[dict]`;
- `course.iter_report_rows()` — выдаёт по одной строке отчёта через генератор `yield`.

**Результаты замера на демо-курсе из 2000 студентов и 5 лабораторных работ (`build_demo_course(2000)`):**

| Способ формирования отчёта | Число строк | Пиковая дополнительная память (`tracemalloc`) |
|---|---|---|
| Список (`course.report_rows()`) | 2000 | 614.6 КиБ |
| Генератор (`course.iter_report_rows()`) | 2000 | 16.9 КиБ |

Генераторная версия потребляет примерно в **36 раз меньше** пиковой памяти, так как не материализует все 2000 словарей-строк отчёта одновременно.

## 10. Тестирование

Автоматическое тестирование выполняется с помощью `pytest` без запуска CLI и без зависимости от постоянных файлов проекта (все 42 теста проходят).

| Файл | Группа сценариев / тестовые функции | Что проверяется |
|---|---|---|
| `tests/test_models.py` | `test_student_is_created`, `test_student_rejects_invalid_fields`, `test_student_deactivate_and_activate` | Создание студента, проверка `student_id`/`full_name`/`group`, деактивация и активация |
| `tests/test_models.py` | `test_lab_is_created_with_normalized_tags`, `test_lab_rejects_invalid_fields` | Создание лабораторной, нормализация тегов без повторов и пустых значений, `max_score > 0` |
| `tests/test_models.py` | `test_submission_rejects_too_large_score`, `test_submission_rejects_invalid_values`, `test_submission_accept_and_reject` | Валидация диапазона баллов, номера попытки, переходы статусов `submitted` → `accepted` / `rejected` |
| `tests/test_services.py` | `test_duplicate_student_is_rejected`, `test_score_out_of_range_is_rejected`, `test_unknown_objects_and_inactive_student` | Отказ при дубликате ID, выходе за `lab.max_score`, неизвестном ID и сдаче деактивированным студентом |
| `tests/test_services.py` | `test_several_attempts_and_best_score`, `test_average_percent_of_student`, `test_rejected_attempt_does_not_count`, `test_missing_labs` | Автонумерация попыток, лучший балл, средний процент (`pytest.approx`), исключение `rejected`, несданные работы |
| `tests/test_services.py` | `test_search_ignores_case`, `test_student_list_sorting`, `test_top_includes_all_tied_leaders`, `test_lab_and_group_reports`, `test_missing_report_skips_inactive_students` | Регистронезависимый поиск, сортировка `id`/`name`/`group`, рейтинг `top` с ничьими, отчёты по работе/группе/пропускам |
| `tests/test_services.py` | `test_history_can_be_iterated_repeatedly_and_independently`, `test_course_special_methods` | Повторный и независимый обход `SubmissionHistory`, `__len__`, `__iter__`, `__contains__` у `Course` |
| `tests/test_services.py` | `test_snapshot_is_independent_of_current_state`, `test_transaction_rolls_back_on_error`, `test_successful_transaction_can_be_undone` | Независимость снимков, откат `CourseContext` при ошибке, `undo` |
| `tests/test_services.py` | `test_import_continues_after_bad_rows`, `test_import_requires_columns`, `test_state_round_trip_and_corrupted_data` | Устойчивый импорт CSV, проверка заголовков, сохранение/загрузка JSON и обработка битых данных |

## 11. Выявленные и исправленные ошибки

1. **Проблема с `bool` при проверке числовых полей (`max_score`, `score`, `attempt`)**
   - **Причина:** в Python тип `bool` является подклассом `int` (`isinstance(True, int) == True`, `True == 1`), из-за чего передача `True`/`False` вместо числа проходила проверки `> 0` и `0 <= score <= max_score`.
   - **Исправление:** в `models.py` добавлена явная проверка `not isinstance(value, bool)` во вспомогательной функции `_is_number()` и в проверке `attempt` в `Submission.__init__`, что подтверждается параметризованными тестами в `test_models.py`.

2. **Остаточные пустые записи в `_attempts` при ошибке создания попытки**
   - **Причина:** при вызове `self._attempts.setdefault(student_id, {}).setdefault(lab_id, [])` до валидации `Submission` ошибка диапазона баллов оставляла в словаре `_attempts` пустые вложенные структуры.
   - **Исправление:** в `Course.submit()` сначала вычисляется номер попытки через `.get(..., ())`, затем создаётся и валидируется объект `Submission`, и только после успешной валидации выполняется запись в `_attempts`.

## 12. Инструкция по запуску

Для запуска приложения из директории `lab_05` используется команда:

```bash
python -m course_tracker
```

Для запуска автоматических тестов из директории `lab_05`:

```bash
python -m pytest
```

## 13. Заключение

В ходе лабораторной работы было разработано многофайловое консольное приложение **CourseTracker**, объединившее все темы курса:

- **типы данных, коллекции и алгоритмы:** словари, списки и множества подобраны под операции поиска, агрегации и ранжирования;
- **ссылочная модель и копирование:** изоляция снимков состояния и отката через `copy.deepcopy`;
- **итераторы и генераторы:** повторно обходимая история `SubmissionHistory`, ленивые генераторы `iter_submissions()` и `iter_report_rows()`;
- **ООП и исключения:** модели предметной области с инвариантами и иерархия `CourseTrackerError`;
- **файлы, транзакции, логирование и декораторы:** атомарный JSON-слой, CSV-импорт/экспорт, контекстный менеджер `CourseContext`, `logging` и `@log_call`;
- **память и тестирование:** профилирование через `sys.getsizeof()` и `tracemalloc`, а также 42 модульных теста на `pytest`.
