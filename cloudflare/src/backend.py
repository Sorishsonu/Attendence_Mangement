import base64, hashlib
from workers import Response
from pyodide.ffi import to_js


class Conflict(Exception):
    pass


class Row(dict):
    def __getitem__(self, k):
        return tuple(self.values())[k] if isinstance(k, int) else super().__getitem__(k)

    def __iter__(self):
        return iter(self.values())


class Rows(list):
    def fetchone(self):
        return self[0] if self else None

    def fetchall(self):
        return self


class Database:
    def __init__(self, db):
        self.db = db
        self.queue = None

    def start(self):
        self.queue = []

    def cancel(self):
        self.queue = None

    async def flush(self):
        batch = self.queue
        self.cancel()
        if batch:
            await self.db.batch(batch)

    async def execute(self, sql, args=()):
        q = self.db.prepare(sql)
        if args:
            q = q.bind(*args)
        if self.queue is not None and not sql.startswith("SELECT"):
            self.queue.append(q)
            return Rows()
        try:
            r = await q.all()
        except Exception as err:
            if "UNIQUE" in str(err):
                raise Conflict() from err
            raise
        rows = Rows(Row(x) for x in r.results)
        rows.rowcount = r.meta.changes
        rows.lastrowid = r.meta.last_row_id
        return rows

    async def executemany(self, sql, args):
        if args:
            await self.db.batch([self.db.prepare(sql).bind(*a) for a in args])


async def hashpw(p, s):
    return hashlib.pbkdf2_hmac("sha256", p.encode(), s.encode(), 200000).hex()


def decode(value):
    return (
        base64.b64decode(value, validate=True)
        if isinstance(value, str)
        else bytes(value)
    )


async def save_photo(c, member, value):
    raw = decode(value)
    if (
        len(raw) > 1024 * 1024
        or not raw.startswith(b"\xff\xd8\xff")
        or not raw.endswith(b"\xff\xd9")
    ):
        raise ValueError()
    await c.execute(
        "INSERT OR REPLACE INTO profile_photos VALUES(?,?)", (member, value)
    )


class Handler:
    def send(
        self,
        body,
        status=200,
        cookie=None,
        typ="text/html; charset=utf-8",
        download=False,
        filename=None,
        parts=None,
    ):
        headers = {
            "Content-Type": typ,
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "same-origin",
            "Content-Security-Policy": "default-src 'none'; style-src 'self' 'unsafe-inline'; script-src 'self'; worker-src 'self'; connect-src 'self'; manifest-src 'self'; img-src 'self'; form-action 'self'; frame-ancestors 'none'",
        }
        if parts:
            headers["X-Parts"] = str(parts)
        if cookie:
            headers["Set-Cookie"] = cookie
        if download:
            headers["Content-Disposition"] = "attachment; filename=" + (
                "attendance.xlsx" if isinstance(body, bytes) else "attendance.csv"
            )
        if filename:
            headers["Content-Disposition"] = "attachment; filename*=UTF-8''" + filename
        return Response(body, status=status, headers=headers)
