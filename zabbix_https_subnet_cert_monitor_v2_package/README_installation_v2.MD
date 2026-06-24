Комплект v2: автосканирование подсети + мониторинг SSL/TLS-сертификатов в Zabbix 7.0.23
================================================================================================

Что изменилось в v2
-------------------

1. Скрипт теперь делает reverse DNS/PTR lookup.
   Было:
     {#CERT.HOSTNAME} = 192.0.2.10
     {#CERT.IP}       = 192.0.2.10

   Стало, если PTR найден:
     {#CERT.HOSTNAME} = server01.example.com
     {#CERT.IP}       = 192.0.2.10

   Поэтому web.certificate.get[] вызывается так:
     web.certificate.get[server01.example.com,443,192.0.2.10]

   То есть:
     hostname/SNI = DNS-имя
     address      = IP-адрес подключения

2. Добавлен отдельный триггер:
     Cert [...]: SSL certificate has expired!!!

   Severity:
     Disaster

3. Триггеры 40/15/5 дней зависят от expired-триггера:
     < 40 days зависит от < 15 days и expired
     < 15 days зависит от < 5 days и expired
     < 5 days  зависит от expired

   Это нужно, чтобы после фактического истечения сертификата не висел набор событий 40/15/5,
   а оставался главный триггер "сертификат истёк".


Файлы
-----

1. zabbix_7_0_https_certificates_auto_discovery_by_subnet_v2.yaml
   Новый YAML-шаблон для импорта.

2. https_subnet_discovery.py
   Новый external script. Имя оставлено тем же, чтобы можно было заменить старый файл.

3. README_installation_v2.txt
   Эта инструкция.


Установка скрипта
-----------------

Скопировать скрипт:

  sudo cp https_subnet_discovery.py /usr/lib/zabbix/externalscripts/https_subnet_discovery.py
  sudo chown zabbix:zabbix /usr/lib/zabbix/externalscripts/https_subnet_discovery.py
  sudo chmod +x /usr/lib/zabbix/externalscripts/https_subnet_discovery.py

Путь ExternalScripts можно проверить так:

  grep -i '^ExternalScripts' /etc/zabbix/zabbix_server.conf

или для proxy:

  grep -i '^ExternalScripts' /etc/zabbix/zabbix_proxy.conf


Проверка скрипта вручную
------------------------

Без PTR:

  sudo -u zabbix /usr/lib/zabbix/externalscripts/https_subnet_discovery.py "192.0.2.0/24" "443" "1" "64" "1024" "0" "0"

С PTR:

  sudo -u zabbix /usr/lib/zabbix/externalscripts/https_subnet_discovery.py "192.0.2.0/24" "443" "1" "64" "1024" "1" "0"

С PTR и forward-проверкой:

  sudo -u zabbix /usr/lib/zabbix/externalscripts/https_subnet_discovery.py "192.0.2.0/24" "443" "1" "64" "1024" "1" "1"


Что значит VERIFY_PTR
---------------------

{$CERT.SCAN.VERIFY_PTR}=0
  Доверяем PTR-записи. Если IP 192.0.2.10 имеет PTR server01.example.com,
  используем server01.example.com как SNI.

{$CERT.SCAN.VERIFY_PTR}=1
  Используем PTR только если server01.example.com обратно резолвится в 192.0.2.10.
  Это безопаснее, но может не сработать в кривой внутренней DNS-зоне.


Импорт шаблона
--------------

В Zabbix:

  Data collection -> Templates -> Import

Файл:

  zabbix_7_0_https_certificates_auto_discovery_by_subnet_v2.yaml

Шаблон называется:

  Template App HTTPS Certificates Auto Discovery by Subnet v2


Создание/настройка хоста
------------------------

Можно создать новый хост:

  Host name: zbx-local-cert-subnet-scanner-v2
  Visible name: LOCAL :: HTTPS Subnet Certificate Scanner v2
  Group: Synthetic monitoring
  Agent interface: 127.0.0.1:10050

И привязать шаблон:

  Template App HTTPS Certificates Auto Discovery by Subnet v2

Или можно отвязать старый шаблон и привязать v2 к текущему хосту.


Макросы на хосте
----------------

Основные:

  {$CERT.SCAN.CIDRS} = 192.0.2.0/24,198.51.100.0/24
  {$CERT.SCAN.PORTS} = 443
  {$CERT.SCAN.USE_PTR} = 1
  {$CERT.SCAN.VERIFY_PTR} = 0

Пороги:

  {$CERT.EXPIRY.WARN_DAYS} = 40
  {$CERT.EXPIRY.AVG_DAYS}  = 15
  {$CERT.EXPIRY.HIGH_DAYS} = 5


Запуск сразу
------------

На хосте:

  Discovery rules -> HTTPS services discovery by subnet -> Execute now


Важное замечание
----------------

PTR помогает только если DNS-зона настроена нормально.

Если сертификат выдан на:
  zabbix.example.com

а PTR у IP:
  server01.example.com

то validation всё равно будет invalid, потому что имя из PTR не совпадает с SAN/CN сертификата.

В таком случае для важных сервисов лучше использовать ручной шаблон, где явно задаём:
  host = zabbix.example.com
  ip   = 192.0.2.10
