"""Generate private import SQL for a fresh VDMS D1 database. Never writes to source."""

import sqlite3, sys, base64, uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def migrate(path, dest):
    src = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    src.row_factory = sqlite3.Row
    check = sqlite3.connect(":memory:")
    check.executescript(
        (ROOT / "schema.sql").read_text() + (ROOT / "uploads.sql").read_text()
    )
    if not src.execute(
        "SELECT 1 FROM members WHERE id='admin' AND role='admin' AND status='Active'"
    ).fetchone():
        raise ValueError("Expected V12 with active admin")
    tables = {
        r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }

    def lines(table, values):
        cols = list(values)
        args = []
        for v in values.values():
            if isinstance(v, str):
                if "\x00" in v:
                    raise ValueError("Embedded NUL in " + table)
                args.append("'"+v.replace("'","''").replace("\n","'||char(10)||'").replace("\r","'||char(13)||'")+"'")
            elif v is None:
                args.append("NULL")
            elif isinstance(v, (int, float)):
                args.append(str(v))
            else:
                raise ValueError("Unexpected binary in " + table)
        yield "INSERT " + (
            "OR REPLACE " if table == "settings" else ""
        ) + "INTO " + table + "(" + ",".join(cols) + ") VALUES(" + ",".join(args) + ");"

    def emit(sql):
        if len(sql.encode()) > 95000:
            raise ValueError("Long SQL statement. Review source data.")
        check.execute(sql)
        output.write(sql + "\n")

    with open(dest, "x", encoding="utf8") as output:
        for (table,) in check.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ):
            if table in ("logins", "upload_parts") or table not in tables:
                continue
            allowed = [r[1] for r in check.execute("PRAGMA table_info(" + table + ")")]
            count = 0
            for row in src.execute("SELECT * FROM " + table):
                d = {k: row[k] for k in allowed if k in row.keys()}
                if table == "notifications" and d.get("delivery") == "Pending":
                    d["delivery"] = "Archived on import"
                if table in ("profile_photos", "attachments"):
                    key = "photo" if table == "profile_photos" else "data"
                    raw = bytes(d[key])
                    if table == "attachments":
                        owner = src.execute(
                            "SELECT member FROM work WHERE id=?", (d["work"],)
                        ).fetchone()[0]
                        ticket = str(uuid.uuid4())
                        d[key] = "parts:" + ticket
                        for part, i in enumerate(range(0, max(1, len(raw)), 60000)):
                            chunk = raw[i : i + 60000]
                            for q in lines(
                                "upload_parts",
                                dict(
                                    owner=owner,
                                    ticket=ticket,
                                    part=part,
                                    payload=base64.b64encode(chunk).decode(),
                                    bytes=len(chunk),
                                    created=4102444800,
                                ),
                            ):
                                emit(q)
                    else:
                        encoded = base64.b64encode(raw).decode()
                        if len(encoded) > 1900000:
                            raise ValueError("Photo too large for import")
                        d[key] = ""
                for q in lines(table, d):
                    emit(q)
                if table == "profile_photos":
                    for i in range(0, len(encoded), 80000):
                        emit(
                            "UPDATE profile_photos SET photo=photo||'"
                            + encoded[i : i + 80000]
                            + "' WHERE member=CAST(X'"+d['member'].encode().hex()+"' AS TEXT);"
                        )
                count += 1
            print(table, count)
    src.close()
    check.close()


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("py tools/migrate.py BACKUP.db PRIVATE.sql")
    migrate(*sys.argv[1:])
