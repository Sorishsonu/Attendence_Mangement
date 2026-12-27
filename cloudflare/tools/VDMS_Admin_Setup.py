"""VDMS V12 offline SQL generator. Run in a private terminal outside Git."""

import getpass, hashlib, secrets, sqlite3, sys, re, warnings
from pathlib import Path


def generate(db=None):
    if db:
        c = sqlite3.connect(Path(db).resolve().as_uri() + "?mode=ro", uri=True)
        try:
            r = c.execute(
                "SELECT salt,pw FROM members WHERE id='admin' AND role='admin' AND status='Active'"
            ).fetchone()
        finally:
            c.close()
        if (
            not r
            or not re.fullmatch("[0-9a-f]{32}", str(r[0]))
            or not re.fullmatch("[0-9a-f]{64}", str(r[1]))
        ):
            raise SystemExit(
                "No compatible active V12 administrator found. Nothing changed."
            )
        salt, digest = r
    else:
        warnings.simplefilter("error", getpass.GetPassWarning)
        p = getpass.getpass("New private admin password (12+ characters): ")
        if len(p.strip()) < 12 or p != getpass.getpass("Confirm password: "):
            raise SystemExit("Too short or passwords did not match. Run again.")
        salt = secrets.token_hex(16)
        digest = hashlib.pbkdf2_hmac("sha256", p.encode(), salt.encode(), 200000).hex()
    return (
        "INSERT INTO members (id,name,salt,pw,role,status) "
        f"SELECT 'admin','Administrator','{salt}','{digest}','admin','Active' "
        "WHERE NOT EXISTS (SELECT 1 FROM members);"
    )


if __name__ == "__main__":
    if len(sys.argv) > 2:
        raise SystemExit("Usage: py VDMS_Admin_Setup.py [path-to-attendance.db]")
    sql = generate(*sys.argv[1:])
    print("Copy only the INSERT line into your private D1 Console. Do not share it.")
    print(sql)
