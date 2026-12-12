"""Иерархия исключений CourseTracker.

CourseTrackerError
├── ValidationError  — нарушен инвариант модели или некорректный ввод
├── DuplicateError   — повторная регистрация уже существующего объекта
├── NotFoundError    — студент, работа или попытка не найдены
├── StateError       — операция недопустима в текущем состоянии
└── StorageError     — ошибки чтения/записи, формата JSON/CSV, отката

ValidationError дополнительно наследует ValueError, а NotFoundError — LookupError:
код, который ловит стандартные исключения (как в lab_04), продолжает работать.
"""


class CourseTrackerError(Exception):
    """Базовое исключение приложения: CLI ловит именно его."""


class ValidationError(CourseTrackerError, ValueError):
    """Нарушен инвариант предметной области или некорректное значение."""


class DuplicateError(CourseTrackerError):
    """Попытка повторно зарегистрировать уже существующий идентификатор."""


class NotFoundError(CourseTrackerError, LookupError):
    """Запрошенный объект отсутствует в курсе."""


class StateError(CourseTrackerError):
    """Операция недопустима в текущем состоянии (например, студент деактивирован)."""


class StorageError(CourseTrackerError):
    """Ошибка хранилища: файл, формат данных, снимок."""
