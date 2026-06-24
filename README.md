# Zabbix templates and integrations

Набор шаблонов, интеграций и вспомогательных инструментов для Zabbix. Репозиторий содержит media type для RT Link/BotX, библиотеку SNMP- и VMware-шаблонов, web-отчет по хостам и автоматическое обнаружение HTTPS-сертификатов.

## Каталоги

- [media](media/) — webhook Zabbix и сервис [RT Link Zabbix Bot](media/rtlink-zabbix-bot/) для отправки уведомлений, команд и графиков через BotX.
- [Templates](Templates/) — шаблоны Zabbix для серверов, сетевого оборудования, СХД, VMware и специализированных платформ:
  - [Dorado](Templates/Dorado/)
  - [Network](Templates/Network/) / [Huawei](Templates/Network/Huawei/)
  - [VMWARE](Templates/VMWARE/) / [OLD](Templates/VMWARE/OLD/) / [vmware_batch_poller](Templates/VMWARE/vmware_batch_poller/) / [postman](Templates/VMWARE/vmware_batch_poller/postman/) / [templates](Templates/VMWARE/vmware_batch_poller/templates/)
  - [инферит](Templates/инферит/)
  - [Иртыш](Templates/Иртыш/)
  - [Континент](Templates/Континент/)
- [zabbix-web-analytics](zabbix-web-analytics/) — автономная PHP-страница для поиска, фильтрации и анализа хостов из нескольких Zabbix API: [config](zabbix-web-analytics/config/), [data](zabbix-web-analytics/data/), [public](zabbix-web-analytics/public/), [assets](zabbix-web-analytics/public/assets/), [scripts](zabbix-web-analytics/scripts/), [src](zabbix-web-analytics/src/).
- [zabbix_https_subnet_cert_monitor_v2_package](zabbix_https_subnet_cert_monitor_v2_package/) — обнаружение HTTPS/TLS-сервисов в подсетях и мониторинг срока действия сертификатов.

README внутри каждого каталога описывает назначение находящихся там файлов и порядок применения.



## Использование шаблонов

Большинство файлов YAML/XML/JSON импортируются через `Data collection -> Templates -> Import` в интерфейсе Zabbix. Перед импортом проверьте версию Zabbix, необходимые MIB, SNMP credentials, макросы и зависимости шаблона. Архивные варианты помечены в README соответствующих каталогов.
