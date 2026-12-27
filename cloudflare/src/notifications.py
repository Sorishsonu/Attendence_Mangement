import json


async def notify(c, recipients, title, body, now):
    if recipients:
        await c.execute(
            "INSERT INTO notifications(member,title,body,stamp) SELECT id,?,?,? FROM members WHERE status='Active' AND id IN (SELECT value FROM json_each(?))",
            (title, body, now().isoformat(), json.dumps(list(set(recipients)))),
        )


async def audience(c, role="all"):
    return [
        r[0]
        for r in await c.execute(
            "SELECT id FROM members WHERE status='Active' AND role!='admin' AND (?='all' OR role=?)",
            (role, role),
        )
    ]


async def render(c, u, panel, field, form, e):
    b = ""
    if u["role"] == "admin":
        b = panel(
            "Send announcement",
            form(
                "notify_send",
                '<label>Recipients<select name="audience"><option value="all">All members</option><option value="co-lead">Co-Lead</option><option value="junior">Junior Engineer</option><option value="trainee">Trainee Engineer</option></select></label>'
                + field("Individual member ID (optional)", "recipient")
                + field("Subject", "title", extra='required maxlength="150"')
                + '<label>Message<textarea name="body" required maxlength="4000"></textarea></label><button>Send notification</button>',
            ),
        )
        b += panel(
            "Recent email delivery history",
            "".join(
                (
                    f"<p>{e(r[0])} · {e(r[1])} · {e(r[2])}</p>"
                    for r in await c.execute(
                        "SELECT member,title,delivery FROM notifications ORDER BY id DESC LIMIT 100"
                    )
                )
            ),
        )
    b += panel(
        "Your notifications",
        form("notify_read", "<button>Mark all as read</button>")
        + (
            "".join(
                (
                    f"""<article><h3>{e(r['title'])}</h3><p>{e(r['stamp'])} · {('Read' if r['seen'] else 'Unread')}</p><p style="white-space:pre-wrap">{e(r['body'])}</p></article><hr>"""
                    for r in await c.execute(
                        "SELECT * FROM notifications WHERE member=? ORDER BY id DESC LIMIT 200",
                        (u["id"],),
                    )
                )
            )
            or "<p>No notifications.</p>"
        ),
    )
    return b


async def action(c, u, a, g, now):
    if a == "notify_read":
        await c.execute("UPDATE notifications SET seen=1 WHERE member=?", (u["id"],))
        return "Marked as read"
    if a != "notify_send" or u["role"] != "admin":
        return "Permission denied"
    title = g("title").strip()
    body = g("body").strip()
    role = g("audience")
    member = g("recipient").strip()
    if (
        not title
        or not body
        or len(title) > 150
        or (len(body) > 4000)
        or (role not in ("all", "co-lead", "junior", "trainee"))
    ):
        return "Invalid announcement"
    recipients = [member] if member else await audience(c, role)
    await notify(c, recipients, title, body, now)
    return "Notification saved; email queued if configured"
