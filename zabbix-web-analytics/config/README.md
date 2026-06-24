# Configuration

- `zabbix_sources.php` — PHP-конфигурация доступных источников Zabbix API: подпись, endpoint, способ аутентификации, TLS verification и timeout.

Файл содержит только демонстрационный endpoint `https://zabbix.example.com/api_jsonrpc.php` и placeholder токена. В production храните реальные значения с правами чтения только у пользователя PHP-FPM; не публикуйте их в Git.

