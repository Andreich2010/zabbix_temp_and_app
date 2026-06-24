<?php

require_once dirname(__DIR__) . '/src/bootstrap.php';

if (Auth::user()) {
    header('Location: index.php');
    exit;
}

$error = null;
$hasUsers = Auth::hasUsers();

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    if (!Auth::verifyCsrf($_POST['csrf_token'] ?? null)) {
        $error = 'Некорректный CSRF token.';
    } elseif (!$hasUsers) {
        $error = 'Пользователи не созданы. Запустите scripts/create_user.php.';
    } elseif (Auth::login(trim((string) ($_POST['username'] ?? '')), (string) ($_POST['password'] ?? ''))) {
        header('Location: index.php');
        exit;
    } else {
        $error = 'Неверный логин или пароль.';
    }
}
?>
<!doctype html>
<html lang="ru">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Zabbix reports - вход</title>
    <link rel="stylesheet" href="assets/app.css">
</head>
<body>
<main class="login">
    <section class="panel">
        <h1>Zabbix reports</h1>
        <?php if ($error): ?>
            <div class="error"><?= h($error) ?></div>
        <?php endif; ?>
        <?php if (!$hasUsers): ?>
            <div class="error">Пользователи не созданы. Выполните: <br><code>php scripts/create_user.php admin "StrongPassword"</code></div>
        <?php endif; ?>
        <form method="post">
            <input type="hidden" name="csrf_token" value="<?= h(Auth::csrfToken()) ?>">
            <div class="field">
                <label for="username">Логин</label>
                <input id="username" name="username" autocomplete="username" required>
            </div>
            <br>
            <div class="field">
                <label for="password">Пароль</label>
                <input id="password" name="password" type="password" autocomplete="current-password" required>
            </div>
            <br>
            <button class="button-primary" type="submit">Войти</button>
        </form>
    </section>
</main>
</body>
</html>
