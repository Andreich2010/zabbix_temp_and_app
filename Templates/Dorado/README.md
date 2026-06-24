# Huawei Dorado 3000

- `Dorado 3000 Huawei Traps by SNMP.yaml` — базовый Zabbix-шаблон приема SNMP traps от Huawei Dorado 3000.
- `Dorado 3000 Huawei Traps by SNMP (Alarm IDs).yaml` — расширенный вариант с триггерами по идентификаторам аварий из trap payload.

Настройте `snmptrapd`/`zabbix_trap_receiver`, сопоставьте имя хоста и проверьте alarm IDs на своей версии OceanStor/Dorado перед включением триггеров.

