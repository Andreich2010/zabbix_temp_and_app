<?php

declare(strict_types=1);

if (PHP_SAPI !== 'cli') {
    fwrite(STDERR, "Run from CLI only.\n");
    exit(1);
}

require_once dirname(__DIR__) . '/src/bootstrap.php';

$username = trim((string) ($argv[1] ?? ''));
$password = (string) ($argv[2] ?? '');

if ($username === '' || $password === '') {
    fwrite(STDERR, "Usage: php scripts/create_user.php <username> <password>\n");
    exit(1);
}

$hash = password_hash($password, PASSWORD_DEFAULT);
$pdo = Auth::db();
$stmt = $pdo->prepare(
    'INSERT INTO users (username, password_hash)
     VALUES (:username, :password_hash)
     ON CONFLICT(username) DO UPDATE SET password_hash = excluded.password_hash'
);
$stmt->execute([
    'username' => $username,
    'password_hash' => $hash,
]);

echo "User '{$username}' saved.\n";
