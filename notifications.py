import os, json, threading, time
from urllib.request import Request, urlopen

def migrate(c):
 c.execute('''CREATE TABLE IF NOT EXISTS notifications(id INTEGER PRIMARY KEY, member TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL, stamp TEXT NOT NULL, seen INTEGER DEFAULT 0, delivery TEXT DEFAULT 'Pending')''')
 c.execute('CREATE INDEX IF NOT EXISTS notification_member ON notifications(member,seen)')

def notify(c, recipients, title, body, now):
 for member in set(recipients):
  c.execute('INSERT INTO notifications(member,title,body,stamp) SELECT id,?,?,? FROM members WHERE id=? AND status=\'Active\'',(title,body,now().isoformat(),member))

def audience(c, role='all'):
 return [r[0] for r in c.execute("SELECT id FROM members WHERE status='Active' AND role!='admin' AND (?='all' OR role=?)",(role,role))]

def render(c,u,panel,field,form,e):
 b=''
 if u['role']=='admin':
  b=panel('Send announcement',form('notify_send','<label>Recipients<select name="audience"><option value="all">All members</option><option value="co-lead">Co-Lead</option><option value="junior">Junior Engineer</option><option value="trainee">Trainee Engineer</option></select></label>'+field('Individual member ID (optional)','recipient')+field('Subject','title',extra='required maxlength="150"')+'<label>Message<textarea name="body" required maxlength="4000"></textarea></label><button>Send notification</button>'))
  b+=panel('Recent email delivery history',''.join(f'<p>{e(r[0])} · {e(r[1])} · {e(r[2])}</p>' for r in c.execute('SELECT member,title,delivery FROM notifications ORDER BY id DESC LIMIT 100')))
 b+=panel('Your notifications',form('notify_read','<button>Mark all as read</button>')+(''.join(f'<article><h3>{e(r["title"])}</h3><p>{e(r["stamp"])} · {"Read" if r["seen"] else "Unread"}</p><p style="white-space:pre-wrap">{e(r["body"])}</p></article><hr>' for r in c.execute('SELECT * FROM notifications WHERE member=? ORDER BY id DESC LIMIT 200',(u['id'],))) or '<p>No notifications.</p>'))
 return b

def action(c,u,a,g,now):
 if a=='notify_read':
  c.execute('UPDATE notifications SET seen=1 WHERE member=?',(u['id'],)); return 'Marked as read'
 if a!='notify_send' or u['role']!='admin':return 'Permission denied'
 title=g('title').strip(); body=g('body').strip(); role=g('audience'); member=g('recipient').strip()
 if not title or not body or len(title)>150 or len(body)>4000 or role not in ('all','co-lead','junior','trainee'):return 'Invalid announcement'
 recipients=[member] if member else audience(c,role)
 notify(c,recipients,title,body,now); return 'Notification saved; email queued if configured'

def worker(db):
 while True:
  try:
   key=os.environ.get('RESEND_API_KEY'); sender=os.environ.get('EMAIL_FROM')
   if key and sender:
    with db() as c:
     r=c.execute("SELECT n.*,m.email,m.status FROM notifications n LEFT JOIN members m ON m.id=n.member WHERE n.delivery='Pending' ORDER BY n.id LIMIT 1").fetchone()
    if r:
     status='Skipped: no active email'
     if r['status']=='Active' and r['email'] and '@' in r['email']:
      try:
       req=Request('https://api.resend.com/emails',data=json.dumps({'from':sender,'to':[r['email']],'subject':r['title'],'text':r['body']+'\n\n'+os.environ.get('PUBLIC_ORIGIN','')}).encode(),headers={'Authorization':'Bearer '+key,'Content-Type':'application/json','Idempotency-Key':'vdms-notification-'+str(r['id'])},method='POST')
       with urlopen(req,timeout=15) as response: status='Accepted by email provider' if 200<=response.status<300 else 'Failed'
      except Exception:status='Failed: check provider configuration'
     with db() as c:c.execute('UPDATE notifications SET delivery=? WHERE id=?',(status,r['id']))
     time.sleep(1); continue
  except Exception:pass
  time.sleep(10)

def start(db):threading.Thread(target=worker,args=(db,),daemon=True).start()
