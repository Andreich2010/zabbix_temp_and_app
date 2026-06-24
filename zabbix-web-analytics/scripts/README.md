# CLI scripts

- `create_user.php` — создает нового локального пользователя web analytics или обновляет его пароль в SQLite через `password_hash()`.

Запускайте скрипт от пользователя, которому разрешена запись в `data/`, например:

```bash
sudo -u www-data php scripts/create_user.php admin 'StrongPassword'
```

