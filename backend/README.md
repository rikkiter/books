# Backend MVP «Листай»

Бесплатный букшеринг через партнерские точки. [Контракт OpenAPI](../docs/openapi.yaml)
описывает каталог, изображения, сообщения, административную проверку и два транспорта
авторизации: мобильные Bearer-токены и веб-сессии в HttpOnly-cookie.
Веб использует SDK Яндекса либо резервный Authorization Code/PKCE без SDK.
В резервном пути обмен кода и проверка профиля выполняются только на backend.

React frontend находится в [`../frontend`](../frontend/README.md). Общий Compose
собирает его через npm ci и обслуживает Caddy; `/api/v1/*`, `/health`, `/docs`,
`/redoc` и `/openapi.json` сохраняются. Сайт открывается по корневому URL Caddy.
Инструкция DNS, HTTPS и регистрации Redirect URI — в README frontend.

## Локальный запуск

Нужны Docker Engine с работающим daemon и Docker Compose >=2.24.4. Для работы с
Python на хосте нужен [uv](https://docs.astral.sh/uv/getting-started/installation/).
Python 3.13.18 закреплён в `.python-version`, зависимости — в `uv.lock`.

```sh
cd /Users/rikkiter/projects/books/backend
cp .env.example .env
docker compose config
docker compose up --build -d --wait
curl http://localhost:8080/health
curl http://localhost:8080/api/v1/points
```

Повторно не копируйте `.env.example` поверх настроенного `.env`. Swagger UI:
[localhost:8080/docs](http://localhost:8080/docs). `/openapi.json` отдаёт исходный
согласованный контракт, а не автоматически упрощённую схему FastAPI.

Сервис `migrate` применяет Alembic до запуска API. PostgreSQL, Redis и MinIO
не публикуют порты на хост. Состояние PostgreSQL, MinIO и Caddy хранится в volumes.
`docker compose down` останавливает окружение с сохранением данных.
Не используйте `down -v` для окружения с нужными данными.

MinIO Community архивирован, готовые официальные образы недоступны. Поэтому
`Dockerfile.minio` собирает официальный
[security release RELEASE.2025-10-15T17-29-55Z](https://github.com/minio/minio/releases/tag/RELEASE.2025-10-15T17-29-55Z)
из исходников через Go modules с проверкой сумм. Первая сборка требует интернета,
дополнительного места и нескольких минут. Это воспроизводимый вариант для локального
MVP; он не является обещанием продолжающейся поддержки MinIO Community. Для рабочего
окружения нужно отдельно выбрать поддерживаемую поставку MinIO и закрепить её образ.

## Реальный вход и первый администратор

Для резервного веб-входа добавьте в OAuth-приложение Redirect URI
`https://listai-dev.duckdns.org/api/v1/auth/web/oauth/callback` (для другого WEB_ORIGIN
используйте соответствующий origin). Старый `/auth/yandex/token` сохраните для SDK.
Client secret не требуется: применяется PKCE S256. В Compose серверный
`YANDEX_WEB_CLIENT_ID` по умолчанию берётся из `VITE_YANDEX_CLIENT_ID`; этот ID должен
входить в `YANDEX_CLIENT_IDS`. При запуске через uv настройки читаются из `.env`:
если `YANDEX_WEB_CLIENT_ID` не задан, используется `VITE_YANDEX_CLIENT_ID`.
Не задавайте пустой override при запуске через uv, если хотите использовать VITE-настройку.

Попытки хранятся в PostgreSQL; миграция `0005` обязательна. Обновление сервера:

```sh
docker compose -f compose.yaml -f compose.production.yaml build api caddy
docker compose -f compose.yaml -f compose.production.yaml run --rm migrate
docker compose -f compose.yaml -f compose.production.yaml up -d --wait
```

Точное поведение, защита state/PKCE, ошибки и проверка сессии исходным окном описаны
в [контракте Яндекс ID](../docs/yandex-id.md#резервный-вход-без-sdk). Для callback
не включайте логирование query: код Яндекса является одноразовым секретом.

Укажите в `.env` реальные зарегистрированные приложения для веба и мобильных платформ:
`YANDEX_CLIENT_IDS=["реальный-client-id"]`. Не помещайте OAuth-токены в `.env`,
командную строку, Git или логи. Передавайте их в теле `/api/v1/auth/yandex` по HTTPS.
Пустой allowlist возвращает 503 `IDENTITY_PROVIDER_UNAVAILABLE`; тестового входа
в рабочем приложении нет. Отсутствие настроек не мешает публичному каталогу.

После первого настоящего входа назначьте права по проверенному строковому `id`
Яндекса (не email, login и не `psuid`):

```sh
docker compose exec api python -m app.cli grant-admin --yandex-id '<проверенный id>'
```

Команда не создаёт пользователя, если он ещё не вошёл. Повторное назначение допустимо.
Права читаются из БД при каждом запросе, поэтому новый вход после назначения не нужен.
Пустая БД не содержит вымышленных точек, книг или администраторов.

## Веб-авторизация

Контракт и последовательность запросов: [docs/yandex-id.md](../docs/yandex-id.md).
Для веба используются GET /api/v1/auth/web/csrf, POST /api/v1/auth/web/yandex,
POST /api/v1/auth/web/refresh и POST /api/v1/auth/web/logout; пользователь читается
через общий GET /api/v1/me. Мобильные endpoints и JSON TokenPair сохраняются.

Настроить платформу «Веб-сервисы» в Яндекс OAuth, точный Redirect URI вспомогательной
страницы, Client ID в YANDEX_CLIENT_IDS, WEB_ORIGIN и отдельный CSRF_SECRET.
Client ID и URL страницы публичны; CSRF_SECRET остаётся на сервере.
Учётные токены веб-сессии хранятся только в HttpOnly/Secure/SameSite=Lax cookie,
а CSRF-токен передаётся в JSON и затем в X-CSRF-Token.
Изменяющие cookie-запросы требуют точного Origin и CSRF-проверки.
Для локальной браузерной проверки использовать HTTPS с корректным origin;
обычный HTTP-пример запуска выше предназначен для публичного API.
Собственные токены в JavaScript, browser storage и URL не передаются.

## Разработка и миграции

```sh
uv sync --locked --all-groups
uv run ruff check .
uv run ruff format --check .
uv run pytest
uv run python scripts/validate_contract.py
```

Обычный `pytest` запускает unit-тесты и явно пропускает интеграционные. Подготовка
отдельной инфраструктуры для полного набора описана ниже. Для локального API можно
использовать эти же тестовые сервисы, но не запускайте тесты одновременно с ручной
работой: тесты очищают тестовую БД.

```sh
docker compose -f compose.test.yaml up --build -d --wait
export DATABASE_URL=postgresql+asyncpg://listai_test:listai_test@127.0.0.1:55432/listai_test
export REDIS_URL=redis://127.0.0.1:56379/0
export MINIO_ENDPOINT=127.0.0.1:59000
export MINIO_ACCESS_KEY=listai-test
export MINIO_SECRET_KEY=listai-test-password
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --no-access-log --no-proxy-headers
```

Смена окружения выполняется до миграции. Не запускайте Alembic с адресом рабочей
БД для проверки миграций. В Compose миграцию существующего локального окружения
можно отдельно выполнить `docker compose run --rm migrate`.

Новые изменения схемы оформляйте отдельной миграцией:
`uv run alembic revision --autogenerate -m 'описание'`, затем проверяйте SQL и
применение на чистой тестовой БД. `create_all` при запуске приложения не используется.

## Полная проверка на отдельных сервисах

```sh
docker compose -f compose.test.yaml config
docker compose -f compose.test.yaml up --build -d --wait
DATABASE_URL=postgresql+asyncpg://listai_test:listai_test@127.0.0.1:55432/listai_test uv run alembic upgrade head
RUN_INTEGRATION=1 uv run pytest
DATABASE_URL=postgresql+asyncpg://listai_test:listai_test@127.0.0.1:55432/listai_test uv run alembic check
docker compose -f compose.test.yaml down
```

Тестовая инфраструктура имеет отдельное имя `listai-test`, отдельные credentials,
порты 55432/56379/59000 только на localhost и временное хранилище. Остановка уничтожает
её данные. Интеграционные фикстуры используют фиксированный адрес `listai_test`,
игнорируют рабочий `DATABASE_URL`, применяют миграции и очищают только тестовые таблицы.
Для проверки миграции с нуля сначала остановите тестовое окружение и создайте его снова.

API проверяется через HTTPX `ASGITransport` с запуском/завершением lifespan;
PostgreSQL, Redis и MinIO настоящие, Яндекс подменён только в тестах контролируемым
HTTPX transport. Ответы проверяются против исходного OpenAPI, включая форматы UUID
и дат. Проверяются ротация/отзыв/истечение токенов, права, пять типов сообщений,
остатки и предупреждения, атомарный откат, конкурирующие версии, идемпотентность,
публикация/приватность фото, лимиты и отказ Redis. Реальный LoginSDK требует отдельной
проверки с зарегистрированными приложениями iOS/Android.

## Данные, конфигурация и эксплуатация

Структура: `router → service → repository`; ORM в `models`, публичные Pydantic
схемы в `schemas`, внешние клиенты в `infrastructure`. Сервисы управляют транзакциями.
Все настройки собраны в `app/core/config.py`, примеры и лимиты — в `.env.example`.
Сессии и успешные ответы идемпотентности хранятся в PostgreSQL. Access/refresh
токены случайные, в БД записываются только SHA-256 хеши. Ротация однократна;
logout по любому refresh этой сессии отзывает все её access tokens. Старые access
действуют до собственного истечения или logout. Провайдерские токены не хранятся.

Идемпотентность действует минимум 24 часа в области пользователь + метод + полный
путь, проверяется до изменившейся версии и Redis. Истёкший ключ допускает новую
операцию; клиент должен использовать новый ключ. Истёкшие записи не удаляются
автоматически пачками: очистку и срок хранения истории нужно определить при
эксплуатации; на корректность повторов и срок действия токенов это не влияет.

Книга удаляется логически, только без положительных остатков. Снимки сообщений и
нулевые остатки сохраняются. Все изменения остатка блокируют запись книги;
обработка нескольких книг берёт блокировки по UUID. Это защищает создание первой
пары и удаление книги от гонок. Частичная обработка при конфликте версий откатывается.

Bucket создаётся приватным при первой загрузке. Файлы выдаются только через API.
Публичность вычисляется по текущим ссылкам из опубликованных описаний книг/точек;
фотографии полок всегда приватны. Формат проверяется Pillow по содержимому,
декодирование и MinIO SDK выполняются в thread pool с сетевыми таймаутами.
Лимит файла — 10 MiB, суммарный защитный предел multipart-тела — 12 MiB.
Размер распакованного изображения ограничен 25 миллионами пикселей.
При ошибке сохранения метаданных загруженный объект удаляется; если недоступность
MinIO мешает очистке, ошибка фиксируется без токенов, объект остаётся приватным.
Для сбоев питания между MinIO и PostgreSQL требуется периодическая сверка объектов
при эксплуатации: общей транзакции у этих хранилищ нет.

Redis содержит только скользящие окна. Lua использует серверное время Redis и
атомарно выполняет удаление устаревших записей, проверку, добавление и TTL.
При отказе Redis ограничиваемые операции дают 503 `RATE_LIMITER_UNAVAILABLE`,
каталог и logout продолжают работать. Этот ответ добавлен в четыре операции
OpenAPI по требованию AGENTS.md. В контракте и сценариях также уточнён предел
multipart-тела 12 MiB и 25 миллионов пикселей: они ограничивают расход временного
диска и памяти до сохранения файла.
Бизнес-операции контракта не менялись.

Для рабочего домена замените демонстрационные пароли и `CURSOR_SECRET`, настройте
реальные Client IDs и `SITE_ADDRESS=<ваш домен>`, DNS и входящие порты 80/443:

```sh
docker compose -f compose.yaml -f compose.production.yaml config
docker compose -f compose.yaml -f compose.production.yaml up --build -d --wait
```

Caddy получает HTTPS-сертификаты автоматически. API имеет исходящий доступ к
Яндексу, инфраструктура находится во внутренней сети. Только Caddy с фиксированным
IP 172.29.237.10 доверен Uvicorn для proxy-заголовков; произвольный клиентский
`X-Forwarded-For` не задаёт IP лимитера. Не публикуйте порт API напрямую. Если
меняете подсеть Compose, синхронно измените IP Caddy и `FORWARDED_ALLOW_IPS`.
Внешний балансировщик перед Caddy потребует отдельной настройки доверенных proxy.

До рабочего развёртывания нужны реальные домен/HTTPS, секреты, настройки OAuth,
вошедший аккаунт первого администратора, поддерживаемая поставка MinIO,
резервное копирование PostgreSQL/MinIO и проверка восстановления. Локальный HTTP
предназначен для разработки; реальные токены нельзя отправлять по открытому HTTP.
