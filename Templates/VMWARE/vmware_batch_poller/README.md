# VMware batch poller для Zabbix

Папка содержит новую схему мониторинга VMware vCenter через внешний batch poller и Zabbix trapper items.

Цель: оставить отдельные задискаверенные хосты `[VM] ...`, но не создавать сотни REST-сессий к vCenter. Один запуск poller-а открывает одну vCenter REST session, опрашивает пачку VM, закрывает session и отправляет значения в Zabbix пачкой через sender protocol.

## Что в папке

- `vmware_batch_poller.py` - основной poller на Python 3.12+, без внешних Python-библиотек.
- `config.example.json` - пример конфига.
- `postman/VMWARE Batch API check.postman_collection.json` - обезличенная Postman-коллекция для ручной проверки VMware REST API.
- `templates/VMWARE Batch v.1.0.0.yaml` - первая версия Zabbix 7.0 template export.
- `templates/VMWARE Batch v.1.0.1.yaml` - версия шаблона с последующими исправлениями элементов и LLD.
- `templates/VMWARE Batch v.1.0.2.yaml` - промежуточная версия шаблона batch polling.
- `templates/VMWARE Batch v.1.0.3.yaml` - актуальная версия Zabbix 7.0 template export.
- `templates/zabbix.conf` - обезличенный пример NGINX-конфигурации для Zabbix, RT Link bot и web analytics.

## Куда класть файлы на Zabbix proxy

Рекомендуемая раскладка на Linux proxy:

```text
/opt/vmware_batch_poller/
  vmware_batch_poller.py

/etc/zabbix/vmware_batch_poller/
  config.json
  vcenter01.env

/var/lib/zabbix/vmware-batch/
  <state files создаются автоматически>

/var/log/zabbix/
  vmware_batch_poller.log
```

Шаблон `templates/VMWARE Batch v.1.0.3.yaml` не нужно класть на proxy для работы. Его нужно импортировать в веб-интерфейсе Zabbix Server.

Пример установки файлов:

```bash
sudo install -o root -g root -m 0755 -d /opt/vmware_batch_poller
sudo install -o root -g root -m 0755 vmware_batch_poller.py /opt/vmware_batch_poller/

sudo install -o root -g zabbix -m 0750 -d /etc/zabbix/vmware_batch_poller
sudo install -o zabbix -g zabbix -m 0750 -d /var/lib/zabbix/vmware-batch

sudo cp config.example.json /etc/zabbix/vmware_batch_poller/config.json
sudo chown root:zabbix /etc/zabbix/vmware_batch_poller/config.json
sudo chmod 0640 /etc/zabbix/vmware_batch_poller/config.json

sudo touch /var/log/zabbix/vmware_batch_poller.log
sudo chown zabbix:zabbix /var/log/zabbix/vmware_batch_poller.log
sudo chmod 0640 /var/log/zabbix/vmware_batch_poller.log
```

Файл с паролем через environment:

```bash
sudo tee /etc/zabbix/vmware_batch_poller/vcenter01.env >/dev/null <<'EOF'
VCENTER01_PASSWORD=change-me
EOF

sudo chown root:zabbix /etc/zabbix/vmware_batch_poller/vcenter01.env
sudo chmod 0640 /etc/zabbix/vmware_batch_poller/vcenter01.env
```

## Настройка `config.json` для работы через Zabbix proxy

Если poller запускается прямо на Zabbix proxy, отправляйте trapper-данные в локальный proxy:

```json
{
  "state_dir": "/var/lib/zabbix/vmware-batch",
  "log_file": "/var/log/zabbix/vmware_batch_poller.log",
  "zabbix_sender": {
    "server": "127.0.0.1",
    "port": 10051,
    "timeout": 30,
    "chunk_size": 250
  },
  "vcenters": [
    {
      "name": "vcenter01",
      "url": "https://vcenter.example.com",
      "username": "monitor@example.com",
      "password_env": "VCENTER01_PASSWORD",
      "session_endpoint": "/rest/com/vmware/cis/session",
      "verify_ssl": false,
      "timeout": 60,
      "zabbix_host": "VMWARE vCenter",
      "vm_host_format": "VM_{vm_id}",
      "vm_visible_name_format": "[VM] {vm_name}",
      "batch_size": 100,
      "inventory_interval_seconds": 1800,
      "skip_batch_on_first_inventory": true,
      "collect_details": true,
      "collect_filesystems": true,
      "send_new_filesystem_values_immediately": false,
      "filesystem_include_path_regexes": [
        "^/$",
        "^/boot$",
        "^/boot/efi$",
        "^[A-Za-z]:[\\\\/]*$"
      ],
      "filesystem_exclude_path_prefixes": [
        "/var/lib/kubelet",
        "/var/lib/docker",
        "/var/run/docker",
        "/run/docker",
        "/var/lib/containerd",
        "/run/containerd",
        "/var/lib/rancher/k3s/agent/kubelet"
      ],
      "filesystem_exclude_path_regexes": []
    }
  ]
}
```

Важные поля:

- `zabbix_sender.server`: `127.0.0.1`, если poller отправляет в локальный Zabbix proxy.
- `zabbix_sender.port`: обычно `10051`.
- `vcenters[].zabbix_host`: имя основного хоста vCenter в Zabbix. Оно должно совпадать точно.
- `batch_size`: сколько powered-on VM опрашивать за один запуск и одну vCenter session.
- `inventory_interval_seconds`: как часто обновлять полный список VM из vCenter.
- `skip_batch_on_first_inventory`: первый запуск отправит только LLD хостов, а метрики VM начнутся со следующего запуска. Это снижает ошибки `host not found` после первого discovery.
- `send_new_filesystem_values_immediately`: по умолчанию `false`. Для новых guest filesystem первый проход отправляет только LLD, а значения `free/pfree/capacity` отправляются со следующего попадания VM в batch, когда Zabbix уже создал item prototypes.
- `filesystem_include_path_regexes`: allow-list mount point-ов, которые можно отправлять в LLD. По умолчанию остаются только Linux `/`, `/boot`, `/boot/efi` и Windows-диски вида `C:\`, `D:\`.
- `filesystem_exclude_path_prefixes`: префиксы guest filesystem mount point, которые не надо отправлять в LLD. По умолчанию исключаются Kubernetes kubelet, Docker и containerd mount points.
- `filesystem_exclude_path_regexes`: дополнительные regex-фильтры по mount point. Обычно достаточно `filesystem_exclude_path_prefixes`.

На proxy должен быть включен приём trapper/sender данных. В `zabbix_proxy.conf` проверьте:

```text
ListenPort=10051
StartTrappers=5
```

Если poller запускается не на proxy, а на отдельной машине, в `zabbix_sender.server` укажите IP/DNS того Zabbix proxy, который мониторит эти хосты, и откройте доступ к порту `10051`.

## Подключение шаблона в Zabbix

1. В веб-интерфейсе Zabbix импортируйте:

```text
vmware_batch_poller/templates/VMWARE Batch v.1.0.3.yaml
```

2. Создайте или выберите основной host для vCenter, например:

```text
Host name: VMWARE vCenter
Visible name: VMWARE vCenter
```

3. На этом host укажите:

```text
Monitored by proxy: <ваш Zabbix proxy>
```

Это важно: если trapper values отправляются в proxy, host должен быть назначен на этот proxy.

4. Подключите к этому host template:

```text
VMWARE Batch vCenter
```

5. Убедитесь, что группа хостов существует:

```text
Virtual machines
```

Шаблон импортирует эту группу, но если она уже есть в Zabbix с другим UUID и импорт ругается, используйте существующую группу `Virtual machines`.

6. Проверьте host prototype:

```text
Template: VMWARE Batch vCenter
Discovery rules: VMWARE Batch: VM host discovery
Host prototypes: {#VM.VISIBLE_NAME}
```

Хосты VM будут создаваться так:

```text
Host name: VM_<vm-id>
Visible name: [VM] <vm name>
Group: Virtual machines
Template: VMWARE Batch VM
```

Если после discovery VM-хосты не назначаются на нужный proxy, отредактируйте host prototype в Zabbix UI и укажите тот же proxy или proxy group. В большинстве установок host prototype наследует контекст discovery, но это лучше проверить после первого discovery.

### Исключения VM из host discovery

В discovery rule `VMWARE Batch: VM host discovery` есть LLD filter:

```text
{#VM.NAME} does not match {$VM_EXCLUDE_LIST}
```

`{#VM.NAME}` - это исходное имя VM из vCenter, без префикса `[VM]`. Префикс `[VM]` есть только в visible name `{#VM.VISIBLE_NAME}`. Поэтому для исключения VM с именами `OF...` и `DIT...` используйте:

```text
{$VM_EXCLUDE_LIST} = ^(OF|DIT).*
```

Неправильный вариант для этого фильтра:

```text
^\[VM\] (OF.*|DIT.*)
```

Такой regex не совпадёт с `{#VM.NAME}`, потому что `[VM]` в нём отсутствует.

Если исключения нужно выключить:

```text
{$VM_EXCLUDE_LIST} = ^$
```

Важно: LLD filter применяется при обработке следующего trapper value `vmware.batch.vm.discovery`. Нажатие `Update` в шаблоне само по себе не пересоздаёт discovery. Уже созданные discovered hosts не удаляются сразу: в шаблоне стоит `lifetime_type: DELETE_NEVER`, а отключение lost resources - через `7d`. Для немедленной очистки удалите такие discovered hosts вручную или временно измените lifetime в discovery rule.

## Как работает poller

Один запуск:

1. Открывает одну REST session в vCenter.
2. При необходимости обновляет inventory через `/rest/vcenter/vm`.
3. Берёт только `POWERED_ON` VM.
4. Сортирует VM по ID.
5. Берёт следующую пачку по `state.json` cursor.
6. Для каждой VM в пачке собирает details и guest filesystems.
7. Закрывает REST session.
8. Отправляет все значения в Zabbix через sender protocol.
9. Сохраняет локальные state/cache файлы.

Пример:

- powered-on VM: `600`
- `batch_size`: `100`
- запуск poller-а: каждые `5` минут

Итог: все 600 VM опрашиваются примерно за 30 минут, а к vCenter создаётся 6 REST-сессий за 30 минут, а не сотни или тысячи.

## Где хранится состояние

Для каждого vCenter создаётся подпапка в `state_dir`, например:

```text
/var/lib/zabbix/vmware-batch/vcenter01/
  state.json
  inventory.json
  failures.json
  last_payload.json
```

Файлы:

- `state.json` - cursor, последний запуск, последняя session, результат отправки в Zabbix.
- `inventory.json` - последний список VM из vCenter и имена Zabbix-хостов.
- `failures.json` - VM, которые не удалось опросить в последнем успешном цикле.
- `last_payload.json` - последний payload, который poller подготовил для Zabbix.

Эти файлы должны быть доступны на запись пользователю `zabbix`, если запуск идёт от него.

## Первый запуск

Сначала проверьте dry-run:

```bash
sudo -u zabbix env VCENTER01_PASSWORD='change-me' \
  /usr/bin/python3.12 /opt/vmware_batch_poller/vmware_batch_poller.py \
  -c /etc/zabbix/vmware_batch_poller/config.json \
  --dry-run --debug
```

Потом отправьте discovery в Zabbix:

```bash
sudo -u zabbix env VCENTER01_PASSWORD='change-me' \
  /usr/bin/python3.12 /opt/vmware_batch_poller/vmware_batch_poller.py \
  -c /etc/zabbix/vmware_batch_poller/config.json
```

Если `skip_batch_on_first_inventory=true`, первый запуск отправит discovery VM-хостов, но не будет сразу отправлять VM-метрики. Это нормально. Подождите, пока Zabbix создаст `[VM]` хосты, затем запустите poller второй раз.

Если в `state.json` уже есть inventory и нужно принудительно повторить “первый запуск”, удалите подпапку конкретного vCenter:

```bash
sudo systemctl stop vmware-batch-poller.timer
sudo rm -rf /var/lib/zabbix/vmware-batch/vcenter01
```

Важно: в актуальной версии `--dry-run` не меняет state/cache файлы. Если использовалась старая версия poller-а, где dry-run уже успел создать `/var/lib/zabbix/vmware-batch/vcenter01/state.json`, удалите подпапку vCenter перед первым реальным запуском:

```bash
sudo rm -rf /var/lib/zabbix/vmware-batch/vcenter01
```

После этого первый реальный запуск отправит только discovery, а не VM-метрики.

## Запуск через systemd timer

Файл `/etc/systemd/system/vmware-batch-poller.service`:

```ini
[Unit]
Description=VMware batch poller for Zabbix
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
User=zabbix
Group=zabbix
EnvironmentFile=/etc/zabbix/vmware_batch_poller/vcenter01.env
ExecStart=/usr/bin/python3.12 /opt/vmware_batch_poller/vmware_batch_poller.py -c /etc/zabbix/vmware_batch_poller/config.json
```

Файл `/etc/systemd/system/vmware-batch-poller.timer`:

```ini
[Unit]
Description=Run VMware batch poller every 5 minutes

[Timer]
OnBootSec=2min
OnUnitActiveSec=5min
AccuracySec=30s
Persistent=true

[Install]
WantedBy=timers.target
```

Включение:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now vmware-batch-poller.timer
sudo systemctl list-timers vmware-batch-poller.timer
```

Проверка логов:

```bash
journalctl -u vmware-batch-poller.service -n 100 --no-pager
tail -f /var/log/zabbix/vmware_batch_poller.log
```

## Запуск через cron

Если systemd timer не нужен:

```cron
*/5 * * * * zabbix . /etc/zabbix/vmware_batch_poller/vcenter01.env; /usr/bin/python3.12 /opt/vmware_batch_poller/vmware_batch_poller.py -c /etc/zabbix/vmware_batch_poller/config.json
```

Для `/etc/cron.d/vmware-batch-poller` лучше использовать отдельный shell-wrapper, чтобы не светить пароль в cron.

## Как понять, что всё работает

На основном vCenter host появятся trapper items:

- `vmware.batch.session.status`
- `vmware.batch.session.logout.status`
- `vmware.batch.vm.discovery`
- `vmware.batch.vm.total`
- `vmware.batch.vm.powered_on`
- `vmware.batch.failed.vm.count`
- `vmware.batch.last.run`

Должны создаться host prototypes в группе:

```text
Virtual machines
```

На `[VM]` хостах появятся:

- `vmware.batch.vm.poll.status`
- `vmware.batch.vm.poll.error`
- `vmware.batch.vm.power_state`
- `vmware.batch.vm.cpu_count`
- `vmware.batch.vm.memory.size`
- `vmware.batch.vm.disk.*`
- `vmware.batch.vm.fs.count`
- `vmware.batch.vm.fs.error`
- `vmware.batch.vm.fs.discovery`
- `vmware.batch.vm.fs.*[{#FS.ID}]`

## Аварии и диагностика

Глобальные триггеры есть только на `VMWARE Batch vCenter`, чтобы не получать лавину аварий по 600 VM:

- `VMWARE Batch: vCenter REST session cannot be created`
- `VMWARE Batch: vCenter REST session was not closed`
- `VMWARE Batch: one or more VMs cannot be polled`
- `VMWARE Batch: poller has not sent data for 20 minutes`

Если не опрашивается конкретная VM:

1. Откройте Latest data по группе `Virtual machines`.
2. Отфильтруйте key:

```text
vmware.batch.vm.poll.status
```

3. Для проблемных VM смотрите:

```text
vmware.batch.vm.poll.error
```

Также смотрите файл:

```text
/var/lib/zabbix/vmware-batch/<vcenter-name>/failures.json
```

Если не создаются диски guest filesystem, сначала проверьте на `[VM]` хосте:

```text
vmware.batch.vm.fs.count
vmware.batch.vm.fs.error
vmware.batch.vm.fs.discovery
```

`fs.count > 0` означает, что vCenter вернул файловые системы, и Zabbix должен создать item prototypes после обработки LLD. `fs.count = 0` означает, что vCenter для этой VM не вернул guest filesystem. Частая причина - VMware Tools не запущены или не отдают guest operations для этой VM.

Если `fs.error` содержит `VMware Tools are not running`, базовые метрики VM и VMDK всё равно отправляются, но guest filesystem для этой VM недоступен до запуска VMware Tools.

### Лишние mount points в filesystem discovery

vCenter через VMware Tools возвращает guest mount points, а не только “диски” в привычном смысле. Поэтому там могут появляться `/var/lib/postgresql`, `/opt/kaspersky`, `/run/live/medium`, bind mounts и сервисные volume mount points.

Poller сначала применяет `filesystem_include_path_regexes`. В стандартном конфиге в LLD попадают только:

```text
/
/boot
/boot/efi
C:\, D:\, ...
```

Если нужно мониторить отдельный Linux-раздел, например `/data` или `/mnt/backup`, добавьте его в `filesystem_include_path_regexes`:

```json
"filesystem_include_path_regexes": [
  "^/$",
  "^/boot$",
  "^/boot/efi$",
  "^/data$",
  "^/mnt/backup$",
  "^[A-Za-z]:[\\\\/]*$"
]
```

После allow-list дополнительно применяется `filesystem_exclude_path_prefixes`. В стандартном конфиге не отправляются mount points под:

```text
/var/lib/kubelet
/var/lib/docker
/var/run/docker
/run/docker
/var/lib/containerd
/run/containerd
/var/lib/rancher/k3s/agent/kubelet
```

Если уже были созданы LLD items для лишних mount points, после обновления poller-а они перестанут приходить в discovery. Zabbix удалит их по настройке filesystem discovery `Delete lost resources`, в шаблоне это `7d`. Для немедленной очистки удалите такие discovered items вручную в Zabbix UI или временно уменьшите lifetime на discovery rule.

## Частые проблемы

### `processed: 0; failed: N`

Zabbix proxy получил sender payload, но не нашёл host/key.

Проверьте:

- `vcenters[].zabbix_host` точно совпадает с `Host name` vCenter host в Zabbix.
- vCenter host назначен на тот proxy, куда отправляет poller.
- Шаблон `VMWARE Batch vCenter` подключен к vCenter host.
- Первый discovery уже успел создать `[VM]` хосты.
- VM host name в Zabbix совпадает с `VM_<vm-id>` из `inventory.json`.

Если `processed: 0` уже на первом реальном запуске, проблема почти всегда на основном vCenter host, а не на VM-хостах. Проверьте именно host `vcenters[].zabbix_host`:

```bash
grep -n '"zabbix_host"' /etc/zabbix/vmware_batch_poller/config.json
```

Значение должно совпадать с `Host name` в Zabbix, не с `Visible name`. Также host должен быть `Enabled`, назначен на тот же Zabbix proxy и иметь template `VMWARE Batch vCenter`.

Можно быстро посмотреть, на какие host/key poller пытался отправить данные:

```bash
jq -r '.[] | [.host, .key] | @tsv' /var/lib/zabbix/vmware-batch/vcenter01/last_payload.json | head -30
```

Если `jq` нет:

```bash
python3.12 - <<'PY'
import json
from pathlib import Path
for row in json.loads(Path('/var/lib/zabbix/vmware-batch/vcenter01/last_payload.json').read_text()):
    print(row['host'], row['key'])
PY
```

### `processed: X; failed: Y` после появления filesystem discovery

Если `processed` больше нуля, а `failed` в основном относится к ключам вида `vmware.batch.vm.fs.*[...]`, это обычно означает, что Zabbix ещё не создал item prototypes после LLD. В актуальной версии poller отправляет значения по новым filesystem только со следующего цикла, чтобы не валить sender такими временными ошибками.

### `User session count is limited to 550`

Это ошибка создания vCenter REST session. Она должна попасть в:

```text
vmware.batch.session.error
```

И поднять триггер:

```text
VMWARE Batch: vCenter REST session cannot be created
```

Нужно остановить poller/старые шаблоны, дождаться истечения старых vAPI sessions или сбросить их на стороне vCenter.

### Хосты `[VM]` не создаются

Проверьте item:

```text
vmware.batch.vm.discovery
```

На основном vCenter host он должен получать JSON вида:

```json
{"data":[{"{#VM.ID}":"vm-26048","{#VM.HOST}":"VM_vm-26048","{#VM.VISIBLE_NAME}":"[VM] name"}]}
```

Если JSON есть, но хостов нет, смотрите ошибки LLD в Zabbix UI.
