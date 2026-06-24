# Zabbix Web Analytics

Небольшая автономная PHP-страница отчетов по хостам Zabbix через JSON-RPC API.

Проект рассчитан на установку в закрытом контуре рядом с Zabbix web на NGINX + PHP-FPM. Внешние зависимости, Composer и Node.js не нужны.

## Состав проекта

- `config/zabbix_sources.php` - обезличенный пример настройки одного или нескольких Zabbix API.
- `data/.gitkeep` - сохраняет пустой runtime-каталог в Git; рабочая SQLite-база создается автоматически и игнорируется.
- `public/index.php` - основной отчет, фильтры, сортировка и CSV export.
- `public/login.php` - форма входа и проверка учетных данных приложения.
- `public/logout.php` - завершение PHP-сессии.
- `public/assets/app.css` - стили интерфейса.
- `scripts/create_user.php` - CLI-команда создания или обновления локального пользователя.
- `src/Auth.php` - SQLite-хранилище пользователей, сессии и CSRF-защита.
- `src/bootstrap.php` - общая инициализация, загрузка конфигурации и вспомогательные функции.
- `src/ZabbixApi.php` - клиент Zabbix JSON-RPC API.
- `.gitignore` - исключает SQLite и журналы из публикации.

## Возможности

- Несколько источников Zabbix API с выбором в web-интерфейсе.
- Отдельный файл конфигурации источников API.
- Авторизация пользователей приложения через SQLite.
- Верхнее меню: `Отчеты по хостам`.
- Список всех серверов из Zabbix `host.get`.
- Сортировка по IP, host name, visible name, interfaces, Host groups.
- Фильтры по host name, visible name, interfaces, Host groups.
- Отдельные фильтры "Только повторы IP" и "Только повторы host name".
- Подсветка повторяющихся IP и host name.
- Выгрузка текущего результата в CSV.
- Темный интерфейс в стиле Zabbix.

## Требования

- Ubuntu 22.04 или Ubuntu 24.04.
- NGINX.
- PHP-FPM.
- PHP 8.1+.
- PHP extensions: `curl`, `pdo_sqlite`, `mbstring`.
- Сетевой доступ от web-сервера до Zabbix API `api_jsonrpc.php`.
- Zabbix API 7.0.23.

## Установка Пакетов

Для Ubuntu 22.04 и 24.04 достаточно системных пакетов:

```bash
sudo apt update
sudo apt install nginx php-fpm php-curl php-sqlite3 php-mbstring
```

Проверьте версию PHP-FPM и путь к сокету:

```bash
php -v
ls /run/php/php*-fpm.sock
```

Обычно:

- Ubuntu 22.04: `/run/php/php8.1-fpm.sock`
- Ubuntu 24.04: `/run/php/php8.3-fpm.sock`

## Размещение Файлов

Пример пути установки:

```bash
sudo mkdir -p /opt/zabbix-web-analytics
sudo cp -a . /opt/zabbix-web-analytics/
```

Если копируете из архива, итоговая структура должна быть такой:

```text
/opt/zabbix-web-analytics/
  config/
  data/                 # app.sqlite создается при первом запуске
  public/
  scripts/
  src/
  README.md
```

Каталог `public/` должен быть web-root для этой страницы. Каталоги `config/`, `data/`, `src/`, `scripts/` нельзя публиковать напрямую через NGINX.

## Права

SQLite-база создается в `data/app.sqlite`, поэтому `data/` должен быть доступен на запись пользователю PHP-FPM:

```bash
sudo chown -R root:www-data /opt/zabbix-web-analytics
sudo chown -R www-data:www-data /opt/zabbix-web-analytics/data
sudo find /opt/zabbix-web-analytics -type d -exec chmod 750 {} \;
sudo find /opt/zabbix-web-analytics -type f -exec chmod 640 {} \;
```

Если нужно запускать скрипты из каталога `scripts/` обычным shell-пользователем, можно оставить им чтение через группу или выполнять команды через `sudo -u www-data php ...`.

## Настройка Источников Zabbix API

Откройте файл:

```bash
sudo nano /opt/zabbix-web-analytics/config/zabbix_sources.php
```

Минимальный пример с логином и паролем API-пользователя Zabbix:

```php
<?php

return [
    'sources' => [
        'main' => [
            'label' => 'Zabbix main',
            'api_url' => 'https://zabbix.example.com/api_jsonrpc.php',
            'username' => 'api_user',
            'password' => 'change-me',
            'auth_mode' => 'header',
            'verify_ssl' => true,
            'timeout' => 20,
        ],
    ],
];
```

Пример с несколькими источниками:

```php
<?php

return [
    'sources' => [
        'prod' => [
            'label' => 'Production',
            'api_url' => 'https://zabbix-prod.example.com/api_jsonrpc.php',
            'api_token' => 'paste-prod-token-here',
            'auth_mode' => 'header',
            'verify_ssl' => true,
            'timeout' => 20,
        ],
        'test' => [
            'label' => 'Test',
            'api_url' => 'https://zabbix-test.example.com/api_jsonrpc.php',
            'username' => 'api_user',
            'password' => 'change-me',
            'auth_mode' => 'header',
            'verify_ssl' => true,
            'timeout' => 20,
        ],
    ],
];
```

Для Zabbix 7.0 предпочтителен режим:

```php
'auth_mode' => 'header'
```

Он отправляет токен через HTTP-заголовок `Authorization: Bearer`. Если на конкретной связке NGINX/FastCGI этот заголовок не проходит до Zabbix frontend, временно переключите источник на старый режим:

```php
'auth_mode' => 'property'
```

Если Zabbix использует внутренний самоподписанный сертификат, можно указать:

```php
'verify_ssl' => false
```

Лучше использовать корректный CA-сертификат и оставить `verify_ssl => true`.

## Создание Пользователя Приложения

Пользователь приложения не связан с пользователем Zabbix. Он нужен только для входа на страницу отчетов.

```bash
cd /opt/zabbix-web-analytics
sudo -u www-data php scripts/create_user.php admin "StrongPassword"
```

Команда создает или обновляет пароль пользователя в SQLite.

## Настройка NGINX

Добавьте блоки `location` в тот же `server { ... }`, где уже работает Zabbix web.

Пример размещения страницы по адресу `/zbx-reports/`:

```nginx
location /zbx-reports/ {
    alias /opt/zabbix-web-analytics/public/;
    index index.php;
    try_files $uri $uri/ /zbx-reports/index.php?$query_string;
}

location ~ ^/zbx-reports/(.+\.php)$ {
    alias /opt/zabbix-web-analytics/public/$1;
    fastcgi_pass unix:/run/php/php8.3-fpm.sock;
    fastcgi_index index.php;
    include fastcgi_params;
    fastcgi_param SCRIPT_FILENAME /opt/zabbix-web-analytics/public/$1;
}
```

Для Ubuntu 22.04 замените сокет, если у вас PHP 8.1:

```nginx
fastcgi_pass unix:/run/php/php8.1-fpm.sock;
```

Для Ubuntu 24.04 чаще используется:

```nginx
fastcgi_pass unix:/run/php/php8.3-fpm.sock;
```

Проверить фактический сокет:

```bash
ls /run/php/php*-fpm.sock
```

Проверьте конфигурацию и перезагрузите NGINX:

```bash
sudo nginx -t
sudo systemctl reload nginx
```

После настройки откройте:

```text
https://zabbix.example.com/zbx-reports/
```

## Проверка Работы

1. Откройте `/zbx-reports/`.
2. Войдите пользователем, созданным через `scripts/create_user.php`.
3. Выберите источник Zabbix API.
4. Нажмите `Показать`.
5. Проверьте список хостов, фильтры, сортировку и подсветку повторов.
6. Нажмите `CSV` и убедитесь, что выгружается текущий отфильтрованный результат.

## Частые Проблемы

`PHP extension curl не установлен.`

```bash
sudo apt install php-curl
sudo systemctl restart php*-fpm
```

`could not find driver` или ошибка SQLite.

```bash
sudo apt install php-sqlite3
sudo systemctl restart php*-fpm
```

Фильтр по русскому тексту работает некорректно.

```bash
sudo apt install php-mbstring
sudo systemctl restart php*-fpm
```

Ошибка записи SQLite.

```bash
sudo chown -R www-data:www-data /opt/zabbix-web-analytics/data
sudo chmod 750 /opt/zabbix-web-analytics/data
```

Zabbix API возвращает ошибку авторизации.

- Проверьте `api_url`.
- Проверьте API token или `username`/`password`.
- Если используется `auth_mode => header`, попробуйте `auth_mode => property`.
- Если используется HTTPS с внутренним сертификатом, проверьте CA или временно установите `verify_ssl => false`.

## CSV

Кнопка `CSV` выгружает текущий выбранный источник, фильтры и сортировку.

CSV формируется в UTF-8 с BOM, чтобы файл корректнее открывался в Excel.
