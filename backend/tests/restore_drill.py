"""Local XAMPP restore rehearsal using the migrated schema and synthetic records only."""

import os
from pathlib import Path
import subprocess
from uuid import uuid4

import pymysql
from backend.app.database import engine


def run():
    tools = Path(os.getenv("XAMPP_MYSQL_BIN", "D:/xampp/mysql/bin"))
    if (
        engine.url.host not in ("127.0.0.1", "localhost")
        or engine.url.database != "replypilot_db"
    ):
        raise RuntimeError("Restore drill requires the local ReplyPilot database.")
    host = "127.0.0.1"
    port = engine.url.port or 3306
    password = os.getenv("MYSQL_ROOT_PASSWORD", "")
    names = ["rp_drill_" + uuid4().hex for _ in range(2)]
    created = []

    def cli(tool, *args, data=None):
        return subprocess.run(
            [
                str(tools / (tool + ".exe")),
                "--no-defaults",
                "-h",
                host,
                "-P",
                str(port),
                "-u",
                "root",
                "--default-character-set=utf8mb4",
                *args,
            ],
            env={"MYSQL_PWD": password, "SystemRoot": os.environ["SystemRoot"]},
            input=data,
            stdout=subprocess.PIPE,
            check=True,
            timeout=60,
        ).stdout

    with pymysql.connect(
        host=host, port=port, user="root", password=password, autocommit=True
    ) as db:
        with db.cursor() as c:
            try:
                schema = cli(
                    "mysqldump",
                    "--no-data",
                    "--skip-triggers",
                    "--skip-add-drop-table",
                    "replypilot_db",
                )
                for name in names:
                    c.execute(
                        f"CREATE DATABASE {name} CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
                    )
                    created.append(name)
                source, target = names
                cli("mysql", source, data=schema)
                payload = "Test reply " + chr(0x0BA4)
                c.execute(
                    f"INSERT INTO {source}.public_enquiries (id,created_at,updated_at,name,email,company,message) VALUES (%s,NOW(),NOW(),'QA','qa@example.org','Demo',%s)",
                    (str(uuid4()), payload),
                )
                dump = cli(
                    "mysqldump", "--single-transaction", "--skip-add-drop-table", source
                )
                cli("mysql", target, data=dump)
                c.execute(f"SELECT message FROM {target}.public_enquiries")
                assert c.fetchone()[0] == payload
                c.execute(
                    "SELECT table_schema,COUNT(*) FROM information_schema.tables WHERE table_schema IN (%s,%s,%s) GROUP BY table_schema",
                    ("replypilot_db", source, target),
                )
                counts = dict(c.fetchall())
                assert counts[source] == counts[target] == counts["replypilot_db"]
                print(
                    "XAMPP schema and synthetic Unicode row restored.",
                    counts[target],
                    "tables",
                )
            finally:
                for name in created:
                    c.execute(f"DROP DATABASE {name}")
                print("Temporary schemas removed:", len(created))


if __name__ == "__main__":
    run()
