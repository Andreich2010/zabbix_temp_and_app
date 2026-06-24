# VMware monitoring

Материалы для мониторинга VMware vCenter через Zabbix.

- [vmware_batch_poller](vmware_batch_poller/) — актуальная схема: один внешний Python poller собирает пакет VM и отправляет данные в Zabbix trapper items.
- [OLD](OLD/) — архивный шаблон прямого опроса vCenter через JavaScript preprocessing/REST API.

Для новых развертываний предпочтителен batch poller: он уменьшает число REST-сессий vCenter и централизует отправку данных.

