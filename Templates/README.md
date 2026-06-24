# Zabbix templates

Коллекция шаблонов и справочных материалов для серверов, сетевого оборудования, систем хранения данных и VMware. Перед импортом сверяйте версию экспорта с вашей версией Zabbix и проверяйте макросы, MIB и value maps.

## Файлы в корне каталога

- `Template SNMP Device Cisco Zabbix 7.0.4 All-in-One.yaml` — объединенный SNMP-шаблон для устройств Cisco под Zabbix 7.0.4.
- `Template_Dell_iDRAC_SNMPv2.zbx.xml` — XML-экспорт шаблона Dell iDRAC по SNMPv2.
- `ValueMaps_Dell_iDRAC.zbx.xml` — отдельный XML-экспорт value maps, используемых Dell iDRAC-шаблонами.
- `template_server_dell_idrac_snmp.yaml` — расширенный YAML-шаблон мониторинга Dell iDRAC по SNMP.
- `template_server_dell_idrac_snmp70.yaml` — вариант Dell iDRAC для импорта в Zabbix 7.0.
- `template_server_dell_r750_snmp.yaml` — адаптация SNMP-мониторинга для сервера Dell PowerEdge R750.
- `template_san_huawei_oceanstor_v6_snmp70.yaml` — мониторинг Huawei OceanStor V6 по SNMP для Zabbix 7.0.

## Подкаталоги

- [Dorado](Dorado/) — прием и классификация SNMP traps Huawei Dorado 3000.
- [Network](Network/) — общие и вендорские SNMP-шаблоны сетевого оборудования.
- [VMWARE](VMWARE/) — VMware REST/batch polling и архивный шаблон.
- [инферит](инферит/) — MIB и руководство платы ASRock Rack/Инферит.
- [Иртыш](Иртыш/) — шаблоны и документация СХД Baum, а также инструкция развертывания Zabbix Appliance.
- [Континент](Континент/) — комплексный шаблон мониторинга платформы «Континент».

