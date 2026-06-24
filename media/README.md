# Media types and RT Link integration

Интеграции для доставки событий Zabbix в RT Link/BotX и получения графиков Zabbix по командам из чата.

## Файлы и каталоги

- `Express.ms.js` — JavaScript webhook для Zabbix Media type. Отправляет событие в BotX, сохраняет `sync_id` в тегах события и обновляет сообщение при восстановлении.
- [rtlink-zabbix-bot](rtlink-zabbix-bot/) — Node.js-сервис для двусторонней интеграции BotX с несколькими Zabbix API.

В webhook передаются URL BotX, токен и идентификатор чата через параметры Media type. Реальные значения должны храниться только в Zabbix или локальном `.env`, а не в репозитории.

