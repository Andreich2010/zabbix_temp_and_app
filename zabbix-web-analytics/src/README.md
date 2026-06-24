# Application source

- `bootstrap.php` — запускает сессию, определяет пути, загружает классы и предоставляет HTML escaping helper.
- `Auth.php` — инициализирует SQLite-схему пользователей, проверяет пароль, управляет сессией и CSRF token.
- `ZabbixApi.php` — выполняет JSON-RPC запросы к Zabbix API с token или username/password authentication.

Этот каталог не должен быть доступен напрямую из web-root.

