# Tasks

## 1. Общая обработка ошибок уникальности

- [x] 1.1 Перенести `is_unique_violation()` в `app/repositories/base.py`. При ревью сверить оба условия для `True` с [дизайном](design.md) и проверить, что при отсутствии исходной причины функция возвращает `False`.
- [x] 1.2 Подключить хелпер в `SQLAlchemyGroupRepository.save_changes()` и `add_member()`. Использовать `save_changes()` при создании и обновлении группы. Прогнать `uv run pytest tests/integration/test_groups.py` на тестовом PostgreSQL и подтвердить `409` при конфликте создания и переименования, сохранение прежнего имени при отклонённом переименовании и единственную запись при конкурентном добавлении участника.
- [x] 1.3 Подключить хелпер в `SQLAlchemyUserRepository.add_one()` и убрать дублирующую проверку. Прогнать `uv run pytest tests/integration/test_users.py` на тестовом PostgreSQL и подтвердить ответы `201` и `409` и одну запись при конкурентной регистрации с одним email.

## 2. Общая проверка

- [x] 2.1 Проверить изменённые модули с Ruff (`check` и `format --check`) и mypy (`uv run mypy app tests`). Прогнать `uv run pytest` на тестовом PostgreSQL. Сверить обработку дубликатов с действующими контрактами [групп](../../../specs/groups/spec.md) и [пользователей](../../../specs/users/spec.md).
