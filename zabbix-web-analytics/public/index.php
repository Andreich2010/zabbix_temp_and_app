<?php

require_once dirname(__DIR__) . '/src/bootstrap.php';

Auth::requireLogin();

function interface_type_label(int|string|null $type): string
{
    return match ((int) $type) {
        1 => 'agent',
        2 => 'SNMP',
        3 => 'IPMI',
        4 => 'JMX',
        default => 'unknown',
    };
}

function host_status_label(array $host): string
{
    return (string) ($host['status'] ?? '0') === '1' ? 'Disabled' : 'Enabled';
}

function host_status_class(array $host): string
{
    return (string) ($host['status'] ?? '0') === '1' ? 'status-disabled' : 'status-enabled';
}

function interface_address(array $interface): string
{
    $ip = trim((string) ($interface['ip'] ?? ''));
    $dns = trim((string) ($interface['dns'] ?? ''));
    return $ip !== '' ? $ip : $dns;
}

function interface_label(array $interface): string
{
    $address = interface_address($interface);
    $port = trim((string) ($interface['port'] ?? ''));
    $label = $address;
    if ($port !== '') {
        $label .= ':' . $port;
    }
    $label .= ' (' . interface_type_label($interface['type'] ?? null) . ')';
    return $label;
}

function host_group_names(array $host): array
{
    $groups = $host['groups'] ?? [];
    usort($groups, static fn (array $a, array $b): int => strnatcasecmp((string) ($a['name'] ?? ''), (string) ($b['name'] ?? '')));
    return array_values(array_filter(array_map(static fn (array $group): string => (string) ($group['name'] ?? ''), $groups)));
}

function host_interface_labels(array $host): array
{
    $interfaces = $host['interfaces'] ?? [];
    usort($interfaces, static function (array $a, array $b): int {
        return strnatcasecmp(interface_label($a), interface_label($b));
    });
    return array_values(array_filter(array_map('interface_label', $interfaces)));
}

function host_primary_ip(array $host): string
{
    $interfaces = $host['interfaces'] ?? [];
    usort($interfaces, static function (array $a, array $b): int {
        return ((int) ($b['main'] ?? 0)) <=> ((int) ($a['main'] ?? 0));
    });

    foreach ($interfaces as $interface) {
        $ip = trim((string) ($interface['ip'] ?? ''));
        if ($ip !== '') {
            return $ip;
        }
    }

    return '';
}

function host_has_any_group(array $host, array $groupIds): bool
{
    $selected = array_flip($groupIds);
    foreach ($host['groups'] ?? [] as $group) {
        if (isset($selected[(string) ($group['groupid'] ?? '')])) {
            return true;
        }
    }

    return false;
}

function host_has_any_interface_type(array $host, array $types): bool
{
    $selected = array_flip($types);
    foreach ($host['interfaces'] ?? [] as $interface) {
        if (isset($selected[(string) ($interface['type'] ?? '')])) {
            return true;
        }
    }

    return false;
}

function contains_text(string $haystack, string $needle): bool
{
    if ($needle === '') {
        return true;
    }

    return mb_stripos($haystack, $needle, 0, 'UTF-8') !== false;
}

function normalize_key(string $value): string
{
    return mb_strtolower(trim($value), 'UTF-8');
}

function build_url(array $overrides = []): string
{
    $params = array_merge($_GET, $overrides);
    foreach ($params as $key => $value) {
        if ($value === null || $value === '' || $value === []) {
            unset($params[$key]);
        }
    }

    return '?' . http_build_query($params);
}

function sort_link(string $field, string $label, string $currentSort, string $currentDir): string
{
    $nextDir = $currentSort === $field && $currentDir === 'asc' ? 'desc' : 'asc';
    $mark = $currentSort === $field ? ($currentDir === 'asc' ? ' ▲' : ' ▼') : '';
    return '<a href="' . h(build_url(['sort' => $field, 'dir' => $nextDir])) . '">' . h($label . $mark) . '</a>';
}

$error = null;
$hosts = [];
$filteredHosts = [];
$interfaceOptions = [
    '1' => 'agent',
    '2' => 'SNMP',
    '3' => 'IPMI',
    '4' => 'JMX',
];
$groupOptions = [];
$duplicateHosts = [];
$duplicateIps = [];

try {
    $sources = app_sources();
    $sourceId = selected_source_id($sources);
    $api = new ZabbixApi($sources[$sourceId]);
    $hosts = $api->getHosts();

    $hostNameCounts = [];
    $ipCounts = [];
    foreach ($hosts as $host) {
        $hostKey = normalize_key((string) ($host['host'] ?? ''));
        if ($hostKey !== '') {
            $hostNameCounts[$hostKey] = ($hostNameCounts[$hostKey] ?? 0) + 1;
        }

        $hostIps = [];
        foreach ($host['interfaces'] ?? [] as $interface) {
            $ip = trim((string) ($interface['ip'] ?? ''));
            if ($ip !== '') {
                $hostIps[$ip] = true;
            }

            $type = (string) ($interface['type'] ?? '');
            $typeLabel = interface_type_label($type);
            if ($type !== '' && $typeLabel !== 'unknown') {
                $interfaceOptions[$type] = $typeLabel;
            }
        }

        foreach (array_keys($hostIps) as $ip) {
            $ipCounts[$ip] = ($ipCounts[$ip] ?? 0) + 1;
        }

        foreach ($host['groups'] ?? [] as $group) {
            $groupId = (string) ($group['groupid'] ?? '');
            $groupName = (string) ($group['name'] ?? '');
            if ($groupId !== '' && $groupName !== '') {
                $groupOptions[$groupId] = $groupName;
            }
        }
    }

    foreach ($hostNameCounts as $key => $count) {
        if ($count > 1) {
            $duplicateHosts[$key] = true;
        }
    }
    foreach ($ipCounts as $ip => $count) {
        if ($count > 1) {
            $duplicateIps[$ip] = true;
        }
    }

    natcasesort($groupOptions);

    $hostFilter = trim((string) ($_GET['host'] ?? ''));
    $visibleFilter = trim((string) ($_GET['visible'] ?? ''));
    $selectedInterfaces = array_values(array_filter(array_map('strval', (array) ($_GET['interfaces'] ?? []))));
    $selectedGroups = array_values(array_filter(array_map('strval', (array) ($_GET['groups'] ?? []))));
    $statusFilter = (string) ($_GET['status'] ?? 'all');
    if (!in_array($statusFilter, ['all', 'enabled', 'disabled'], true)) {
        $statusFilter = 'all';
    }
    $onlyDuplicateIp = isset($_GET['dup_ip']) && $_GET['dup_ip'] === '1';
    $onlyDuplicateHost = isset($_GET['dup_host']) && $_GET['dup_host'] === '1';

    $filteredHosts = array_values(array_filter($hosts, static function (array $host) use ($hostFilter, $visibleFilter, $selectedInterfaces, $selectedGroups, $statusFilter, $onlyDuplicateIp, $onlyDuplicateHost, $duplicateIps, $duplicateHosts): bool {
        $hostStatus = (string) ($host['status'] ?? '0') === '1' ? 'disabled' : 'enabled';
        if ($statusFilter !== 'all' && $hostStatus !== $statusFilter) {
            return false;
        }
        if (!contains_text((string) ($host['host'] ?? ''), $hostFilter)) {
            return false;
        }
        if (!contains_text((string) ($host['name'] ?? ''), $visibleFilter)) {
            return false;
        }
        if ($selectedInterfaces !== [] && !host_has_any_interface_type($host, $selectedInterfaces)) {
            return false;
        }
        if ($selectedGroups !== [] && !host_has_any_group($host, $selectedGroups)) {
            return false;
        }
        if ($onlyDuplicateHost && !isset($duplicateHosts[normalize_key((string) ($host['host'] ?? ''))])) {
            return false;
        }
        if ($onlyDuplicateIp) {
            $hasDuplicateIp = false;
            foreach ($host['interfaces'] ?? [] as $interface) {
                $ip = trim((string) ($interface['ip'] ?? ''));
                if ($ip !== '' && isset($duplicateIps[$ip])) {
                    $hasDuplicateIp = true;
                    break;
                }
            }
            if (!$hasDuplicateIp) {
                return false;
            }
        }

        return true;
    }));

    $sort = (string) ($_GET['sort'] ?? 'ip');
    $dir = (string) ($_GET['dir'] ?? 'asc');
    $allowedSorts = ['ip', 'host', 'name', 'interfaces', 'groups'];
    if (!in_array($sort, $allowedSorts, true)) {
        $sort = 'ip';
    }
    if (!in_array($dir, ['asc', 'desc'], true)) {
        $dir = 'asc';
    }

    usort($filteredHosts, static function (array $a, array $b) use ($sort, $dir): int {
        $left = match ($sort) {
            'host' => (string) ($a['host'] ?? ''),
            'name' => (string) ($a['name'] ?? ''),
            'interfaces' => implode(', ', host_interface_labels($a)),
            'groups' => implode(', ', host_group_names($a)),
            default => host_primary_ip($a),
        };
        $right = match ($sort) {
            'host' => (string) ($b['host'] ?? ''),
            'name' => (string) ($b['name'] ?? ''),
            'interfaces' => implode(', ', host_interface_labels($b)),
            'groups' => implode(', ', host_group_names($b)),
            default => host_primary_ip($b),
        };

        $result = strnatcasecmp($left, $right);
        return $dir === 'desc' ? -$result : $result;
    });

    if (isset($_GET['export']) && $_GET['export'] === 'csv') {
        header('Content-Type: text/csv; charset=UTF-8');
        header('Content-Disposition: attachment; filename="zabbix-hosts-' . date('Ymd-His') . '.csv"');
        echo "\xEF\xBB\xBF";
        $out = fopen('php://output', 'w');
        fputcsv($out, ['source', 'status', 'ip', 'host_name', 'visible_name', 'interfaces', 'host_groups', 'duplicate_ip', 'duplicate_host']);

        foreach ($filteredHosts as $host) {
            $hostIps = array_values(array_unique(array_filter(array_map(static fn (array $interface): string => trim((string) ($interface['ip'] ?? '')), $host['interfaces'] ?? []))));
            $hasDuplicateIp = false;
            foreach ($hostIps as $ip) {
                if (isset($duplicateIps[$ip])) {
                    $hasDuplicateIp = true;
                    break;
                }
            }

            fputcsv($out, [
                $sources[$sourceId]['label'] ?? $sourceId,
                host_status_label($host),
                host_primary_ip($host),
                (string) ($host['host'] ?? ''),
                (string) ($host['name'] ?? ''),
                implode('; ', host_interface_labels($host)),
                implode('; ', host_group_names($host)),
                $hasDuplicateIp ? 'yes' : 'no',
                isset($duplicateHosts[normalize_key((string) ($host['host'] ?? ''))]) ? 'yes' : 'no',
            ]);
        }
        fclose($out);
        exit;
    }
} catch (Throwable $e) {
    $sources = $sources ?? [];
    $sourceId = $sourceId ?? (array_key_first($sources) ?: '');
    $sort = (string) ($_GET['sort'] ?? 'ip');
    $dir = (string) ($_GET['dir'] ?? 'asc');
    $hostFilter = trim((string) ($_GET['host'] ?? ''));
    $visibleFilter = trim((string) ($_GET['visible'] ?? ''));
    $selectedInterfaces = array_values(array_filter(array_map('strval', (array) ($_GET['interfaces'] ?? []))));
    $selectedGroups = array_values(array_filter(array_map('strval', (array) ($_GET['groups'] ?? []))));
    $statusFilter = (string) ($_GET['status'] ?? 'all');
    if (!in_array($statusFilter, ['all', 'enabled', 'disabled'], true)) {
        $statusFilter = 'all';
    }
    $onlyDuplicateIp = isset($_GET['dup_ip']) && $_GET['dup_ip'] === '1';
    $onlyDuplicateHost = isset($_GET['dup_host']) && $_GET['dup_host'] === '1';
    $error = $e->getMessage();
}
?>
<!doctype html>
<html lang="ru">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Zabbix reports</title>
    <link rel="stylesheet" href="assets/app.css">
</head>
<body>
<header class="topbar">
    <div class="topbar__brand">Zabbix reports</div>
    <nav class="topbar__nav">
        <a href="index.php">Отчеты по хостам</a>
        <span class="topbar__user"><?= h(Auth::user()['username'] ?? '') ?> · <a href="logout.php">Выход</a></span>
    </nav>
</header>

<main class="page">
    <section class="panel">
        <h1>Отчеты по хостам</h1>
        <form class="toolbar" method="get">
            <input type="hidden" name="sort" value="<?= h($sort) ?>">
            <input type="hidden" name="dir" value="<?= h($dir) ?>">
            <div class="field">
                <label for="source">Источник Zabbix</label>
                <select id="source" name="source">
                    <?php foreach ($sources as $id => $source): ?>
                        <option value="<?= h($id) ?>" <?= $id === $sourceId ? 'selected' : '' ?>><?= h($source['label'] ?? $id) ?></option>
                    <?php endforeach; ?>
                </select>
            </div>

            <div class="field">
                <label for="host">Host name</label>
                <input id="host" name="host" value="<?= h($hostFilter) ?>" placeholder="Текст">
            </div>

            <div class="field">
                <label for="visible">Visible name</label>
                <input id="visible" name="visible" value="<?= h($visibleFilter) ?>" placeholder="Текст">
            </div>

            <div class="field">
                <label for="status">Status</label>
                <select id="status" name="status">
                    <option value="all" <?= $statusFilter === 'all' ? 'selected' : '' ?>>All</option>
                    <option value="enabled" <?= $statusFilter === 'enabled' ? 'selected' : '' ?>>Enabled</option>
                    <option value="disabled" <?= $statusFilter === 'disabled' ? 'selected' : '' ?>>Disabled</option>
                </select>
            </div>

            <div class="field">
                <label for="interfaces">Interface type</label>
                <select id="interfaces" name="interfaces[]" multiple>
                    <?php foreach ($interfaceOptions as $value => $label): ?>
                        <option value="<?= h($value) ?>" <?= in_array((string) $value, $selectedInterfaces, true) ? 'selected' : '' ?>><?= h($label) ?></option>
                    <?php endforeach; ?>
                </select>
            </div>

            <div class="field">
                <label for="groups">Host groups</label>
                <select id="groups" name="groups[]" multiple>
                    <?php foreach ($groupOptions as $id => $name): ?>
                        <option value="<?= h($id) ?>" <?= in_array((string) $id, $selectedGroups, true) ? 'selected' : '' ?>><?= h($name) ?></option>
                    <?php endforeach; ?>
                </select>
            </div>

            <div class="field">
                <label>Действия</label>
                <div class="actions">
                    <button class="button-primary" type="submit">Показать</button>
                    <a class="button" href="index.php?source=<?= h($sourceId) ?>">Сброс</a>
                    <a class="button" href="<?= h(build_url(['export' => 'csv'])) ?>">CSV</a>
                </div>
                <div class="checks">
                    <label class="check"><input type="checkbox" name="dup_ip" value="1" <?= $onlyDuplicateIp ? 'checked' : '' ?>> Только повторы IP</label>
                    <label class="check"><input type="checkbox" name="dup_host" value="1" <?= $onlyDuplicateHost ? 'checked' : '' ?>> Только повторы host name</label>
                </div>
            </div>
        </form>
    </section>

    <?php if ($error): ?>
        <div class="error"><?= h($error) ?></div>
    <?php else: ?>
        <section class="panel summary">
            <span>Всего хостов: <?= count($hosts) ?></span>
            <span>В отчете: <?= count($filteredHosts) ?></span>
            <span>Status: <?= h(ucfirst($statusFilter)) ?></span>
            <span>Повторяющихся host name: <?= count($duplicateHosts) ?></span>
            <span>Повторяющихся IP: <?= count($duplicateIps) ?></span>
        </section>

        <div class="table-wrap">
            <table>
                <thead>
                <tr>
                    <th><?= sort_link('ip', 'IP', $sort, $dir) ?></th>
                    <th>Status</th>
                    <th><?= sort_link('host', 'Host name', $sort, $dir) ?></th>
                    <th><?= sort_link('name', 'Visible name', $sort, $dir) ?></th>
                    <th><?= sort_link('interfaces', 'Interfaces', $sort, $dir) ?></th>
                    <th><?= sort_link('groups', 'Host groups', $sort, $dir) ?></th>
                </tr>
                </thead>
                <tbody>
                <?php foreach ($filteredHosts as $host): ?>
                    <?php
                    $hostKey = normalize_key((string) ($host['host'] ?? ''));
                    $hostIps = array_values(array_unique(array_filter(array_map(static fn (array $interface): string => trim((string) ($interface['ip'] ?? '')), $host['interfaces'] ?? []))));
                    ?>
                    <tr>
                        <td>
                            <?php foreach ($hostIps as $ip): ?>
                                <span class="badge <?= isset($duplicateIps[$ip]) ? 'duplicate' : '' ?>"><?= h($ip) ?></span>
                            <?php endforeach; ?>
                            <?php if ($hostIps === []): ?><span class="muted">нет IP</span><?php endif; ?>
                        </td>
                        <td><span class="badge <?= h(host_status_class($host)) ?>"><?= h(host_status_label($host)) ?></span></td>
                        <td>
                            <span class="<?= isset($duplicateHosts[$hostKey]) ? 'duplicate badge' : '' ?>"><?= h($host['host'] ?? '') ?></span>
                        </td>
                        <td><?= h($host['name'] ?? '') ?></td>
                        <td>
                            <?php foreach (host_interface_labels($host) as $label): ?>
                                <span class="badge"><?= h($label) ?></span>
                            <?php endforeach; ?>
                        </td>
                        <td>
                            <?php foreach (host_group_names($host) as $groupName): ?>
                                <span class="badge"><?= h($groupName) ?></span>
                            <?php endforeach; ?>
                        </td>
                    </tr>
                <?php endforeach; ?>
                <?php if ($filteredHosts === []): ?>
                    <tr><td colspan="6" class="muted">Нет данных по выбранным условиям.</td></tr>
                <?php endif; ?>
                </tbody>
            </table>
        </div>
    <?php endif; ?>
</main>
</body>
</html>
