"""Payload-free Web Push: only a generic alert, never private member data."""
import base64, json, hashlib, secrets, time
from urllib.parse import urlsplit
from http.cookies import SimpleCookie
from js import crypto, Uint8Array, Object
from pyodide.ffi import to_js
from workers import fetch, Response


def b64(data):
    return base64.urlsafe_b64encode(data).decode().rstrip('=')


def unb64(value):
    return base64.urlsafe_b64decode(value + '=' * (-len(value) % 4))


def obj(value):
    return to_js(value, dict_converter=Object.fromEntries)


def endpoint_ok(value):
    if not isinstance(value, str) or len(value) > 2048:
        return False
    try:
        u = urlsplit(value)
        host = u.hostname or ''
        return (u.scheme == 'https' and not u.username and not u.password
                and u.port in (None, 443) and not u.fragment and bool(u.path)
                and (host in ('fcm.googleapis.com', 'updates.push.services.mozilla.com',
                              'web.push.apple.com') or host.endswith('.push.apple.com')))
    except ValueError:
        return False


def device_hash(headers):
    cookies = SimpleCookie()
    cookies.load(headers.get('Cookie', ''))
    d = cookies.get('vdpush')
    return hashlib.sha256(d.value.encode()).hexdigest() if d else None


async def revoke(c, headers):
    d = device_hash(headers)
    if d:
        await c.execute('DELETE FROM vdms_push_devices WHERE device_hash=?', (d,))


async def api(h, request, env, path):
    def reply(data, status=200, cookie=None):
        headers = {'Content-Type':'application/json', 'Cache-Control':'no-store'}
        if cookie:
            headers['Set-Cookie'] = cookie
        return Response(json.dumps(data), status=status, headers=headers)
    user = await h.user(h.c)
    if not user:
        return reply({'error':'Sign in first'}, 401)
    if path == '/push/key' and request.method == 'GET':
        key = getattr(env, 'VAPID_PUBLIC_KEY', '')
        if not key:
            return reply({'error':'Phone notifications not configured'}, 503)
        return reply({'key':str(key)})
    if request.method != 'POST' or request.headers.get('origin') != urlsplit(request.url).scheme + '://' + urlsplit(request.url).netloc:
        return reply({'error':'Forbidden'}, 403)
    if path == '/push/disable':
        await revoke(h.c, h.headers)
        return reply({'ok':True}, cookie='vdpush=; Path=/; Max-Age=0; Secure; HttpOnly; SameSite=Strict')
    if path != '/push/subscribe':
        return reply({'error':'Not found'}, 404)
    raw = await request.text()
    if len(raw) > 4096:
        return reply({'error':'Too large'}, 413)
    try:
        endpoint = json.loads(raw)['endpoint']
    except (ValueError, KeyError, TypeError):
        return reply({'error':'Invalid subscription'}, 400)
    if not endpoint_ok(endpoint):
        return reply({'error':'Unsupported push provider'}, 400)
    # The endpoint is a capability URL. Do not allow another account to claim it.
    old = (await h.c.execute('SELECT member,device_hash FROM vdms_push_devices WHERE endpoint=?',(endpoint,))).fetchone()
    d = device_hash(h.headers)
    if old and (old['member'] != user['id'] or old['device_hash'] != d):
        return reply({'error':'Disable the old subscription in browser settings and try again'},409)
    token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(token.encode()).hexdigest()
    cursor = 0
    await revoke(h.c, h.headers)
    await h.c.execute('INSERT INTO vdms_push_devices(endpoint,member,device_hash,last_id) VALUES(?,?,?,?)',(endpoint,user['id'],digest,cursor))
    return reply({'ok':True}, cookie='vdpush='+token+'; Path=/; Max-Age=31536000; Secure; HttpOnly; SameSite=Strict')


async def vapid(env, endpoint):
    pub = str(env.VAPID_PUBLIC_KEY)
    raw = unb64(pub)
    if len(raw) != 65 or raw[0] != 4:
        raise ValueError('Invalid public key')
    private = str(env.VAPID_PRIVATE_KEY)
    if len(unb64(private)) != 32:
        raise ValueError('Invalid private key')
    key = await crypto.subtle.importKey('jwk', obj({'kty':'EC','crv':'P-256','x':b64(raw[1:33]),'y':b64(raw[33:]),'d':private,'ext':True}), obj({'name':'ECDSA','namedCurve':'P-256'}), False, to_js(['sign']))
    u = urlsplit(endpoint)
    claims = {'aud':u.scheme+'://'+u.netloc,'exp':int(time.time())+3600,'sub':str(env.VAPID_SUBJECT)}
    msg = b64(b'{"typ":"JWT","alg":"ES256"}')+'.'+b64(json.dumps(claims,separators=(',',':')).encode())
    signature = await crypto.subtle.sign(obj({'name':'ECDSA','hash':'SHA-256'}),key,Uint8Array.new(to_js(list(msg.encode()))))
    return 'vapid t='+msg+'.'+b64(bytes(Uint8Array.new(signature).to_py()))+', k='+pub


async def deliver(c, env):
    if not all(getattr(env,k,None) for k in ('VAPID_PUBLIC_KEY','VAPID_PRIVATE_KEY','VAPID_SUBJECT')):
        return
    now = int(time.time())
    rows = await c.execute('''SELECT d.endpoint,d.last_id,d.pending AS newest FROM vdms_push_devices d JOIN members m ON m.id=d.member AND m.status='Active' WHERE d.next_try<=? AND d.pending>d.last_id ORDER BY d.next_try LIMIT 10''',(now,))
    for r in rows:
        endpoint = r['endpoint']
        if not endpoint_ok(endpoint):
            continue
        # Claim before network request to avoid concurrent cron duplicates.
        claim = await c.execute('UPDATE vdms_push_devices SET next_try=? WHERE endpoint=? AND next_try<=? AND last_id=?',(now+300,endpoint,now,r['last_id']))
        if not claim.rowcount:
            continue
        try:
            auth = await vapid(env,endpoint)
            res = await fetch(endpoint,method='POST',headers={'Authorization':auth,'TTL':'3600','Urgency':'normal'},redirect='manual')
            if res.status in (404,410):
                await c.execute('DELETE FROM vdms_push_devices WHERE endpoint=? AND last_id=?',(endpoint,r['last_id']))
            elif res.ok:
                await c.execute('UPDATE vdms_push_devices SET last_id=?,next_try=0 WHERE endpoint=? AND last_id=?',(r['newest'],endpoint,r['last_id']))
            else:
                print('VDMS push provider status',res.status)
        except Exception:
            print('VDMS push delivery failed; retry scheduled')
