from getpass import getpass
from werkzeug.security import generate_password_hash, check_password_hash
from app import app, get_db

username = input("Логін: ").strip()
password = getpass("Пароль: ")
confirmation = getpass("Повторіть пароль: ")
if not username or not password or password != confirmation:
    raise ValueError("Перевірте логін і підтвердження пароля")

password_hash = generate_password_hash(password, method="scrypt")
assert check_password_hash(password_hash, password)
with app.app_context():
    db = get_db()
    try:
        db.execute(
            "INSERT INTO users (username, password_hash) VALUES (?, ?)",
            (username, password_hash),
        )
        db.commit()
    except Exception:
        db.rollback()
        raise