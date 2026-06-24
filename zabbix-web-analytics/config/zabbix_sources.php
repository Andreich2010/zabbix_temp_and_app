<?php

return [
    'sources' => [
        'prod' => [
            'label' => 'Zabbix 1',
            'api_url' => 'https://zabbix.example.com/api_jsonrpc.php',

            // Вариант 1: логин и пароль API-пользователя Zabbix.
            // 'username' => 'api_user',
            // 'password' => 'change-me',

            // Вариант 2: API token. Если задан, username/password не используются.
            'api_token' => 'replace-with-zabbix-api-token',

            // Zabbix 7.0 предпочитает Authorization: Bearer.
            // Если ваш NGINX/FastCGI не передает Authorization в Zabbix frontend,
            // можно временно указать 'auth_mode' => 'property'.
            'auth_mode' => 'header',

            'verify_ssl' => true,
            'timeout' => 20,
        ],
    ],
];
