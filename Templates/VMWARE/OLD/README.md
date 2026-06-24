# Archived VMware template

- `zabbix_vmware_v2_4_1_template_zbx70_import.json` — архивный JSON-экспорт шаблона VMware REST monitoring для Zabbix 7.0. Он создает REST-сессию из JavaScript preprocessing и собирает сведения о VM и состоянии vCenter.

Файл сохранен для совместимости и сравнения. Для новых установок используйте соседний `vmware_batch_poller`, чтобы не создавать большое число REST-сессий.

