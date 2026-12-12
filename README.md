# LUMINA Marketplace

Демонстрационный маркетплейс с каталогом, корзиной, историей покупок, балансом и персональными рекомендациями.

## Стек

- Frontend: TypeScript, HTML и CSS, сборка через Node.js, раздача через Nginx.
- Auth Service: Python 3.13, FastAPI, SQLAlchemy, JWT.
- Product Catalog Service: Go, PostgreSQL.
- Recommendation Service: Python, RabbitMQ, PostgreSQL.
- Инфраструктура: Docker Compose, PostgreSQL, RabbitMQ, Prometheus, Grafana и PgAdmin.

## Архитектура

```mermaid
flowchart LR
    Browser[Browser] --> Nginx[Nginx + LUMINA UI]
    Nginx --> Auth[Auth Service]
    Nginx --> Catalog[Product Catalog Service]

    Auth --> DB[(PostgreSQL)]
    Catalog --> DB
    Recommendation[Recommendation Service] --> DB

    Catalog <--> RabbitMQ[(RabbitMQ)]
    Recommendation <--> RabbitMQ

    Auth --> Prometheus[Prometheus]
    Catalog --> Prometheus
    Prometheus --> Grafana[Grafana]
```

Nginx обслуживает frontend и проксирует `/api/auth/*`, `/api/products/*`, `/api/order/*` и `/api/orders/*`. Auth Service запускается в конфигурации primary/secondary, где secondary используется как резервный backend.

## Быстрый запуск

Требуется Docker с поддержкой `docker compose`.

```bash
docker compose up -d --build
```

Проверить состояние контейнеров:

```bash
docker compose ps
```

Остановить проект без удаления данных:

```bash
docker compose down
```

## Доступные интерфейсы

| Компонент | Адрес |
| --- | --- |
| LUMINA | http://localhost |
| PgAdmin | http://localhost:5050 |
| RabbitMQ Management | http://localhost:15672 |
| Prometheus | http://localhost:9090 |
| Grafana | http://localhost:4000 |

## Основные возможности

- Регистрация, вход и обновление JWT-токенов.
- Профиль пользователя, смена пароля и баланс.
- Каталог товаров и персональные рекомендации.
- Корзина, демонстрационная оплата и история покупок.
- Анкета предпочтений пользователя.
- Светлая и тёмная темы Liquid Glass UI.
- Метрики сервисов и Grafana dashboard с RPS и latency p50/p95/p99.

## Команды разработки

Для локальных Python-инструментов нужны Python 3.13 и `uv`.

```bash
make install   # установить зависимости строго по uv.lock
make lint      # все backend- и frontend-линтеры и проверка типизации
make test      # все backend-тесты с проверкой coverage
make run       # собрать и запустить Docker Compose
make stop      # остановить контейнеры без удаления volumes
```

Форматирование Python-кода:

```bash
make format
```

## Тестирование

Перед завершением изменений обязательны `make lint`, `make test` и `cd frontend && npm test`.
`make lint` включает Ruff, mypy, golangci-lint, ESLint, TypeScript, Stylelint и проверку Prettier.
`make test` запускает тесты Auth Service, Product Catalog Service и Recommendation Service:

```bash
make test
```

`npm test` собирает frontend и запускает его контрактные тесты через встроенный `node:test`.

Тестовый runner:

- создаёт отдельные PostgreSQL и RabbitMQ контейнеры;
- ожидает готовность через healthchecks с ограниченным timeout;
- запускает тесты сервисов независимо;
- проверяет минимальное покрытие каждого сервиса;
- всегда удаляет только тестовые контейнеры и сеть;
- не использует рабочие volumes и данные.

Условия запуска: установленные зависимости из lock-файлов, Python 3.13, `uv`, Go, Node.js и доступный Docker daemon.
Запускайте тесты только через `make test` или `tests/docker-compose.test.yml`: рабочий `docker-compose.yml`
и `make run` для проверок не используются. Перед повторным запуском после ошибок исправьте причину;
порог покрытия и тесты не отключайте.

Дополнительные проверки по необходимости: `make format` для исправления форматирования, локальные тесты
затронутого сервиса при отладке и ручная проверка каталога в браузере после изменения интерфейса.
После них повторите обязательные проверки целиком. Запуск приложения и рабочей инфраструктуры не относится
к тестовому процессу.

## Структура репозитория

```text
backend/
  auth-service/              FastAPI-сервис авторизации и профиля
  product-catalog-service/   Go-сервис каталога, корзины и покупок
  recommendation-service/    сервис персональных рекомендаций
compose_files/               Compose-конфигурация сервисов и мониторинга
db/initdb.sql                актуальная схема и начальные данные PostgreSQL
frontend/                    исходники и Docker-сборка LUMINA UI
nginx/                       reverse proxy и маршрутизация API
tests/                       изолированный backend test runner
swagger/                     объединённая OpenAPI-документация
```

## API

Frontend работает с API через Nginx:

- `/api/auth/*` — регистрация, вход, профиль, токены, баланс и предпочтения;
- `/api/products/*` — каталог товаров;
- `/api/order/*` — текущая корзина и оплата;
- `/api/orders/*` — история покупок.

Актуальные OpenAPI-файлы находятся в `swagger/` и `backend/product-catalog-service/src/docs/`.

## Данные и очистка

Обычная остановка через `docker compose down` сохраняет PostgreSQL volume. Удаление данных выполняется только явной командой:

```bash
make docker-clean
```
