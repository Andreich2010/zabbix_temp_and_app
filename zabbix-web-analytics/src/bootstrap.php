<?php

declare(strict_types=1);

session_name('zbx_reports_sid');
session_start();

require_once __DIR__ . '/Auth.php';
require_once __DIR__ . '/ZabbixApi.php';

function h(mixed $value): string
{
    return htmlspecialchars((string) $value, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
}

function app_sources(): array
{
    $configFile = dirname(__DIR__) . DIRECTORY_SEPARATOR . 'config' . DIRECTORY_SEPARATOR . 'zabbix_sources.php';
    if (!is_file($configFile)) {
        throw new RuntimeException('Не найден файл конфигурации Zabbix API: config/zabbix_sources.php');
    }

    $config = require $configFile;
    $sources = $config['sources'] ?? [];
    if (!is_array($sources) || $sources === []) {
        throw new RuntimeException('В config/zabbix_sources.php не задан список sources.');
    }

    return $sources;
}

function selected_source_id(array $sources): string
{
    $requested = (string) ($_GET['source'] ?? array_key_first($sources));
    return array_key_exists($requested, $sources) ? $requested : array_key_first($sources);
}
