# CourseTracker

Итоговое консольное приложение для управления учебным курсом, студентами, лабораторными работами и попытками сдачи (Лабораторная работа № 5).

## Структура проекта

- `course_tracker/__main__.py` — интерактивный CLI и точка входа для `python -m course_tracker`
- `course_tracker/models.py` — модели предметной области (`Student`, `Laboratory`, `Submission`)
- `course_tracker/services.py` — сервисный слой курса, статистика, отчёты и журнал событий
- `course_tracker/storage.py` — сохранение/загрузка JSON, импорт/экспорт CSV, снимки и транзакции
- `tests/` — модульные тесты на `pytest` (`test_models.py`, `test_services.py`)

## Запуск

Из директории `lab_05`:

```bash
python -m course_tracker
```

Запуск тестов:

```bash
python -m pytest
```
