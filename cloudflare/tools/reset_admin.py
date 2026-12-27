from VDMS_Admin_Setup import generate
import re

s, h = re.findall("'([0-9a-f]{32,64})'", generate())
print(
    "UPDATE members SET salt='"
    + s
    + "',pw='"
    + h
    + "' WHERE id='admin' AND role='admin';"
)
print("DELETE FROM logins WHERE member='admin';")
