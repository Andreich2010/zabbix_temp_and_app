<?php

final class ZabbixApi
{
    private string $apiUrl;
    private array $config;
    private ?string $auth = null;
    private string $authMode = 'header';
    private int $requestId = 1;

    public function __construct(array $config)
    {
        $this->config = $config;
        $this->apiUrl = rtrim((string) ($config['api_url'] ?? ''), '/');

        if ($this->apiUrl === '') {
            throw new RuntimeException('Для источника Zabbix не задан api_url.');
        }

        $authMode = (string) ($config['auth_mode'] ?? 'header');
        $this->authMode = in_array($authMode, ['header', 'property'], true) ? $authMode : 'header';

        if (!empty($config['api_token'])) {
            $this->auth = (string) $config['api_token'];
        }
    }

    public function getHosts(): array
    {
        return $this->call('host.get', [
            'output' => ['hostid', 'host', 'name', 'status'],
            'selectInterfaces' => ['interfaceid', 'ip', 'dns', 'port', 'type', 'main', 'useip'],
            'selectGroups' => ['groupid', 'name'],
            'preservekeys' => false,
        ]);
    }

    private function ensureAuth(): void
    {
        if ($this->auth !== null) {
            return;
        }

        $username = (string) ($this->config['username'] ?? '');
        $password = (string) ($this->config['password'] ?? '');

        if ($username === '' || $password === '') {
            throw new RuntimeException('Для источника Zabbix задайте api_token или username/password.');
        }

        $this->auth = $this->rawCall('user.login', [
            'username' => $username,
            'password' => $password,
        ], false);
    }

    private function call(string $method, array $params): mixed
    {
        $this->ensureAuth();
        return $this->rawCall($method, $params, true);
    }

    private function rawCall(string $method, array $params, bool $withAuth): mixed
    {
        $payload = [
            'jsonrpc' => '2.0',
            'method' => $method,
            'params' => $params,
            'id' => $this->requestId++,
        ];

        if ($withAuth && $this->authMode === 'property') {
            $payload['auth'] = $this->auth;
        }

        $response = $this->postJson($payload, $withAuth && $this->authMode === 'header');
        if (isset($response['error'])) {
            $message = $response['error']['message'] ?? 'Zabbix API error';
            $data = $response['error']['data'] ?? '';
            throw new RuntimeException(trim($message . ': ' . $data));
        }

        if (!array_key_exists('result', $response)) {
            throw new RuntimeException('Zabbix API вернул ответ без result.');
        }

        return $response['result'];
    }

    private function postJson(array $payload, bool $withAuthorizationHeader): array
    {
        if (!function_exists('curl_init')) {
            throw new RuntimeException('PHP extension curl не установлен.');
        }

        $headers = ['Content-Type: application/json-rpc'];
        if ($withAuthorizationHeader) {
            $headers[] = 'Authorization: Bearer ' . $this->auth;
        }

        $ch = curl_init($this->apiUrl);
        curl_setopt_array($ch, [
            CURLOPT_POST => true,
            CURLOPT_RETURNTRANSFER => true,
            CURLOPT_HTTPHEADER => $headers,
            CURLOPT_POSTFIELDS => json_encode($payload, JSON_UNESCAPED_UNICODE),
            CURLOPT_CONNECTTIMEOUT => (int) ($this->config['timeout'] ?? 20),
            CURLOPT_TIMEOUT => (int) ($this->config['timeout'] ?? 20),
            CURLOPT_SSL_VERIFYPEER => (bool) ($this->config['verify_ssl'] ?? true),
            CURLOPT_SSL_VERIFYHOST => (bool) ($this->config['verify_ssl'] ?? true) ? 2 : 0,
        ]);

        $body = curl_exec($ch);
        if ($body === false) {
            $error = curl_error($ch);
            curl_close($ch);
            throw new RuntimeException('Ошибка подключения к Zabbix API: ' . $error);
        }

        $status = (int) curl_getinfo($ch, CURLINFO_RESPONSE_CODE);
        curl_close($ch);

        if ($status < 200 || $status >= 300) {
            throw new RuntimeException('Zabbix API HTTP status: ' . $status);
        }

        $decoded = json_decode($body, true);
        if (!is_array($decoded)) {
            throw new RuntimeException('Zabbix API вернул некорректный JSON.');
        }

        return $decoded;
    }
}
