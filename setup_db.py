"""One-time local setup for a fresh XAMPP database."""

import secrets, os
from pathlib import Path
import pymysql

if Path(".env").exists():
    raise SystemExit("Existing .env preserved")
pw = secrets.token_hex(24)
with pymysql.connect(
    host="127.0.0.1", user="root", password=os.getenv("MYSQL_ROOT_PASSWORD", "")
) as db:
    with db.cursor() as c:
        c.execute(
            "CREATE DATABASE replypilot_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
        )
        c.execute("CREATE USER 'replypilot'@'127.0.0.1' IDENTIFIED BY %s", (pw,))
        c.execute(
            "GRANT SELECT,INSERT,UPDATE,DELETE,CREATE,INDEX,ALTER,REFERENCES ON replypilot_db.* TO 'replypilot'@'127.0.0.1'"
        )
with open(".env", "x") as f:
    f.write(
        Path(".env.example")
        .read_text()
        .replace("CHANGE_ME", pw)
        .replace("SECRET_KEY=", "SECRET_KEY=" + secrets.token_hex(48))
    )
