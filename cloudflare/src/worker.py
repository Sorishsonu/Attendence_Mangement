from workers import WorkerEntrypoint, Response, fetch
from urllib.parse import urlsplit
from backend import Database
from app import H, now
import json, asyncio, base64, re
import phone_push
from urllib.parse import parse_qs


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        url = urlsplit(request.url)
        h = H()
        h.registration = (
            url.hostname in ("localhost", "127.0.0.1")
            or getattr(self.env, "ALLOW_REGISTRATION", "") == "yes"
        )
        h.c = Database(self.env.DB)
        h.path = url.path + ("?" + url.query if url.query else "")
        h.headers = {"Cookie": request.headers.get("cookie") or ""}
        h.secure = url.scheme == "https"
        if url.path in ("/push/key", "/push/subscribe", "/push/disable"):
            return await phone_push.api(h, request, self.env, url.path)
        if request.method == "GET":
            return await h.do_GET()
        if request.method != "POST" or url.path not in ("/", "/parts"):
            return h.send("Unsupported request", 405)
        if request.headers.get("origin") != f"{url.scheme}://{url.netloc}":
            return h.send("Forbidden", 403)
        if int(request.headers.get("content-length") or 0) > 3500000:
            return h.send("Too large", 413)
        if url.path == "/parts":
            user = await h.user(h.c)
            if not user or user["role"] == "admin":
                return h.send("Forbidden", 403)
            q = parse_qs(url.query)
            ticket = q.get("ticket", [""])[0]
            part = q.get("part", [""])[0]
            if not re.fullmatch("[0-9a-f-]{36}", ticket) or not re.fullmatch(
                "[0-9]{1,2}", part
            ):
                return h.send("Invalid", 400)
            raw = await request.bytes()
            if len(raw) > 768 * 1024:
                return h.send("Too large", 413)
            await h.c.execute(
                "INSERT INTO upload_parts VALUES(?,?,?,?,?,?)",
                (
                    user["id"],
                    ticket,
                    int(part),
                    base64.b64encode(raw).decode(),
                    len(raw),
                    int(now().timestamp()),
                ),
            )
            return h.send("OK")
        h.body = await request.text()
        if len(h.body) > 3500000:
            return h.send("Too large", 413)
        action = parse_qs(h.body).get("action", [""])[0]
        if action in ("logout", "login"):
            await phone_push.revoke(h.c, h.headers)
        return await h.do_POST()

    async def scheduled(self, controller, *args):
        c = Database(self.env.DB)
        await c.execute("DELETE FROM logins WHERE expires<=?", (now().timestamp(),))
        await c.execute(
            "DELETE FROM upload_parts WHERE created<? AND NOT EXISTS(SELECT 1 FROM attachments WHERE data='parts:'||upload_parts.ticket)",
            (int(now().timestamp()) - 86400,),
        )
        try:
            await phone_push.deliver(c, self.env)
        except Exception:
            print("VDMS push scheduler failed; check migration and configuration")
        key = getattr(self.env, "RESEND_API_KEY", None)
        sender = getattr(self.env, "EMAIL_FROM", None)
        if not key or not sender:
            return
        for r in await c.execute(
            "SELECT n.*,m.email,m.status FROM notifications n LEFT JOIN members m ON m.id=n.member WHERE n.delivery='Pending' ORDER BY n.id LIMIT 10"
        ):
            state = "Skipped: no active email"
            if r["status"] == "Active" and "@" in (r["email"] or ""):
                try:
                    res = await fetch(
                        "https://api.resend.com/emails",
                        method="POST",
                        headers={
                            "Authorization": "Bearer " + key,
                            "Content-Type": "application/json",
                            "Idempotency-Key": "vdms-notification-" + str(r["id"]),
                        },
                        body=json.dumps(
                            {
                                "from": sender,
                                "to": [r["email"]],
                                "subject": r["title"],
                                "text": r["body"]
                                + "\n\n"
                                + (getattr(self.env, "PUBLIC_ORIGIN", "") or ""),
                            }
                        ),
                    )
                    if res.status == 429 or res.status >= 500:
                        break
                    state = (
                        "Accepted by email provider"
                        if res.ok
                        else "Failed: check provider configuration"
                    )
                except Exception:
                    break
                await asyncio.sleep(1)
            await c.execute(
                "UPDATE notifications SET delivery=? WHERE id=?", (state, r["id"])
            )
