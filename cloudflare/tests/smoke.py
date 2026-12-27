import requests,datetime,io,zipfile,base64
u='http://127.0.0.1:8787'
a=requests.Session(); b=requests.Session()
def call(client,expect='',path='/',code=200,**data):
 r=client.request('POST' if data else 'GET',u+path,headers={'Origin':u},data=data)
 print(data.get('action',path),r.status_code,round(r.elapsed.total_seconds(),2),flush=True)
 assert r.status_code==code and expect in r.text,(expect,r.text[:1100] if r.status_code==500 else r.text[-800:])
 return r
import getpass
pw=getpass.getpass('Local test admin password: ')
call(a,'Logged in',action='login',id='admin',pw=pw)
for tab in 'members sessions statistics meetings meetingpunch work directory attendance audit account reports notifications profile punch'.split():call(a,path='/?tab='+tab)
mid='test'+str(int(datetime.datetime.now().timestamp()))
day=(datetime.datetime.now(datetime.timezone.utc)+datetime.timedelta(hours=5.5)).date().isoformat()
call(b,'Registration saved',action='register',id=mid,name='Demo',usn='1234',year='2',pw=pw)
call(b,'Logged in',action='login',id=mid,pw=pw)
call(b,path='/excel',code=403)
for n in ['001','002']:
 call(a,'Session updated',action='session',assigned=mid,number=n,start='12:00',end='13:00')
 call(b,'Punch IN',path='/?tab=punch')
 call(b,'Punch IN recorded',action='in',session_day=day,session_id=n)
 call(b,'Punch OUT recorded',action='out',session_day=day,session_id=n)
call(a,'Saved successfully',action='extra_meeting',title='Meet',day=day,start='16:00',end='17:00')
import re
m=re.search('name="mid" value="(\\d+)"',call(b,'Join Google Meet',path='/?tab=meetingpunch').text)[1]
for op in ('extra_min','extra_mout'):call(b,'Saved successfully',action=op,mid=m)
import uuid,json
ticket=str(uuid.uuid4())
for i,data in enumerate((b'Hi',b'World')):
 r=b.post(u+'/parts?ticket='+ticket+'&part='+str(i),headers={'Origin':u},data=data)
 assert r.ok,r.text[:1200]
call(b,'Saved successfully',action='extra_work' ,title='Check',description='notes',progress='50',files=json.dumps([dict(name='test.txt',ticket=ticket)]))
url=re.search(r'/attachment[?]id=\d+',call(b,'test.txt',path='/?tab=work').text)[0]
assert b.get(u+url).content==b'Hi'
assert b.get(u+url+'&part=1').content==b'World'
call(a,'Saved successfully',action='extra_eval',member=mid,skill='CAD',score='87')
call(b,'CAD',path='/?tab=notifications')
call(a,'Official record',path='/?tab=profile&id='+mid)
call(a,path='/export')
r=a.get(u+'/excel')
assert r.content[:2]==b'PK',r.text[:1300]
print('XLSX',len(zipfile.ZipFile(io.BytesIO(r.content)).namelist()))
call(b,'Sign in',action='logout')
