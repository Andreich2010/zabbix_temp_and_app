# HTTPS certificate auto-discovery by subnet

Пакет автоматически сканирует заданные CIDR-сети, обнаруживает открытые TLS-порты, при необходимости определяет PTR-имя и создает через Zabbix LLD элементы данных и триггеры срока действия сертификатов.

## Файлы

- `https_subnet_discovery.py` — внешний Python-скрипт для поиска открытых TCP-портов и формирования LLD JSON с IP, портом, PTR hostname и признаком проверки PTR.
- `zabbix_7_0_https_certificates_auto_discovery_by_subnet_v2.yaml` — шаблон Zabbix 7.0 с discovery rule, item prototypes `web.certificate.get[]` и триггерами истечения сертификата.
- `README_installation_v2.MD` — подробная инструкция установки external script, импорта шаблона, настройки макросов и диагностики.

Примеры используют документальные подсети `192.0.2.0/24` и `198.51.100.0/24`, которые необходимо заменить локальными диапазонами после импорта.

