"""Иерархия исключений CourseTracker"""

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
