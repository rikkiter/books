# Листай

Бесплатный букшеринг через партнёрские точки: адаптивный веб-интерфейс читателя,
административная проверка сообщений и FastAPI backend.

- [Frontend: запуск, страницы, тесты и Яндекс ID](frontend/README.md)
- [Backend: инфраструктура, миграции и тесты](backend/README.md)
- [Требования MVP](docs/idea.md), [пользовательские сценарии](docs/user-flow.md)
- [OpenAPI](docs/openapi.yaml), [контракт авторизации](docs/yandex-id.md)

Frontend и API обслуживаются Caddy на одном origin. Локально:

```sh
cd backend
cp .env.example .env  # только при первой настройке
docker compose up --build -d --wait
```

Каталог открывается на [localhost:8080](http://localhost:8080), API — по `/api/v1`.
Пустое окружение не содержит вымышленных данных. Для веб-входа нужен HTTPS,
зарегистрированный Client ID и серверный CSRF_SECRET — подробности в frontend README.
