# Network templates

SNMP-шаблоны для сетевых устройств. Файлы с `backup` в имени являются архивными сборками и требуют особенно внимательной проверки перед импортом.

- `template_net_generic_snmp 70.yaml` — базовый шаблон сетевого устройства по SNMP для Zabbix 7.0.
- `template_net_cisco_catalyst_3750_24ts_snmp.yaml` — шаблон Cisco Catalyst 3750V2-24TS по SNMP.
- `template_net_cisco_catalyst_3750_24ts_snmp 7.4.yaml` — вариант того же шаблона для Zabbix 7.4.
- `emplate_net_cisco_catalyst_3750_24ts_snmp 7.0.yaml` — вариант для Zabbix 7.0; в имени исходного файла отсутствует первая буква `t`.
- `Template Net Network Generic Device SNMPv2 bk.yaml` — минимальный архивный XML/YAML-экспорт общего SNMPv2-шаблона.
- `Template backup Network and modules.yaml` — крупная архивная коллекция сетевых шаблонов и модулей разных производителей.
- [Huawei](Huawei/) — дополнительные шаблоны Huawei.

