from backend import *
import notifications as nt
from string import Template
import secrets, hmac, csv, io, html
from urllib.parse import parse_qs, urlsplit
from datetime import datetime, timezone, timedelta
from http.cookies import SimpleCookie
from assets import files

IST = timezone(timedelta(hours=5, minutes=30))

# Persistent sign-in: 30 days of inactivity, renewed at most once per day.
SESSION_SECONDS = 30 * 24 * 60 * 60
SESSION_RENEW_SECONDS = 24 * 60 * 60


def now():
    return datetime.now(IST)


async def add(c, u, n, p, role):
    s = secrets.token_hex(16)
    await c.execute(
        "INSERT INTO members(id,name,salt,pw,role) VALUES(?,?,?,?,?)",
        (u, n, s, await hashpw(p, s), role),
    )


def photofield():
    return '<label>Profile photo (optional)<input class="profile-file" type="file" accept="image/jpeg,image/png,image/webp"></label><input type="hidden" name="photo">'


def designation(r):
    return {
        "admin": "VD Lead / Admin",
        "co-lead": "Co-Lead",
        "junior": "Junior Engineer",
        "trainee": "Trainee Engineer",
    }.get(r, r)


def esc(x):
    return html.escape(str("" if x is None else x), quote=True)


def duration(r):
    return (
        round(
            (
                datetime.fromisoformat(r["outside"])
                - datetime.fromisoformat(r["inside"])
            ).total_seconds()
            / 60,
            2,
        )
        if r["outside"]
        else ""
    )


def form(action, body):
    return f'<form method="post"><input type="hidden" name="action" value="{action}">{body}</form>'


class H(Handler):

    def session_cookie(self, token="", max_age=SESSION_SECONDS):
        return (
            f"vd={token}; Max-Age={max_age}; HttpOnly; SameSite=Strict; Path=/"
            + ("; Secure" if self.secure else "")
        )

    async def user(self, c):
        self.session_token = None
        self.session_expires = 0
        k = SimpleCookie()
        k.load(self.headers.get("Cookie", ""))
        t = k.get("vd")
        if not t:
            return None
        member = (
            await c.execute(
                "SELECT members.*,logins.expires AS vd_session_expires FROM members JOIN logins ON members.id=logins.member WHERE token=? AND expires>? AND members.status='Active'",
                (t.value, now().timestamp()),
            )
        ).fetchone()
        if member:
            self.session_token = t.value
            self.session_expires = member.pop("vd_session_expires")
        return member

    async def renew_session(self, c, u):
        # Only authenticated page visits refresh login. Background push never does.
        token = getattr(self, "session_token", None)
        stamp = now().timestamp()
        if not token or self.session_expires <= stamp:
            return None
        if self.session_expires >= stamp + SESSION_SECONDS - SESSION_RENEW_SECONDS:
            return None
        # Never recreate a revoked, expired, or suspended member's login.
        renewed = await c.execute(
            "UPDATE logins SET expires=? WHERE token=? AND member=? AND expires>? AND expires<? AND EXISTS(SELECT 1 FROM members WHERE id=? AND status='Active')",
            (stamp + SESSION_SECONDS, token, u["id"], stamp,
             stamp + SESSION_SECONDS - SESSION_RENEW_SECONDS, u["id"]),
        )
        if renewed.rowcount:
            return self.session_cookie(token)
        return None

    async def page(self, c, u, msg="", cookie=None):
        tab = parse_qs(urlsplit(self.path).query).get("tab", ["dashboard"])[0]

        def panel(title, content):
            return f"<section><h2>{title}</h2>{content}</section>"

        def table(headers, rows):
            return (
                '<div class="scroll"><table><thead><tr>'
                + "".join(("<th>" + esc(x) + "</th>" for x in headers))
                + "</tr></thead><tbody>"
                + "".join(
                    (
                        "<tr>"
                        + "".join(("<td>" + esc(x) + "</td>" for x in row))
                        + "</tr>"
                        for row in rows
                    )
                )
                + "</tbody></table></div>"
            )

        def field(label, name, typ="text", extra=""):
            return f'<label>{label}<input name="{name}" type="{typ}" {extra}></label>'

        memberfields = (
            field("Member ID", "id", extra="required")
            + field("Full name", "name", extra="required")
            + field("USN", "usn", extra="required")
            + '<label>Year<select name="year"><option>1</option><option>2</option><option>3</option><option>4</option></select></label>'
            + field("Password", "pw", "password", 'minlength="8" required')
        )
        nav = ""
        b = ""
        if not u:
            nav = '<a href="/?tab=dashboard">Sign in</a><a href="/?tab=register">Register</a><a href="/?tab=forgot">Forgot password?</a>'
            if not self.registration:
                nav = nav.replace('<a href="/?tab=register">Register</a>', "")
            if tab == "forgot":
                b = panel(
                    "Forgot password",
                    "<p>Members: submit your ID and contact the administrator in person to verify your identity.</p>"
                    + form(
                        "forgot",
                        field("Member ID", "id", extra="required")
                        + "<button>Request password reset</button>",
                    )
                    + '<p>Administrator: use the offline recovery tool in the deployment guide.</p><a href="/">Back to sign in</a>',
                )
            elif tab == "register" and self.registration:
                b = panel(
                    "Create member account",
                    form(
                        "register",
                        memberfields
                        + "".join(
                            (
                                field(k.title(), k)
                                for k in ("department", "semester", "phone", "email")
                            )
                        )
                        + photofield()
                        + "<p>Photo is used only for your profile.</p><button>Register as Trainee Engineer</button>",
                    )
                    + '<a href="/">Already registered? Sign in</a>',
                )
            else:
                b = panel(
                    "Sign in",
                    form(
                        "login",
                        field("Member ID", "id", extra="required")
                        + field("Password", "pw", "password", "required")
                        + "<button>Sign in</button>",
                    )
                    + '<p>New member? <a href="/?tab=register">Create an account</a></p><p><a href="/?tab=forgot">Forgot password?</a></p><small>Administrator ID: admin. Set or reset your password with the private setup tool.</small>',
                )
        else:
            admin = u["role"] == "admin"
            tabs = [
                ("dashboard", "Dashboard"),
                ("punch", "Training punch"),
                ("meetingpunch", "Meeting punch"),
                ("attendance", "Attendance history"),
                ("account", "My account"),
                ("statistics", "Member statistics"),
            ] + (
                [
                    ("members", "Members"),
                    ("sessions", "Sessions"),
                    ("reports", "Reports"),
                    ("audit", "Activity logs"),
                ]
                if admin
                else []
            )
            tabs += [
                (
                    "notifications",
                    "Notifications ("
                    + str(
                        (
                            await c.execute(
                                "SELECT count(*) FROM notifications WHERE member=? AND seen=0",
                                (u["id"],),
                            )
                        ).fetchone()[0]
                    )
                    + ")",
                ),
                ("profile", "Personnel profile"),
                ("meetings", "Meetings"),
                ("work", "Work Done"),
            ] + (
                [("directory", "Member directory")]
                if admin or u["role"] == "co-lead"
                else []
            )
            nav = "".join(
                (
                    f"""<a href="/?tab={k}" class="{('active' if tab == k else '')}">{v}</a>"""
                    for k, v in tabs
                )
            ) + form("logout", '<button class="secondary">Sign out</button>')
            day = now().date().isoformat()
            sn = (
                await c.execute("SELECT v FROM settings WHERE k='session'")
            ).fetchone()[0]
            sess = (
                await c.execute(
                    "SELECT * FROM sessions WHERE day=? AND session=?", (day, sn)
                )
            ).fetchone()
            from modules import render

            extra = await render(
                c,
                u,
                tab,
                parse_qs(urlsplit(self.path).query),
                panel,
                table,
                field,
                form,
                esc,
                now,
                designation,
            )
            if tab == "notifications":
                b = panel("Phone notifications", '<p>Receive a private, generic alert when VDMS has a new update.</p><button type="button" id="push-enable">Enable phone notifications</button> <button type="button" id="push-disable">Disable phone notifications</button><p id="push-status" role="status"></p>') + await nt.render(c, u, panel, field, form, esc)
            elif extra is not None:
                b = extra
            elif tab == "statistics":
                people = (
                    await c.execute(
                        "SELECT * FROM members WHERE role!='admin'"
                        + ("" if admin or u["role"] == "co-lead" else " AND id=?"),
                        () if admin or u["role"] == "co-lead" else (u["id"],),
                    )
                ).fetchall()
                rows = []
                for m in people:
                    total = qualified = absent = late = 0
                    for x in await c.execute(
                        "SELECT s.*,p.inside,p.outside FROM roster r JOIN sessions s ON s.day=r.day AND s.session=r.session LEFT JOIN punches p ON p.day=r.day AND p.session=r.session AND p.member=r.member WHERE r.member=?",
                        (m["id"],),
                    ):
                        st = datetime.fromisoformat(
                            x["day"] + "T" + x["start"]
                        ).replace(tzinfo=IST)
                        en = datetime.fromisoformat(x["day"] + "T" + x["end"]).replace(
                            tzinfo=IST
                        )
                        if now() < en:
                            continue
                        total += 1
                        if not x["inside"]:
                            absent += 1
                            continue
                        i = datetime.fromisoformat(x["inside"])
                        late += (i - st).total_seconds() > 300
                        if (
                            x["outside"]
                            and max(
                                0,
                                (
                                    min(datetime.fromisoformat(x["outside"]), en)
                                    - max(i, st)
                                ).total_seconds(),
                            )
                            >= 0.75 * (en - st).total_seconds()
                        ):
                            qualified += 1
                    rows.append(
                        (
                            m["id"],
                            m["name"],
                            designation(m["role"]),
                            total,
                            qualified,
                            absent,
                            late,
                            f"{100 * qualified / total:.1f}%" if total else "N/A",
                        )
                    )
                b = panel(
                    "Member statistics",
                    table(
                        [
                            "ID",
                            "Name",
                            "Designation",
                            "Ended sessions",
                            "Qualified",
                            "Absent",
                            "Late arrivals",
                            "Attendance",
                        ],
                        rows,
                    ),
                )
            elif tab == "members" and admin:
                b = (
                    panel(
                        "Add member",
                        form(
                            "add",
                            memberfields
                            + '<label>Role<select name="role"><option value="trainee">Trainee Engineer</option><option value="junior">Junior Engineer</option><option value="co-lead">Co-Lead</option></select></label><button>Add member</button>',
                        ),
                    )
                    + panel(
                        "Member directory",
                        table(
                            ["ID", "Name", "USN", "Year", "Role"],
                            [
                                (*tuple(r)[:4], designation(r["role"]))
                                for r in await c.execute(
                                    "SELECT id,name,usn,year,role FROM members WHERE role!='admin' ORDER BY id"
                                )
                            ],
                        ),
                    )
                    + panel(
                        "Official editing",
                        '<a href="/?tab=directory">Open member directory to edit official records</a>',
                    )
                )
                b += panel(
                    "Password reset requests",
                    table(
                        ["Member ID", "Name", "Requested (IST)"],
                        [
                            tuple(r)
                            for r in await c.execute(
                                "SELECT m.id,m.name,r.requested FROM reset_requests r JOIN members m ON m.id=r.member ORDER BY r.requested DESC"
                            )
                        ],
                    )
                    + "<p>Verify the member identity in person before resetting. Share the temporary password privately.</p>"
                    + form(
                        "reset_member",
                        field("Member ID", "id", extra="required")
                        + field(
                            "Temporary password",
                            "pw",
                            "password",
                            'minlength="8" required',
                        )
                        + field(
                            "Confirm temporary password",
                            "confirm",
                            "password",
                            "required",
                        )
                        + "<button>Reset member password</button>",
                    ),
                )
            elif tab == "sessions" and admin:
                b = panel(
                    "Configure training session",
                    form(
                        "session",
                        field(
                            "Session number (1–250)",
                            "number",
                            "number",
                            'min="1" max="250" required',
                        )
                        + field("Date (blank = today)", "session_day", "date")
                        + field("Scheduled start", "start", "time", "required")
                        + field("Scheduled end", "end", "time", "required")
                        + field("Topic", "topic")
                        + field("Instructor", "instructor")
                        + "<fieldset><legend>Assigned members (uncheck members who should not attend)</legend>"
                        + "".join(
                            (
                                f"""<label><input type="checkbox" name="assigned" value="{esc(m['id'])}" checked> {esc(m['name'])} ({esc(m['id'])})</label>"""
                                for m in await c.execute(
                                    "SELECT id,name FROM members WHERE role!='admin' AND status='Active' ORDER BY name"
                                )
                            )
                        )
                        + "</fieldset><button>Save session (adds selected members)</button>",
                    ),
                ) + panel(
                    "Session register",
                    table(
                        [
                            "Date",
                            "Session",
                            "Start",
                            "End",
                            "Topic",
                            "Instructor",
                            "Assigned members",
                        ],
                        [
                            tuple(r)
                            for r in await c.execute(
                                "SELECT s.day,s.session,s.start,s.end,s.topic,s.instructor,(SELECT count(*) FROM roster r WHERE r.day=s.day AND r.session=s.session) FROM sessions s ORDER BY s.day DESC,s.session DESC"
                            )
                        ],
                    ),
                )
            elif tab == "reports" and admin:
                b = panel(
                    "Export printable Excel report",
                    '<p>Includes attendance register, summary, sessions and member database.</p><form method="get" action="/excel">'
                    + field("From date", "from", "date")
                    + field("To date", "to", "date")
                    + '<label>Role<select name="role"><option value="all">All members</option><option value="junior">Junior Engineer</option><option value="co-lead">Co-Lead</option><option value="trainee">Trainee Engineer</option></select></label><button>Download Excel (.xlsx)</button></form>',
                )
            elif tab == "account":
                b = panel(
                    "Personal information",
                    table(
                        ["Field", "Value"],
                        [
                            (k.replace("_", " ").title(), u[k])
                            for k in (
                                "id",
                                "name",
                                "usn",
                                "year",
                                "department",
                                "semester",
                                "phone",
                                "email",
                                "joined",
                            )
                        ],
                    )
                    + form(
                        "v12_request",
                        field(
                            "Request official information correction",
                            "request",
                            extra="required",
                        )
                        + "<button>Submit request</button>",
                    ),
                ) + panel(
                    "My account",
                    f"<p>{esc(u['name'])} · {esc(u['id'])} · {esc(designation(u['role']))}</p>"
                    + form(
                        "password",
                        field("Current password", "old", "password", "required")
                        + field(
                            "New password", "pw", "password", 'minlength="8" required'
                        )
                        + "<button>Change password</button>",
                    ),
                )
                b += panel(
                    "Profile photograph",
                    (
                        '<img class="avatar" src="/profile-photo" alt="Your profile photo">'
                        if (
                            await c.execute(
                                "SELECT 1 FROM profile_photos WHERE member=?",
                                (u["id"],),
                            )
                        ).fetchone()
                        else "<p>No profile photo uploaded.</p>"
                    )
                    + form(
                        "photo", photofield() + "<button>Change profile photo</button>"
                    ),
                )
            elif tab == "punch":
                b = panel(
                    "Training attendance punch",
                    f"<p>{esc(u['name'])} · {esc(u['id'])}</p>",
                )
                rows = (
                    await c.execute(
                        "SELECT s.*,p.inside,p.outside FROM sessions s JOIN roster r ON r.day=s.day AND r.session=s.session AND r.member=? LEFT JOIN punches p ON p.day=s.day AND p.session=s.session AND p.member=r.member WHERE s.day=? OR (p.inside IS NOT NULL AND p.outside IS NULL) ORDER BY s.day,s.start,s.session",
                        (u["id"], day),
                    )
                ).fetchall()
                if not rows:
                    b += panel("Training sessions", "No assigned sessions today.")
                for r in rows:
                    detail = f"<p>{esc(r['day'])} · {esc(r['topic'])} · {esc(r['start'])}–{esc(r['end'])}</p>"
                    hidden = f"""<input type="hidden" name="session_id" value="{esc(r['session'])}"><input type="hidden" name="session_day" value="{esc(r['day'])}">"""
                    if r["outside"]:
                        detail += "<p>Session completed.</p>"
                    elif r["inside"]:
                        detail += form(
                            "out", hidden + '<button class="out">Punch OUT</button>'
                        )
                    elif not admin:
                        detail += form(
                            "in", hidden + '<button class="in">Punch IN</button>'
                        )
                    b += panel("Session " + esc(r["session"]), detail)
            elif tab == "audit" and admin:
                b = panel(
                    "Official modification history",
                    table(
                        ["Member", "Actor", "Time", "Reason", "Changes"],
                        [
                            tuple(r)
                            for r in await c.execute(
                                "SELECT member,actor,stamp,reason,changes FROM audit ORDER BY id DESC"
                            )
                        ],
                    ),
                ) + panel(
                    "Correction requests",
                    "".join(
                        (
                            "<p>"
                            + esc(r["member"])
                            + " · "
                            + esc(r["request"])
                            + " · "
                            + esc(r["status"])
                            + "</p>"
                            + form(
                                "v12_resolve",
                                f"""<input type="hidden" name="rid" value="{r['id']}"><button>Mark reviewed</button>""",
                            )
                            for r in await c.execute(
                                "SELECT * FROM corrections ORDER BY id DESC"
                            )
                        )
                    ),
                )
            elif tab == "attendance":
                rows = (
                    await c.execute(
                        "SELECT p.*,m.name FROM punches p JOIN members m ON p.member=m.id "
                        + ("" if admin else "WHERE member=? ")
                        + "ORDER BY p.id DESC",
                        () if admin else (u["id"],),
                    )
                ).fetchall()
                b = panel(
                    "Attendance history",
                    table(
                        [
                            "Member",
                            "Date",
                            "Session",
                            "Punch IN",
                            "Punch OUT",
                            "Minutes",
                            "Status",
                        ],
                        [
                            (
                                r["member"] + " / " + r["name"],
                                r["day"],
                                r["session"],
                                datetime.fromisoformat(r["inside"]).strftime(
                                    "%H:%M:%S"
                                ),
                                (
                                    datetime.fromisoformat(r["outside"]).strftime(
                                        "%H:%M:%S"
                                    )
                                    if r["outside"]
                                    else "—"
                                ),
                                duration(r),
                                "Completed" if r["outside"] else "Checked in",
                            )
                            for r in rows
                        ],
                    ),
                )
            else:
                b = f"""<h1>Welcome, {esc(u['name'])}</h1><p class="muted">{esc(designation(u['role']))} portal</p>"""
                if admin:
                    counts = [
                        (
                            "Co-Leads",
                            (
                                await c.execute(
                                    "SELECT count(*) FROM members WHERE role='co-lead'"
                                )
                            ).fetchone()[0],
                        ),
                        (
                            "Junior Engineers",
                            (
                                await c.execute(
                                    "SELECT count(*) FROM members WHERE role='junior'"
                                )
                            ).fetchone()[0],
                        ),
                        (
                            "Trainee Engineers",
                            (
                                await c.execute(
                                    "SELECT count(*) FROM members WHERE role='trainee'"
                                )
                            ).fetchone()[0],
                        ),
                        (
                            "Members",
                            (
                                await c.execute(
                                    "SELECT count(*) FROM members WHERE role!='admin'"
                                )
                            ).fetchone()[0],
                        ),
                        (
                            "Sessions",
                            (
                                await c.execute("SELECT count(*) FROM sessions")
                            ).fetchone()[0],
                        ),
                        (
                            "Today checked in",
                            (
                                await c.execute(
                                    "SELECT count(DISTINCT member) FROM punches WHERE day=?",
                                    (day,),
                                )
                            ).fetchone()[0],
                        ),
                        (
                            "Currently inside",
                            (
                                await c.execute(
                                    "SELECT count(*) FROM punches WHERE outside IS NULL"
                                )
                            ).fetchone()[0],
                        ),
                    ]
                    b += (
                        '<div class="metrics">'
                        + "".join(
                            (
                                f"<section><small>{k}</small><strong>{v}</strong></section>"
                                for k, v in counts
                            )
                        )
                        + "</div>"
                    )
                b += panel(
                    "Attendance",
                    '<a href="/?tab=punch">Training attendance punch</a> · <a href="/?tab=meetingpunch">Meeting attendance punch</a>',
                )
        if not self.registration:
            b = b.replace(
                '<p>New member? <a href="/?tab=register">Create an account</a></p>', ""
            )
        if u and cookie is None:
            cookie = await self.renew_session(c, u)
        layout = Template(files["layout.html"])
        return self.send(
            layout.substitute(
                nav=nav,
                guest="" if u else "guest",
                timestamp=int(now().timestamp() * 1000),
                notice=f'<p class="notice">{esc(msg)}</p>' if msg else "",
                content=b,
            ),
            cookie=cookie,
        )

    async def do_GET(self):
        assets = {
            "/sw.js": ("sw.js", "application/javascript"),
            "/manifest.json": ("manifest.json", "application/manifest+json"),
            "/static/push.js": ("push.js", "application/javascript"),
            "/static/profile.js": ("profile.js", "application/javascript"),
            "/static/style.css": ("style.css", "text/css"),
            "/static/clock.js": ("clock.js", "application/javascript"),
            "/static/racecar.svg": ("racecar.svg", "image/svg+xml"),
        }
        if self.path in assets:
            name, typ = assets[self.path]
            return self.send(files[name], typ=typ)
        if True:
            c = self.c
            u = await self.user(c)
            from modules import download_file

            if urlsplit(self.path).path == "/attachment":
                return await download_file(self, c, u)
            if urlsplit(self.path).path == "/profile-photo":
                if not u:
                    return self.send("Forbidden", 403)
                mid = parse_qs(urlsplit(self.path).query).get("id", [u["id"]])[0]
                if mid != u["id"] and u["role"] not in ("admin", "co-lead"):
                    return self.send("Forbidden", 403)
                r = (
                    await c.execute(
                        "SELECT photo FROM profile_photos WHERE member=?", (mid,)
                    )
                ).fetchone()
                return (
                    self.send(decode(r[0]), typ="image/jpeg")
                    if r
                    else self.send("Not found", 404)
                )
            if urlsplit(self.path).path == "/excel":
                if not u or u["role"] != "admin":
                    return self.send("Forbidden", 403)
                from excel_report import report

                return self.send(
                    await report(c, parse_qs(urlsplit(self.path).query), now()),
                    typ="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    download=True,
                )
            if self.path == "/export":
                if not u or u["role"] != "admin":
                    return self.send("Forbidden", 403)
                f = io.StringIO()
                w = csv.writer(f)
                w.writerow(
                    [
                        "Member ID",
                        "Name",
                        "Date",
                        "Day",
                        "Session",
                        "Punch IN IST",
                        "Punch OUT IST",
                        "Duration minutes",
                        "Status",
                    ]
                )

                def safe(v):
                    return (
                        "'" + v
                        if isinstance(v, str)
                        and v.startswith(("=", "+", "-", "@", "\t", "\r"))
                        else v
                    )

                for r in await c.execute(
                    "SELECT p.*,m.name FROM punches p JOIN members m ON p.member=m.id"
                ):
                    w.writerow(
                        [
                            safe(r["member"]),
                            safe(r["name"]),
                            r["day"],
                            datetime.fromisoformat(r["day"]).strftime("%A"),
                            r["session"],
                            r["inside"],
                            r["outside"],
                            duration(r),
                            "Completed" if r["outside"] else "Checked in",
                        ]
                    )
                return self.send(
                    "\ufeff" + f.getvalue(),
                    typ="text/csv; charset=utf-8",
                    download=True,
                )
            return await self.page(c, u)

    async def do_POST(self):
        p = parse_qs(self.body, max_num_fields=2000)
        g = lambda k: p.get(k, [""])[0]
        a = g("action")
        if True:
            c = self.c
            u = await self.user(c)
            msg = ""
            cookie = None
            if a == "register" and not self.registration:
                msg = "Contact your administrator for registration"
            elif a in ("register", "add") and g("id").strip().lower() == "admin":
                msg = "Reserved ID"
            elif a == "login":
                r = (
                    await c.execute("SELECT * FROM members WHERE id=?", (g("id"),))
                ).fetchone()
                if (
                    r
                    and r["status"] == "Active"
                    and hmac.compare_digest(r["pw"], await hashpw(g("pw"), r["salt"]))
                ):
                    t = secrets.token_urlsafe(32)
                    await c.execute(
                        "INSERT INTO logins VALUES(?,?,?)",
                        (t, r["id"], now().timestamp() + SESSION_SECONDS),
                    )
                    u = r
                    cookie = self.session_cookie(t)
                    msg = "Logged in"
                else:
                    msg = "Incorrect login"
            elif a == "register" and (not u):
                if (
                    all((g(k).strip() for k in ("id", "name", "usn", "year")))
                    and len(g("pw")) >= 8
                ):
                    try:
                        c.start()
                        mid = g("id").strip()
                        await add(c, mid, g("name").strip(), g("pw"), "trainee")
                        await c.execute(
                            "UPDATE members SET usn=?,year=?,department=?,semester=?,phone=?,email=?,joined=? WHERE id=?",
                            (
                                g("usn"),
                                g("year"),
                                g("department"),
                                g("semester"),
                                g("phone"),
                                g("email"),
                                now().date().isoformat(),
                                mid,
                            ),
                        )
                        if g("photo"):
                            await save_photo(c, mid, g("photo"))
                        await nt.notify(
                            c,
                            ["admin"],
                            "New member registration",
                            "Member " + mid + " registered.",
                            now,
                        )
                        await c.flush()
                        msg = "Registration saved. Please log in."
                    except Exception:
                        c.cancel()
                        msg = "Registration failed: duplicate ID or invalid profile photo. Try again."
                else:
                    msg = "Complete all fields and use at least 8 password characters"
            elif a == "forgot" and (not u):
                await c.execute(
                    "INSERT OR IGNORE INTO reset_requests SELECT id,? FROM members WHERE id=? AND role!='admin'",
                    (now().isoformat(), g("id").strip()),
                )
                msg = "If this is a member account, your request has been recorded. Contact the administrator. Administrators must use the local recovery utility."
            elif a == "logout":
                token = getattr(self, "session_token", None)
                if token:
                    await c.execute("DELETE FROM logins WHERE token=?", (token,))
                u = None
                cookie = self.session_cookie(max_age=0)
            elif not u:
                msg = "Please log in"
            elif a.startswith("notify_"):
                msg = await nt.action(c, u, a, g, now)
            elif a.startswith("extra_"):
                from modules import action

                msg = await action(c, u, a, g, now)
                if msg == "Saved successfully":
                    if a == "extra_meeting":
                        await nt.notify(
                            c,
                            await nt.audience(c),
                            "Meeting scheduled",
                            g("title")
                            + " | "
                            + g("day")
                            + " "
                            + g("start")
                            + "–"
                            + g("end")
                            + " IST\nhttps://meet.google.com/mty-oxvu-yri",
                            now,
                        )
                    elif a == "extra_work":
                        await nt.notify(
                            c,
                            ["admin"] + await nt.audience(c, "co-lead"),
                            "Work submitted",
                            u["id"] + " submitted " + g("title"),
                            now,
                        )
                    elif a == "extra_review":
                        w = (
                            await c.execute(
                                "SELECT member,title FROM work WHERE id=?", (g("wid"),)
                            )
                        ).fetchone()
                        if w:
                            await nt.notify(
                                c,
                                [w["member"]],
                                "Work review updated",
                                w["title"] + " | " + g("status"),
                                now,
                            )
                    elif a == "extra_eval":
                        await nt.notify(
                            c,
                            [g("member")],
                            "Technical evaluation updated",
                            "Your evaluation for "
                            + g("skill")
                            + " is available in VDMS.",
                            now,
                        )
            elif a.startswith("v12_"):
                from upgrade import action

                c.start()
                msg = await action(c, u, a, g, now, hashpw, save_photo)
                await c.flush()
            elif a == "password":
                if len(g("pw")) >= 8 and hmac.compare_digest(
                    u["pw"], await hashpw(g("old"), u["salt"])
                ):
                    salt = secrets.token_hex(16)
                    await c.execute(
                        "UPDATE members SET salt=?,pw=? WHERE id=?",
                        (salt, await hashpw(g("pw"), salt), u["id"]),
                    )
                    await c.execute("DELETE FROM logins WHERE member=?", (u["id"],))
                    u = None
                    cookie = self.session_cookie(max_age=0)
                    msg = "Password changed. Sign in again."
                else:
                    msg = "Incorrect current password or new password too short"
            elif a == "reset_member" and u["role"] == "admin":
                if len(g("pw")) < 8 or g("pw") != g("confirm"):
                    msg = "Passwords must match and contain at least 8 characters"
                else:
                    salt = secrets.token_hex(16)
                    mid = g("id").strip()
                    n = (
                        await c.execute(
                            "UPDATE members SET salt=?,pw=? WHERE id=? AND role!='admin'",
                            (salt, await hashpw(g("pw"), salt), mid),
                        )
                    ).rowcount
                    if n:
                        await c.execute("DELETE FROM logins WHERE member=?", (mid,))
                        await c.execute(
                            "DELETE FROM reset_requests WHERE member=?", (mid,)
                        )
                        msg = "Member password reset. Share it privately and ask the member to change it."
                    else:
                        msg = "Member not found"
            elif a == "photo":
                try:
                    await save_photo(c, u["id"], g("photo"))
                    msg = "Profile photo saved"
                except Exception:
                    msg = "Select a valid profile photo"
            elif a == "in":
                d = now()
                day = d.date().isoformat()
                sn = g("session_id")
                if (
                    u["role"] == "admin"
                    or g("session_day") != day
                    or (
                        not (
                            await c.execute(
                                "SELECT 1 FROM roster JOIN sessions USING(day,session) WHERE day=? AND session=? AND member=?",
                                (day, sn, u["id"]),
                            )
                        ).fetchone()
                    )
                ):
                    msg = "No assigned session available"
                elif (
                    await c.execute(
                        "SELECT 1 FROM punches WHERE member=? AND outside IS NULL",
                        (u["id"],),
                    )
                ).fetchone():
                    msg = "Punch OUT of your previous session first"
                else:
                    try:
                        n = (
                            await c.execute(
                                "INSERT OR IGNORE INTO punches(member,day,session,inside) SELECT ?,?,?,? WHERE NOT EXISTS(SELECT 1 FROM punches WHERE member=? AND outside IS NULL)",
                                (u["id"], day, sn, d.isoformat(), u["id"]),
                            )
                        ).rowcount
                        msg = "Punch IN recorded" if n else "Already checked in"
                    except Conflict:
                        msg = "Already attended this session today"
            elif a == "out":
                n = (
                    await c.execute(
                        "UPDATE punches SET outside=? WHERE member=? AND day=? AND session=? AND outside IS NULL",
                        (now().isoformat(), u["id"], g("session_day"), g("session_id")),
                    )
                ).rowcount
                msg = "Punch OUT recorded" if n else "No open punch"
            elif u["role"] == "admin" and a == "session":
                assigned = [
                    m[0]
                    for m in await c.execute(
                        "SELECT id FROM members WHERE role!='admin' AND status='Active'"
                    )
                    if m[0] in p.get("assigned", [])
                ]
                try:
                    valid_day = not g("session_day") or datetime.strptime(
                        g("session_day"), "%Y-%m-%d"
                    ).date().isoformat() == g("session_day")
                    datetime.strptime(g("start"), "%H:%M")
                    datetime.strptime(g("end"), "%H:%M")
                except ValueError:
                    valid_day = False
                if (
                    assigned
                    and valid_day
                    and g("number").isdigit()
                    and (1 <= int(g("number")) <= 250)
                    and g("start")
                    and g("end")
                    and (g("start") < g("end"))
                ):
                    sn = f"{int(g('number')):03}"
                    day = g("session_day") or now().date().isoformat()
                    await c.execute("UPDATE settings SET v=? WHERE k='session'", (sn,))
                    await c.execute(
                        "INSERT INTO sessions VALUES(?,?,?,?,?,?) ON CONFLICT(day,session) DO UPDATE SET start=excluded.start,end=excluded.end,topic=excluded.topic,instructor=excluded.instructor",
                        (day, sn, g("start"), g("end"), g("topic"), g("instructor")),
                    )
                    await c.execute(
                        "INSERT OR IGNORE INTO roster SELECT ?,?,value FROM json_each(?)",
                        (day, sn, nt.json.dumps(assigned)),
                    )
                    msg = "Session updated"
                    await nt.notify(
                        c,
                        assigned,
                        "Training session scheduled or updated",
                        "Session "
                        + sn
                        + " | "
                        + g("topic")
                        + " | "
                        + day
                        + " "
                        + g("start")
                        + "–"
                        + g("end")
                        + " IST",
                        now,
                    )
                else:
                    msg = "Select at least one active member and enter a valid session number, date and times."
            elif u["role"] == "admin" and a == "add":
                if (
                    g("id").strip()
                    and g("name").strip()
                    and (len(g("pw")) >= 8)
                    and (g("role") in ("junior", "trainee", "co-lead"))
                ):
                    try:
                        await add(
                            c, g("id").strip(), g("name").strip(), g("pw"), g("role")
                        )
                        await c.execute(
                            "UPDATE members SET usn=?,year=? WHERE id=?",
                            (g("usn"), g("year"), g("id").strip()),
                        )
                        msg = "Member added"
                    except Conflict:
                        msg = "Member ID already exists"
                else:
                    msg = "Invalid member details"
            return await self.page(c, u, msg, cookie)
