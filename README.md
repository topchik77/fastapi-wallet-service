# Wallet Service

Небольшой REST API для создания кошельков, пополнений и переводов. Основной акцент —
атомарность денежных изменений, защита от конкурентного двойного списания и повторяемые
запросы через `Idempotency-Key`.

## Требования

- Docker с плагином Docker Compose;
- свободный порт `8000`.

Локально устанавливать Python и PostgreSQL не требуется.

## Запуск

```bash
docker compose up -d --build
```

Для более наглядного запуска можно использовать `make up`: команда дождётся healthcheck и
покажет состояние контейнеров.

- API: http://localhost:8000
- Swagger: http://localhost:8000/docs
- Healthcheck: http://localhost:8000/health

Миграции Alembic применяются автоматически перед стартом API. Данные PostgreSQL хранятся в
именованном Docker volume и сохраняются при перезапуске контейнеров.

## Тесты и проверки

Все тесты, включая конкурентные integration-тесты с настоящим PostgreSQL:

```bash
docker compose run --rm test
```

Тесты используют отдельный PostgreSQL-контейнер и не очищают данные запущенного API.

Дополнительные сокращения через `make`:

```bash
make up       # запуск с ожиданием healthcheck
make test     # тесты
make lint     # Ruff
make logs     # логи API
make down     # остановить контейнеры, сохранив данные
```

Чтобы удалить контейнеры, volumes и все локальные данные PostgreSQL этого проекта:

```bash
docker compose down -v
```

## Короткий пример (Bash)

Создать два кошелька:

```bash
curl -s -X POST http://localhost:8000/wallets \
  -H "Content-Type: application/json" \
  -d '{"metadata":{"owner":"Alice"}}'

curl -s -X POST http://localhost:8000/wallets \
  -H "Content-Type: application/json" \
  -d '{"metadata":{"owner":"Bob"}}'
```

Подставить первый `wallet_id` и пополнить кошелёк:

```bash
curl -s -X POST http://localhost:8000/wallets/FROM_ID/deposits \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: deposit-001" \
  -d '{"amount":"100.00"}'
```

Перевести средства:

```bash
curl -s -X POST http://localhost:8000/transfers \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: transfer-001" \
  -d '{"from_wallet_id":"FROM_ID","to_wallet_id":"TO_ID","amount":"25.50"}'
```

Получить баланс и последние операции:

```bash
curl -s "http://localhost:8000/wallets/FROM_ID?limit=10"
```

Повтор запроса с тем же ключом и тем же телом вернёт сохранённый ответ без повторного
изменения баланса. Тот же ключ с другим телом вернёт `409 Conflict`.

## Ключевые решения

- Деньги представлены `Decimal` в Python и `NUMERIC(20, 2)` в PostgreSQL. API отклоняет
  значения с точностью больше двух знаков и возвращает суммы строками вида `"10.00"`.
- Пополнение блокирует кошелёк через `SELECT FOR UPDATE`.
- Перевод блокирует оба кошелька в стабильном порядке по `wallet_id`, затем проверяет баланс.
- Изменение балансов, одна неизменяемая запись операции и результат идемпотентности входят в
  одну транзакцию: возможен только полный commit или полный rollback.
- Уникальный `Idempotency-Key` захватывается атомарной вставкой PostgreSQL с
  `ON CONFLICT DO NOTHING`. Конкурентный повтор ждёт завершения первого запроса и получает его
  сохранённый HTTP status и response.
- Один перевод хранится одной строкой и появляется в истории обоих кошельков.

## Ограничения

- Одна условная валюта, без комиссий и обменных курсов.
- Нет авторизации: сервис предназначен для локальной проверки задания.
- Идемпотентные записи не очищаются автоматически.
- `Idempotency-Key` уникален глобально для финансовых endpoint-ов.
