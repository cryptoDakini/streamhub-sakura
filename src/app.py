#!/usr/bin/env python3
import base64, hashlib, hmac, html, json, mimetypes, os, secrets, subprocess, time, urllib.parse, urllib.request
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ETC=Path(os.environ.get('STREAMHUB_ETC_DIR', '/etc/streamhub'))
ASSET_DIR=Path(os.environ.get('STREAMHUB_ASSET_DIR', '/opt/streamhub/assets'))
MAX_DESTINATIONS=15
STATE_FILE=ETC/'state.json'
SECRET_FILE=ETC/'session.secret'
PENDING=ETC/'mediamtx.pending.yml'
STATUS_FILE=ETC/'output-status.json'
WEB_PORT=int(os.environ.get('STREAMHUB_WEB_PORT','8095'))
API_URL='http://127.0.0.1:9997/v3/paths/list'
PREFIX='live/'
SCHEMES=('rtmp://','rtmps://','srt://','rtsp://','rtsps://')
if not SECRET_FILE.exists():
    SECRET_FILE.write_bytes(secrets.token_bytes(32))
    os.chmod(SECRET_FILE,0o640)
SECRET=SECRET_FILE.read_bytes()

def b64(x): return base64.urlsafe_b64encode(x).decode().rstrip('=')
def ub64(x): return base64.urlsafe_b64decode(x+'='*((4-len(x)%4)%4))
def phash(p,rec):
    try:
        d=hashlib.pbkdf2_hmac('sha256',p.encode(),ub64(rec['salt']),int(rec['iterations']),32)
        return hmac.compare_digest(d,ub64(rec['digest']))
    except Exception:return False
def newhash(p):
    salt=secrets.token_bytes(16); it=310000
    return {'salt':b64(salt),'digest':b64(hashlib.pbkdf2_hmac('sha256',p.encode(),salt,it,32)),'iterations':it}
def load(): return json.loads(STATE_FILE.read_text())
def save(s):
    t=STATE_FILE.with_suffix('.tmp'); t.write_text(json.dumps(s,indent=2)+'\n'); os.chmod(t,0o660); os.replace(t,STATE_FILE)
def yamlq(v): return "'"+str(v).replace("'","''")+"'"
def config_for(s):
    stream=PREFIX+s['stream_key']
    lines=['logLevel: info','api: true','apiAddress: 127.0.0.1:9997','rtmp: true','rtmpAddress: 127.0.0.1:1935','rtmpEncryption: optional','rtsp: true','rtspTransports: [tcp]','rtspAddress: 127.0.0.1:8554','rtmpsAddress: :1936',"rtmpServerKey: '/etc/streamhub/tls/server.key'","rtmpServerCert: '/etc/streamhub/tls/server.crt'",'hls: false','webrtc: false','srt: false','moq: false','paths:',f'  {yamlq(stream)}:','    source: publisher','    overridePublisher: false']
    native=[]
    for d in s.get('destinations',[]):
        if not d.get('enabled',True): continue
        u=str(d.get('url','')).strip()
        k=str(d.get('key','')).strip()
        if u.startswith(('rtmp://','rtmps://')) and k:
            native.append(u.rstrip('/')+'#'+k)
    if native:
        lines.append('    forward:')
        for dest in native:
            lines.append(f'      - dest: {yamlq(dest)}')
    lines.append('    # RTMP/RTMPS outputs are natively forwarded by MediaMTX.')
    lines.append('    # Other protocols, if configured, are handled by the FFmpeg supervisor.')
    return '\n'.join(lines)+'\n'
def apply():
    PENDING.write_text(config_for(load())); os.chmod(PENDING,0o640)
    try:
        r=subprocess.run(['/usr/bin/sudo','-n','/usr/local/sbin/streamhub-apply'],capture_output=True,text=True,timeout=45)
    except Exception as e:return False,str(e)
    return r.returncode==0,(r.stdout+r.stderr).strip()
def source_status():
    wanted=PREFIX+load()['stream_key']
    try:
        with urllib.request.urlopen(urllib.request.Request(API_URL,headers={'Accept':'application/json'}),timeout=2) as r:
            d=json.loads(r.read())
        for i in d.get('items',[]):
            if i.get('name')==wanted:
                return {'online':bool(i.get('ready')),'path':wanted,'tracks':i.get('tracks',[]),'bytes_received':i.get('bytesReceived',0),'bytes_sent':i.get('bytesSent',0)}
    except Exception as e:return {'online':False,'path':wanted,'error':str(e)}
    return {'online':False,'path':wanted}
def output_status():
    try:return json.loads(STATUS_FILE.read_text())
    except Exception:return {}
def token(exp):
    raw=str(exp).encode();return b64(raw)+'.'+b64(hmac.new(SECRET,raw,hashlib.sha256).digest())
def valid(tok):
    try:
        a,z=tok.split('.',1);raw=ub64(a)
        return int(raw.decode())>int(time.time()) and hmac.compare_digest(hmac.new(SECRET,raw,hashlib.sha256).digest(),ub64(z))
    except Exception:return False
def authed(h):
    c=cookies.SimpleCookie(h.headers.get('Cookie',''));return 'streamhub_session' in c and valid(c['streamhub_session'].value)
def bj(h):return json.loads(h.rfile.read(int(h.headers.get('Content-Length','0'))).decode() or '{}')
def sj(h,code,obj):
    b=json.dumps(obj).encode();h.send_response(code);h.send_header('Content-Type','application/json');h.send_header('Cache-Control','no-store');h.send_header('Content-Length',str(len(b)));h.end_headers();h.wfile.write(b)
# Sakura Afterglow dashboard: compact, transparent, icon-first UI.
# Destination artwork is a separate 25-image pool, stored under fresh versioned filenames. The seven header portraits
# (top-girl-1..7.webp) are intentionally never included in this list or picker.
CHANNEL_ART = tuple(f'sakura-destination-{i:02d}.webp' for i in (1,18,2,19,3,20,4,21,5,22,6,23,7,24,25,8,9,10,11,12,13,14,15,16,17))


def login_page(msg=''):
    err = f'<p class="error">{html.escape(msg)}</p>' if msg else ''
    return """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#e8cfdf"><meta name="streamhub-build" content="sakura-afterhours-destination-cutouts-20261203"><title>StreamHub · Sakura Afterhours Fixed</title>
<style>
:root{color-scheme:light;--ink:#45283e;--muted:#80566e;--pink:#f078b3;--berry:#a83574}
*{box-sizing:border-box}body{margin:0;min-height:100vh;display:grid;place-items:center;padding:18px;font:14px/1.45 system-ui,-apple-system,Segoe UI,sans-serif;color:var(--ink);background:radial-gradient(ellipse at 16% 8%,rgba(255,229,242,.38),transparent 36%),radial-gradient(ellipse at 86% 82%,rgba(255,114,183,.22),transparent 38%),linear-gradient(135deg,#d59cbd 0%,#e8b4d1 48%,#c987b0 100%);background-size:180% 180%;animation:loginSakura 18s ease-in-out infinite alternate}
.panel{position:relative;z-index:1;width:min(360px,100%);padding:18px 22px;text-align:center;background:rgba(255,240,249,.25);backdrop-filter:blur(24px) saturate(150%);border:1px solid rgba(255,255,255,.25);border-radius:28px;box-shadow:0 18px 56px rgba(125,49,87,.13),inset 0 1px rgba(255,255,255,.35)}
.face{display:block;width:190px;height:190px;max-width:100%;margin:0 auto 2px;object-fit:contain;object-position:center;overflow:visible;filter:drop-shadow(0 8px 16px rgba(157,68,111,.16));animation:floatFace 5.8s ease-in-out infinite;will-change:transform}
h1{margin:2px 0 0;font:500 32px/1.05 Georgia,serif;letter-spacing:.015em}h1 span{color:var(--pink)}.sub{margin:7px 0 18px;color:var(--muted);font-size:12px;letter-spacing:.04em}
input,button{font:inherit;color:var(--ink)}input{width:100%;padding:12px 14px;border:0;border-radius:14px;background:rgba(255,255,255,.28);outline:none;box-shadow:none}input:focus{background:rgba(255,255,255,.42);box-shadow:0 0 0 2px rgba(216,101,157,.22)}
button{width:100%;margin-top:12px;padding:10px 14px;border:0;border-radius:15px;background:rgba(221,112,164,.26);color:#8c3d67;font-weight:750;cursor:pointer;transition:transform .24s ease,background .24s ease,opacity .24s ease;will-change:transform}button:hover{transform:translateY(-2px) scale(1.015);background:rgba(230,126,174,.36)}button:active{transform:scale(.98)}.error{margin:0 0 8px;color:#a33e6b;font-size:12px}
.watermark{position:fixed;right:16px;bottom:12px;z-index:4;opacity:.5;font-size:11px;letter-spacing:.06em;text-decoration:none;color:#6d2f54;animation:watermark 5s ease-in-out infinite;will-change:transform,opacity}
body:before{content:"✿　 ❀　 ✧　 ✿　 ❀　 ✧　 ✿　 ❀";position:fixed;inset:-12vh -12vw;z-index:0;pointer-events:none;white-space:pre;text-align:center;line-height:26vh;letter-spacing:3vw;font-size:19px;color:rgba(255,245,251,.56);text-shadow:0 0 14px rgba(255,100,178,.45);animation:loginPetal 28s linear infinite}@keyframes loginSakura{0%{background-position:0% 0%}100%{background-position:100% 100%}}@keyframes loginPetal{0%{transform:translate3d(-1vw,-2vh,0) rotate(-4deg)}100%{transform:translate3d(2vw,4vh,0) rotate(6deg)}}@keyframes floatFace{0%,100%{transform:translateY(0) rotate(-.6deg)}50%{transform:translateY(-6px) rotate(.6deg)}}@keyframes watermark{0%,100%{opacity:.42;transform:translateY(0)}50%{opacity:.5;transform:translateY(-2px)}}
@media(prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
</style></head><body><form class="panel" method="post" action="/login">
<img class="face" src="/assets/s2-bitchmode-girl.webp" alt="">
<h1>Stream<span>Hub</span></h1><p class="sub">Sakura Afterglow · your streams, your rules</p>
""" + err + """
<input name="password" type="password" required autofocus autocomplete="current-password" placeholder="Admin password">
<button type="submit">Enter the lounge ♡</button>
</form><a class="watermark" href="https://youtube.com/@cryptodakini" target="_blank" rel="noopener noreferrer">Made by CryptoDakini</a>
</body></html>"""


def dest_row(d, output_states, idx, ingest_online):
    did = html.escape(str(d.get('id', '')))
    name = html.escape(str(d.get('name', 'Destination')))
    platform = html.escape(str(d.get('platform', 'Custom')))
    url = html.escape(str(d.get('url', '')))
    key = html.escape(str(d.get('key', '')))
    enabled = bool(d.get('enabled', True))
    native = str(d.get('url', '')).startswith(('rtmp://', 'rtmps://'))
    st = output_states.get(str(d.get('id', '')), {})
    if not enabled:
        state, color, detail = 'PAUSED', 'paused', 'Saved · not forwarding'
    elif native:
        state, color = ('LIVE', 'good') if ingest_online else ('READY', 'warm')
        detail = 'Native route'
    else:
        raw_state = str(st.get('state', 'idle')).upper()
        state = raw_state if raw_state in ('CONNECTED', 'STARTING', 'ERROR') else ('WAITING' if ingest_online else 'READY')
        color = 'bad' if state == 'ERROR' else 'good' if state == 'CONNECTED' else 'warm'
        detail = 'Relay · reconnects ' + str(int(st.get('reconnects', 0)))
    err = html.escape(str(st.get('last_error', ''))[:150]) if enabled and not native else ''
    art = str(d.get('icon') or (CHANNEL_ART[idx] if idx < len(CHANNEL_ART) else CHANNEL_ART[0]))
    if art not in CHANNEL_ART:
        art = CHANNEL_ART[idx % len(CHANNEL_ART)]
    checked = 'true' if enabled else 'false'
    art_options = ''.join(
        f"<button class=\"art-choice{' selected' if candidate == art else ''}\" type=\"button\" "
        f"onclick=\"pickArt(this, '{candidate}')\" title=\"Assign portrait {n:02d}\">"
        f"<img src=\"/assets/{candidate}\" alt=\"Portrait {n:02d}\" loading=\"lazy\"><span>{n:02d}</span></button>"
        for n, candidate in enumerate(CHANNEL_ART, 1)
    )
    return f"""
<article class="channel-card {'is-off' if not enabled else ''}" data-id="{did}" data-enabled="{checked}" data-icon="{art}">
  <img class="channel-art" src="/assets/{art}" data-icon="{art}" alt="Unique destination portrait" loading="lazy" decoding="async">
  <div class="channel-title"><div class="platform-name">{platform}</div><div class="channel-name">{name}</div>
    <div class="channel-state"><span class="state-dot {color}"></span><strong class="state-label">{state}</strong><small>{detail}</small></div>
    {f'<p class="channel-error">{err}</p>' if err else ''}
  </div>
  <div class="channel-quick-actions">
    <button class="switch {'is-on' if enabled else ''}" type="button" onclick="toggleDest(this)" aria-label="Toggle {name}" aria-pressed="{checked}"><span class="switch-knob"></span></button>
    <button class="card-delete" type="button" onclick="deleteDestination(this)" aria-label="Delete {name}">Delete</button>
  </div>
  <details class="channel-edit"><summary>Customize · choose destination portrait</summary>
    <div class="edit-grid">
      <label>Name<input class="name" value="{name}" maxlength="80"></label>
      <label>Platform<input class="platform" value="{platform}" maxlength="40"></label>
      <label class="wide">Server URL<input class="url" value="{url}" spellcheck="false"></label>
      <label class="wide">Stream key<input class="key" type="password" value="{key}" autocomplete="off" placeholder="Stream key"></label>
    </div>
    <div class="art-picker-wrap"><div class="art-picker-label">Pick a unique destination portrait · {len(CHANNEL_ART)} separate icons</div><div class="art-picker">{art_options}</div></div>
    <div class="edit-actions"><button class="save-button" type="button" onclick="sv(this)">Save details</button></div>
  </details>
</article>"""


def dash(s):
    ss = source_status()
    output_states = output_status()
    host = html.escape(s['host'])
    destinations = s.get('destinations', [])[:15]
    rows = ''.join(dest_row(d, output_states, i, bool(ss.get('online'))) for i, d in enumerate(destinations))
    enabled_count = sum(1 for d in destinations if d.get('enabled', True))
    paused_count = len(destinations) - enabled_count
    total = len(destinations)
    empty_state = '<div class="empty"><img src="/assets/s2-bad-bitch.webp" alt=""><strong>Your lineup is waiting ♡</strong><span>Add a destination to start your little broadcast club.</span></div>'
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#e8cfdf"><meta name="streamhub-build" content="sakura-afterhours-destination-cutouts-20261203"><title>StreamHub · Sakura Afterhours Fixed</title>
<style>
:root{{--ink:#fff0f8;--muted:#d7a9c7;--rose:#ff63b5;--hot:#ff2f9c;--lilac:#c7a0ff;--glass:rgba(255,222,242,.095);--glass2:rgba(255,226,244,.15);--good:#9ef2d0;--warn:#ffd28a;--bad:#ff8eae}}
*{{box-sizing:border-box}}html{{min-height:100%;background:#563047}}body{{margin:0;min-height:100vh;color:var(--ink);font:13px/1.38 Inter,ui-sans-serif,system-ui,-apple-system,Segoe UI,sans-serif;overflow-x:hidden;background:radial-gradient(ellipse at 14% 7%,rgba(255,67,165,.38),transparent 34%),radial-gradient(ellipse at 82% 12%,rgba(209,111,255,.25),transparent 32%),radial-gradient(ellipse at 52% 100%,rgba(255,94,173,.24),transparent 40%),linear-gradient(135deg,#3d1735 0%,#64264f 48%,#401934 100%);background-size:150% 150%;background-attachment:fixed;animation:sakuraBackdrop 28s ease-in-out infinite alternate}}
body:before{{content:"";position:fixed;inset:0;pointer-events:none;z-index:0;opacity:.34;background-image:radial-gradient(circle at 12% 20%,#ffd2e9 0 1px,transparent 2px),radial-gradient(circle at 73% 68%,#ff9bd0 0 1px,transparent 2px),radial-gradient(circle at 42% 88%,#e6c0ff 0 1px,transparent 2px);background-size:170px 190px,230px 210px,260px 240px;animation:petalDrift 24s linear infinite}}
body:after{{content:"";position:fixed;inset:-18%;pointer-events:none;z-index:0;opacity:.62;mix-blend-mode:screen;background:radial-gradient(ellipse at 22% 30%,rgba(255,111,190,.22),transparent 34%),radial-gradient(ellipse at 78% 58%,rgba(244,129,255,.16),transparent 36%);animation:bloomGlow 19s ease-in-out infinite alternate}}
.sakura-petals{{position:fixed;inset:0;overflow:hidden;pointer-events:none;z-index:1;contain:strict}}.sakura-petals i{{position:absolute;top:-9vh;font-style:normal;line-height:1;color:rgba(255,202,229,.72);text-shadow:0 0 12px rgba(255,103,180,.62),0 0 25px rgba(255,103,180,.24);animation:sakuraFall 25s linear infinite;will-change:transform,opacity}}.sakura-petals i:nth-child(1){{left:4%;font-size:19px;animation-duration:27s;animation-delay:-17s}}.sakura-petals i:nth-child(2){{left:13%;font-size:13px;animation-duration:23s;animation-delay:-7s}}.sakura-petals i:nth-child(3){{left:24%;font-size:17px;animation-duration:31s;animation-delay:-22s}}.sakura-petals i:nth-child(4){{left:37%;font-size:12px;animation-duration:25s;animation-delay:-12s}}.sakura-petals i:nth-child(5){{left:49%;font-size:20px;animation-duration:29s;animation-delay:-4s}}.sakura-petals i:nth-child(6){{left:62%;font-size:14px;animation-duration:22s;animation-delay:-19s}}.sakura-petals i:nth-child(7){{left:73%;font-size:18px;animation-duration:32s;animation-delay:-9s}}.sakura-petals i:nth-child(8){{left:85%;font-size:13px;animation-duration:26s;animation-delay:-15s}}.sakura-petals i:nth-child(9){{left:94%;font-size:17px;animation-duration:30s;animation-delay:-24s}}
button,input,select{{font:inherit;color:inherit}}button{{cursor:pointer}}.app-shell{{width:min(1540px,calc(100% - 34px));margin:13px auto 45px;padding:12px 16px 20px;position:relative;z-index:2}}
.topbar{{display:flex;align-items:center;justify-content:space-between;gap:16px;margin:0 0 14px;padding:3px 4px}}.brand{{display:flex;align-items:center;gap:11px;min-width:0}}.brand-mark{{width:42px;height:42px;object-fit:contain;filter:drop-shadow(0 0 12px #ff68b6);animation:floaty 4.8s ease-in-out infinite}}.brand h1{{margin:0;font:500 29px/1 Georgia,serif;letter-spacing:.02em;color:#fff2fa;text-shadow:0 0 18px rgba(255,92,180,.4)}}.brand h1 span{{color:#ff78c0}}.eyebrow{{display:block;color:#ff9dce;text-transform:uppercase;letter-spacing:.2em;font-size:8px;font-weight:900;margin-bottom:5px}}.tagline{{margin:5px 0 0;color:#d9b0cb;font-size:10px}}.sexy-row-art{{width:min(370px,31vw);height:105px;object-fit:contain;filter:drop-shadow(0 8px 20px rgba(255,77,172,.25));animation:sway 6s ease-in-out infinite}}.mood-sticker{{width:70px;height:70px;object-fit:contain;filter:drop-shadow(0 0 15px rgba(255,68,168,.35));animation:floaty 5.6s ease-in-out infinite}}.top-actions{{display:flex;align-items:center;gap:14px}}.top-link,.logout{{display:inline-flex;align-items:center;gap:6px;padding:5px 2px;border:0;background:transparent;color:#ffd0e8;text-decoration:none;font-size:10px;font-weight:800;transition:transform .22s,color .22s}}.top-link:hover,.logout:hover{{transform:translateY(-2px);color:#ff77bf}}.top-link img,.logout img{{width:25px;height:25px;object-fit:contain}}
.hero-seven{{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));align-items:end;gap:clamp(2px,1vw,14px);margin:0 0 10px;padding:0 3px;min-height:clamp(105px,14vw,190px)}}
.hero-seven img{{display:block;width:100%;height:clamp(105px,14vw,190px);object-fit:contain;object-position:center bottom;overflow:visible;filter:drop-shadow(0 7px 13px rgba(102,35,75,.13));animation:heroFloat 6s ease-in-out infinite;transform-origin:50% 85%;will-change:transform}}
.hero-seven img:nth-child(2n){{animation-delay:-1.2s}}.hero-seven img:nth-child(3n){{animation-delay:-2.4s}}.hero-seven img:nth-child(5n){{animation-delay:-3.2s}}
@keyframes heroFloat{{0%,100%{{transform:translate3d(0,0,0) rotate(-.45deg)}}50%{{transform:translate3d(0,-5px,0) rotate(.45deg)}}}}
.source-strip{{display:grid;grid-template-columns:minmax(180px,.8fr) minmax(260px,1fr) auto;align-items:center;gap:18px;padding:11px 15px;margin:0 0 17px;background:linear-gradient(135deg,rgba(255,194,226,.15),rgba(255,115,185,.075));backdrop-filter:blur(20px) saturate(165%);-webkit-backdrop-filter:blur(20px) saturate(165%);border:1px solid rgba(255,210,239,.24);border-radius:20px;box-shadow:0 14px 38px rgba(12,3,14,.14),0 0 24px rgba(255,71,165,.09),inset 0 1px rgba(255,255,255,.2)}}.source-title{{display:flex;align-items:center;gap:8px;color:#ffe4f3;font-size:10px;font-weight:900;letter-spacing:.12em;text-transform:uppercase}}.source-title img{{width:34px;height:34px;object-fit:contain;filter:drop-shadow(0 0 8px #ff69b7)}}.source-state{{display:inline-flex;align-items:center;gap:6px;padding:4px 9px;border-radius:20px;background:rgba(255,255,255,.08);font-size:8px}}.dot{{width:6px;height:6px;border-radius:50%;background:var(--bad)}}.dot.online{{background:var(--good);box-shadow:0 0 9px var(--good);animation:pulse 1.6s ease-in-out infinite}}.credentials{{display:grid;gap:5px;min-width:0}}.copy-line{{display:flex;align-items:center;gap:8px;min-width:0}}.copy-label{{width:44px;flex:0 0 44px;color:#d3a4c4;font-size:8px;letter-spacing:.1em;text-transform:uppercase}}.copy-value{{min-width:0;flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:#fff0f8;font:10px ui-monospace,monospace;padding:5px 9px;border-radius:10px;background:rgba(14,4,16,.2)}}.copy-mini{{display:grid;place-items:center;width:26px;height:26px;margin:0;padding:0;border:0;background:transparent;transition:transform .2s}}.copy-mini:hover{{transform:scale(1.14) rotate(-5deg)}}.copy-mini img{{width:23px;height:23px;object-fit:contain}}.stats{{display:flex;align-items:center;justify-content:flex-end;gap:14px;white-space:nowrap}}.stat{{display:flex;align-items:center;gap:6px}}.stat img{{width:26px;height:26px;object-fit:contain;filter:drop-shadow(0 0 8px rgba(255,87,178,.25));animation:floaty 5.5s ease-in-out infinite}}.stat strong{{font:500 19px/1 Georgia,serif;color:#fff1f8}}.stat span{{display:block;color:#d8a9c7;font-size:8px;letter-spacing:.06em}}.regen{{display:flex;align-items:center;gap:5px;padding:5px 2px;border:0;background:transparent;color:#ff9dce;font-size:9px;font-weight:850;transition:transform .2s}}.regen:hover{{transform:rotate(-8deg) scale(1.06)}}.regen img{{width:22px;height:22px;object-fit:contain}}
.lineup-head{{display:flex;align-items:center;justify-content:space-between;gap:12px;margin:9px 4px 9px}}.lineup-title{{display:flex;align-items:center;gap:9px;margin:0;color:#fff0f8;font:500 21px/1.1 Georgia,serif}}.lineup-title img{{width:29px;height:29px;object-fit:contain}}.lineup-note{{color:#e1b2d0;font-size:9px}}.mood-bubble{{width:105px;height:67px;object-fit:contain;filter:drop-shadow(0 0 10px rgba(255,75,174,.2));animation:floaty 5s ease-in-out infinite}}
.workspace{{display:grid;grid-template-columns:minmax(0,1fr) 260px;gap:20px;align-items:start}}.channel-area{{min-width:0}}.lineup-toolbar{{display:flex;align-items:center;justify-content:space-between;gap:10px;margin:0 4px 12px}}.searchbox{{display:flex;align-items:center;gap:8px;flex:1;min-width:120px;max-width:310px;padding:7px 11px;border:1px solid rgba(255,218,240,.12);border-radius:18px;background:rgba(255,221,241,.07);backdrop-filter:blur(12px)}}.searchbox img{{width:22px;height:22px;object-fit:contain}}.searchbox input{{width:100%;min-width:0;padding:3px;border:0;outline:0;background:transparent;color:#fff0f8;font-size:10px}}.searchbox input::placeholder{{color:#c69ab7}}.bulk-actions{{display:flex;align-items:center;gap:12px}}.soft-button{{display:inline-flex;align-items:center;gap:6px;padding:6px 10px;border:1px solid rgba(255,211,239,.13);border-radius:18px;background:rgba(255,222,241,.075);backdrop-filter:blur(10px);color:#ffd9ed;font-size:9px;font-weight:850;transition:transform .2s,background .2s,box-shadow .2s}}.soft-button:hover{{transform:translateY(-2px);background:rgba(255,103,184,.17);box-shadow:0 6px 18px rgba(255,65,160,.14)}}.soft-button img{{width:21px;height:21px;object-fit:contain}}
.channel-grid{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:13px 13px;align-items:stretch}}.channel-card{{position:relative;display:grid;grid-template-columns:104px minmax(0,1fr) 58px;align-items:center;column-gap:8px;min-width:0;min-height:132px;padding:9px 10px;background:linear-gradient(135deg,rgba(255,215,237,.17),rgba(255,118,187,.075));border:1px solid rgba(255,221,240,.22);border-radius:19px;backdrop-filter:blur(17px) saturate(155%);box-shadow:0 10px 26px rgba(13,4,17,.1),0 0 20px rgba(255,76,170,.075),inset 0 1px rgba(255,255,255,.2);transition:transform .24s cubic-bezier(.2,.8,.2,1),background .24s,box-shadow .24s;will-change:transform}}.channel-card:hover{{transform:translateY(-3px);background:linear-gradient(135deg,rgba(255,225,243,.16),rgba(255,145,203,.08));box-shadow:0 14px 30px rgba(13,4,17,.19),0 0 22px rgba(255,76,170,.1)}}.channel-card.is-off{{opacity:.66;filter:saturate(.7)}}.channel-card[hidden]{{display:none}}.channel-art{{display:block;width:100px;height:112px;max-width:100%;max-height:100%;object-fit:contain;object-position:center;overflow:visible;filter:drop-shadow(0 6px 10px rgba(8,2,12,.3)) drop-shadow(0 0 9px rgba(255,100,184,.15));animation:portraitFloat 5.4s ease-in-out infinite;will-change:transform}}.channel-card:nth-child(5n+2) .channel-art{{animation-delay:-1.1s}}.channel-card:nth-child(5n+3) .channel-art{{animation-delay:-2.3s}}.channel-card:nth-child(5n+4) .channel-art{{animation-delay:-.7s}}.channel-card:nth-child(5n) .channel-art{{animation-delay:-3.1s}}.channel-title{{min-width:0}}.platform-name{{margin-bottom:3px;color:#ff9acb;font-size:8px;font-weight:950;letter-spacing:.16em;text-transform:uppercase}}.channel-name{{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:#fff0f8;font-size:12px;font-weight:850;line-height:1.15}}.channel-state{{display:flex;align-items:center;gap:5px;min-width:0;margin-top:7px;white-space:nowrap}}.state-dot{{width:6px;height:6px;flex:0 0 6px;border-radius:50%;background:var(--warn)}}.state-dot.good{{background:var(--good);box-shadow:0 0 7px var(--good)}}.state-dot.paused{{background:#a58ba2}}.state-dot.warm{{background:var(--warn)}}.state-dot.bad{{background:var(--bad)}}.state-label{{font-size:8px;letter-spacing:.06em;color:#ffe1f1}}.channel-state small{{overflow:hidden;text-overflow:ellipsis;color:#d0a5c3;font-size:8px}}.switch{{position:relative;width:37px;height:22px;flex:0 0 37px;margin:0;padding:0;border:1px solid rgba(255,232,247,.22);border-radius:99px;background:rgba(32,12,34,.5);transition:background .28s,transform .28s,box-shadow .28s;will-change:transform}}.switch:hover{{transform:scale(1.08)}}.switch-knob{{position:absolute;top:3px;left:3px;width:14px;height:14px;border-radius:50%;background:#ffeaf6;box-shadow:0 1px 7px rgba(0,0,0,.3);transition:transform .3s cubic-bezier(.2,.8,.2,1)}}.switch.is-on{{background:linear-gradient(120deg,#ff58ad,#cb70ff);box-shadow:0 0 14px rgba(255,74,169,.28)}}.switch.is-on .switch-knob{{transform:translateX(15px)}}.switch:focus-visible{{outline:2px solid #ffb6dd;outline-offset:3px}}.channel-quick-actions{{grid-column:3;grid-row:1;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:7px;min-width:0}}.card-delete{{display:block;width:58px;margin:0;padding:6px 5px;border:1px solid rgba(255,125,163,.42);border-radius:12px;background:rgba(255,67,127,.2);color:#ffd0df;font-size:9px;font-weight:950;letter-spacing:.08em;text-transform:uppercase;transition:background .2s,transform .2s,border-color .2s}}.card-delete:hover{{background:rgba(255,68,122,.28);border-color:rgba(255,140,180,.6);transform:translateY(-1px)}}.channel-edit{{grid-column:1/-1;min-width:0;margin:0 4px}}.channel-edit summary{{display:inline-flex;align-items:center;width:max-content;cursor:pointer;list-style:none;padding:6px 9px;border:1px solid rgba(255,182,218,.24);border-radius:11px;background:rgba(255,106,179,.1);color:#ffc3e0;font-size:9px;font-weight:850;letter-spacing:.04em;text-transform:none;transition:background .2s,border-color .2s}}.channel-edit summary::-webkit-details-marker{{display:none}}.channel-edit summary:hover{{color:#fff0f8;background:rgba(255,106,179,.19);border-color:rgba(255,182,218,.42)}}.edit-grid{{display:grid;grid-template-columns:1fr 1fr;gap:7px;margin-top:8px}}.edit-grid label,.add-form label{{display:flex;flex-direction:column;gap:3px;color:#e1b1cf;font-size:8px;font-weight:750;letter-spacing:.04em}}.edit-grid .wide{{grid-column:1/-1}}.edit-grid input,.add-form input,.add-form select{{width:100%;min-width:0;padding:8px 9px;border:1px solid rgba(255,220,241,.13);border-radius:10px;background:rgba(20,6,22,.35);color:#fff0f8;outline:0;font-size:10px}}.edit-grid input:focus,.add-form input:focus,.add-form select:focus{{border-color:rgba(255,123,190,.55);box-shadow:0 0 0 3px rgba(255,90,174,.1)}}.edit-actions{{display:flex;align-items:center;gap:12px;margin-top:8px}}.save-button,.delete-button{{width:auto;margin:0;padding:5px 2px;border:0;background:transparent;color:#ffacd5;font-size:9px;font-weight:850}}.delete-button{{color:#ff8cae}}.art-picker-wrap{{margin-top:10px;padding-top:9px;border-top:1px solid rgba(255,208,232,.1)}}.art-picker-label{{margin:0 0 7px;color:#ffc1df;font-size:8px;font-weight:900;letter-spacing:.09em;text-transform:uppercase}}.art-picker{{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:6px;max-height:190px;overflow:auto;padding:2px 3px 5px}}.art-choice{{position:relative;display:flex;flex-direction:column;align-items:center;gap:2px;min-width:0;margin:0;padding:3px;border:1px solid rgba(255,213,237,.14);border-radius:9px;background:rgba(255,226,243,.055);color:#ffd5e9;font-size:7px;transition:transform .18s,border-color .18s,background .18s}}.art-choice:hover{{transform:translateY(-2px);border-color:rgba(255,133,194,.55)}}.art-choice.selected{{border-color:#ff7dbb;background:rgba(255,92,174,.22);box-shadow:0 0 12px rgba(255,80,168,.16)}}.art-choice img{{display:block;width:100%;height:56px;object-fit:contain;border-radius:6px}}.art-choice span{{font-size:7px;color:#ffd6e9}}
.add-panel{{min-width:0;padding:15px 15px 17px;background:linear-gradient(145deg,rgba(255,197,226,.15),rgba(255,112,185,.065));backdrop-filter:blur(20px) saturate(160%);border:1px solid rgba(255,220,241,.22);border-radius:20px;box-shadow:0 12px 30px rgba(10,2,14,.12),0 0 22px rgba(255,68,167,.08),inset 0 1px rgba(255,255,255,.19)}}.add-heading{{display:flex;align-items:center;gap:8px;margin:0 0 4px;color:#fff0f8;font:500 17px/1.15 Georgia,serif}}.add-heading img{{width:30px;height:30px;object-fit:contain}}.add-copy{{margin:0 0 11px;color:#d6a6c7;font-size:9px}}.add-form{{display:grid;gap:9px}}.add-form label{{font-size:8px}}.add-form input,.add-form select{{padding:9px 10px;font-size:10px}}.add-form select option{{color:#45203d}}.add-form .help{{color:#d0a2c2;font-size:8px;line-height:1.4}}.primary-button{{display:inline-flex;align-items:center;gap:7px;width:max-content;margin:3px 0 0;padding:7px 11px;border:1px solid rgba(255,213,239,.18);border-radius:16px;background:linear-gradient(120deg,rgba(255,77,170,.2),rgba(178,103,255,.18));color:#ffe2f2;font-size:10px;font-weight:900;transition:transform .22s,box-shadow .22s}}.primary-button:hover{{transform:translateY(-2px);box-shadow:0 8px 20px rgba(255,65,163,.17)}}.primary-button:disabled{{opacity:.4;cursor:not-allowed}}.primary-button img{{width:23px;height:23px;object-fit:contain}}.lips-mark{{width:31px;height:24px;object-fit:contain;animation:floaty 4.5s ease-in-out infinite}}

.empty{{grid-column:1/-1;display:flex;align-items:center;gap:12px;padding:20px;color:#e2b1cf}}.empty img{{width:76px;height:76px;object-fit:contain;animation:floaty 5s ease-in-out infinite}}.empty strong{{color:#fff0f8;font-size:13px}}.empty span{{font-size:9px}}.footer-note{{margin:10px 5px 0;color:#d0a3c1;font-size:8px}}.watermark{{position:fixed;right:17px;bottom:10px;z-index:5;opacity:.5;color:#ffd1e8;text-decoration:none;font-size:10px;letter-spacing:.08em;animation:watermark 5s ease-in-out infinite}}.watermark:hover{{opacity:.72;color:#fff}}.toast{{position:fixed;left:50%;bottom:22px;z-index:10;transform:translate(-50%,20px);opacity:0;padding:9px 15px;border:1px solid rgba(255,220,240,.2);border-radius:16px;background:rgba(45,15,42,.82);backdrop-filter:blur(16px);color:#ffe8f5;font-size:11px;pointer-events:none;transition:opacity .22s,transform .22s}}.toast.show{{opacity:1;transform:translate(-50%,0)}}
@keyframes sakuraBackdrop{{0%{{background-position:0% 0%}}100%{{background-position:100% 100%}}}}@keyframes bloomGlow{{0%{{transform:translate3d(-2%,0,0) scale(.98);opacity:.38}}100%{{transform:translate3d(2%,1%,0) scale(1.04);opacity:.7}}}}@keyframes sakuraFall{{0%{{transform:translate3d(0,-12vh,0) rotate(0deg) scale(.72);opacity:0}}12%{{opacity:.82}}55%{{transform:translate3d(4vw,52vh,0) rotate(220deg) scale(1.08);opacity:.66}}100%{{transform:translate3d(-5vw,112vh,0) rotate(510deg) scale(.8);opacity:0}}}}@keyframes portraitFloat{{0%,100%{{transform:translate3d(0,0,0) rotate(-.5deg)}}50%{{transform:translate3d(0,-5px,0) rotate(.5deg)}}}}@keyframes floaty{{0%,100%{{transform:translate3d(0,0,0)}}50%{{transform:translate3d(0,-4px,0)}}}}@keyframes sway{{0%,100%{{transform:translate3d(0,0,0) rotate(-.35deg)}}50%{{transform:translate3d(0,-3px,0) rotate(.35deg)}}}}@keyframes pulse{{0%,100%{{opacity:1;transform:scale(1)}}50%{{opacity:.55;transform:scale(1.35)}}}}@keyframes watermark{{0%,100%{{opacity:.42;transform:translateY(0)}}50%{{opacity:.5;transform:translateY(-2px)}}}}@keyframes petalDrift{{0%{{transform:translate3d(0,0,0)}}50%{{transform:translate3d(0,-12px,0)}}100%{{transform:translate3d(0,0,0)}}}}
button:active{{transform:scale(.97)}}button:focus-visible,input:focus-visible,select:focus-visible,summary:focus-visible{{outline:2px solid rgba(255,177,218,.75);outline-offset:3px}}
@media(max-width:1180px){{.channel-grid{{grid-template-columns:repeat(2,minmax(0,1fr))}}.workspace{{grid-template-columns:minmax(0,1fr) 245px}}.source-strip{{grid-template-columns:1fr 1fr}}.stats{{grid-column:1/-1;justify-content:flex-start}}}}
@media(max-width:820px){{.app-shell{{width:calc(100% - 14px);margin:6px auto 40px;padding:8px}}.topbar{{flex-wrap:wrap;row-gap:6px}}.hero-seven{{min-height:clamp(76px,19vw,120px);gap:0}}.hero-seven img{{height:clamp(76px,19vw,120px)}}.sexy-row-art{{order:3;width:min(100%,420px);height:88px;flex:1 1 100%;margin:-3px auto}}.mood-sticker{{width:52px;height:52px}}.source-strip{{grid-template-columns:1fr;gap:9px;padding:12px}}.stats{{grid-column:auto;justify-content:flex-start}}.workspace{{grid-template-columns:1fr;gap:14px}}.add-panel{{padding:13px}}.add-form{{grid-template-columns:1fr 1fr}}.add-form label:nth-of-type(4),.add-form label:nth-of-type(5){{grid-column:1/-1}}}}
@media(max-width:560px){{.brand-mark{{width:34px;height:34px}}.brand h1{{font-size:23px}}.tagline{{display:none}}.top-actions{{gap:7px}}.top-link{{font-size:0}}.top-link img,.logout img{{width:22px;height:22px}}.source-strip{{gap:8px}}.stats{{gap:10px}}.stat img{{width:21px;height:21px}}.stat strong{{font-size:16px}}.lineup-head{{align-items:center}}.lineup-note{{max-width:110px;text-align:right}}.mood-bubble{{width:70px;height:50px}}.lineup-toolbar{{flex-wrap:wrap}}.searchbox{{max-width:none;flex-basis:100%}}.bulk-actions{{width:100%;justify-content:flex-end}}.hero-seven{{min-height:76px}}.hero-seven img{{height:76px}}.channel-grid{{grid-template-columns:1fr;gap:9px}}.channel-card{{grid-template-columns:94px minmax(0,1fr) 54px;min-height:116px;padding:8px}}.card-delete{{width:49px}}.channel-quick-actions{{gap:5px}}.channel-art{{width:92px;height:100px}}.add-form{{grid-template-columns:1fr}}.add-form label:nth-of-type(n){{grid-column:auto}}.watermark{{font-size:9px}}}}
@media(prefers-reduced-motion:reduce){{*,*::before,*::after{{animation:none!important;transition:none!important;scroll-behavior:auto!important}}}}
</style></head><body>
<div class="sakura-petals" aria-hidden="true"><i>✿</i><i>❀</i><i>✿</i><i>✧</i><i>❀</i><i>✿</i><i>❀</i><i>✧</i><i>✿</i></div>
<div class="app-shell">
  <header class="topbar">
    <div class="brand"><img class="brand-mark" src="/assets/crown.webp" alt="">
      <div><span class="eyebrow">Sakura Afterglow · CryptoDakini</span><h1>Stream<span>Hub</span></h1><p class="tagline">A little love for every live channel.</p></div>
    </div>
    <img class="sexy-row-art" src="/assets/sexy-row.webp" alt="Three complete character stickers from your second Sakura icon sheet">
    <img class="mood-sticker" src="/assets/bitch-mode.webp" alt="Bitch Mode sticker from your second icon sheet">
    <div class="top-actions"><a class="top-link" href="https://youtube.com/@cryptodakini" target="_blank" rel="noopener noreferrer"><img src="/assets/bow.webp" alt=""> Creator</a><button class="logout" onclick="logout()"><img src="/assets/lock.webp" alt=""> Sign out</button></div>
  </header>
  <section class="hero-seven" aria-label="Seven original character stickers from the first supplied sheet">
    {''.join(f'<img src="/assets/top-girl-{i}.webp" alt="Sakura character {i}" loading="eager" decoding="async">' for i in range(1,8))}
  </section>
  <section class="source-strip" aria-label="Stream source and channel counts">
    <div class="source-title"><img src="/assets/rocket.webp" alt=""><span>OBS ingest</span><span class="source-state"><i id="sourceDot" class="dot {'online' if ss.get('online') else ''}"></i><span id="sourceState">{'LIVE' if ss.get('online') else 'OFFLINE'}</span></span></div>
    <div class="credentials">
      <div class="copy-line"><span class="copy-label">Server</span><span class="copy-value" id="server">rtmps://{host}:1936/live</span><button class="copy-mini" onclick="cp('server',this)" aria-label="Copy server"><img src="/assets/external.webp" alt=""></button></div>
      <div class="copy-line"><span class="copy-label">Stream key</span><span class="copy-value" id="key">{html.escape(s['stream_key'])}</span><button class="copy-mini" onclick="cp('key',this)" aria-label="Copy stream key"><img src="/assets/eye.webp" alt=""></button></div>
    </div>
    <div class="stats">
      <div class="stat"><img src="/assets/heart.webp" alt=""><div><strong id="activeCount">{enabled_count}</strong><span>ON</span></div></div>
      <div class="stat"><img src="/assets/pause.webp" alt=""><div><strong id="pausedCount">{paused_count}</strong><span>OFF</span></div></div>
      <div class="stat"><img src="/assets/folder.webp" alt=""><div><strong id="totalCount">{total}/15</strong><span>SAVED</span></div></div>
      <button class="regen" onclick="regen()"><img src="/assets/refresh.webp" alt=""> New key</button>
    </div>
  </section>
  <div class="lineup-head"><h2 class="lineup-title"><img src="/assets/menu.webp" alt=""> Your channels</h2><span class="lineup-note">25 separate transparent portraits · one unique look per destination ♡</span><img class="mood-bubble" src="/assets/bitch-bubble.webp" alt=""></div>
  <main class="workspace">
    <section class="channel-area">
      <div class="lineup-toolbar">
        <label class="searchbox"><img src="/assets/search.webp" alt=""><input id="filter" type="search" placeholder="Find a channel..." oninput="filterCards()"></label>
        <div class="bulk-actions"><button class="soft-button" onclick="bulk(true)"><img src="/assets/play.webp" alt=""> Enable all</button><button class="soft-button" onclick="bulk(false)"><img src="/assets/pause-round.webp" alt=""> Pause all</button></div>
      </div>
      <div class="channel-grid" id="channelGrid">{rows if rows else empty_state}</div>
      <p class="footer-note">Paused channels stay saved. RTMP/RTMPS uses native forwarding; other supported protocols use the relay.</p>
    </section>
    <aside class="add-panel">
      <h3 class="add-heading"><img src="/assets/plus-round.webp" alt=""> Add a destination <img class="lips-mark" src="/assets/lips.webp" alt=""></h3>
      <p class="add-copy">Up to 15 channels · new ones start ON</p>
      <form class="add-form" onsubmit="event.preventDefault();add()">
        <label><span>Platform</span><select id="pre" onchange="pc()"><option value="">Choose platform...</option><option>Twitch</option><option>YouTube</option><option>KICK</option><option>SOOP</option><option>17LIVE</option><option>TikTok Live</option><option>Facebook Live</option><option>Custom</option></select></label>
        <label><span>Name</span><input id="n" required maxlength="80" placeholder="e.g. Twitch Main"></label>
        <label><span>Platform label</span><input id="p" maxlength="40" placeholder="Twitch, 17LIVE, Custom..."></label>
        <label><span>Server URL</span><input id="u" required maxlength="2000" spellcheck="false" placeholder="rtmps://platform/ingest"></label>
        <label><span>Stream key</span><input id="k" type="password" maxlength="2000" autocomplete="off" placeholder="Paste stream key"><span class="help">RTMP/RTMPS keys go here, separately from the server URL.</span></label>
        <button class="primary-button" id="addButton" type="submit"><img src="/assets/heart-bow.webp" alt=""> Save channel</button>
      </form>
    </aside>
  </main>
</div>
<a class="watermark" href="https://youtube.com/@cryptodakini" target="_blank" rel="noopener noreferrer">Made by CryptoDakini</a>
<div class="toast" id="toast" role="status" aria-live="polite"></div>
<script>
const presets={{
  Twitch:['Twitch','rtmps://ingest.global-contribute.live-video.net/app'],
  YouTube:['YouTube','rtmps://a.rtmp.youtube.com/live2'],
  KICK:['KICK','rtmps://fa723fc1b171.global-contribute.live-video.net:443/app'],
  SOOP:['SOOP','rtmp://stream.soop.live/app'],
  '17LIVE':['17LIVE',''], 'TikTok Live':['TikTok Live',''],
  'Facebook Live':['Facebook Live',''], Custom:['Custom','']
}};
async function A(url,opt={{}}){{let r=await fetch(url,{{headers:{{'Content-Type':'application/json'}},...opt}}),j=await r.json().catch(()=>({{}}));if(!r.ok)throw Error(j.error||j.details||'Request failed');return j}}
let toastTimer;
function toast(msg){{let t=document.getElementById('toast');t.textContent=msg;t.classList.add('show');clearTimeout(toastTimer);toastTimer=setTimeout(()=>t.classList.remove('show'),2200)}}
function pc(){{let platform=document.getElementById('pre').value;let row=presets[platform]||['',''];document.getElementById('n').value=row[0];document.getElementById('p').value=row[0];document.getElementById('u').value=row[1]}}
async function cp(id,btn){{let text=document.getElementById(id).textContent||'';try{{await navigator.clipboard.writeText(text)}}catch(e){{let ta=document.createElement('textarea');ta.value=text;document.body.appendChild(ta);ta.select();document.execCommand('copy');ta.remove()}}if(btn){{btn.classList.add('copied');setTimeout(()=>btn.classList.remove('copied'),700)}}toast('Copied ♡')}}
function updateCounts(){{let cards=[...document.querySelectorAll('.channel-card')];let active=cards.filter(c=>c.dataset.enabled==='true').length;document.getElementById('activeCount').textContent=active;document.getElementById('pausedCount').textContent=cards.length-active;document.getElementById('totalCount').textContent=cards.length+'/15';document.getElementById('addButton').disabled=cards.length>=15;}}
function paintToggle(card,enabled){{card.dataset.enabled=String(enabled);card.classList.toggle('is-off',!enabled);let b=card.querySelector('.switch');b.setAttribute('aria-pressed',String(enabled));b.classList.toggle('is-on',enabled);let state=card.querySelector('.state-label');let dot=card.querySelector('.state-dot');let detail=card.querySelector('.channel-state small');if(!enabled){{state.textContent='PAUSED';dot.className='state-dot paused';detail.textContent='Saved · not forwarding'}}else{{state.textContent='READY';dot.className='state-dot warm';detail.textContent='Enabled · waiting'}}}}
async function toggleDest(btn){{let card=btn.closest('.channel-card');let enabled=card.dataset.enabled!=='true';btn.disabled=true;try{{await A('/api/destination/'+encodeURIComponent(card.dataset.id)+'/enabled',{{method:'POST',body:JSON.stringify({{enabled}})}});paintToggle(card,enabled);updateCounts();toast(enabled?'Channel enabled':'Channel paused')}}catch(e){{toast(e.message)}}finally{{btn.disabled=false}}}}
async function bulk(enabled){{try{{await A('/api/destinations/bulk',{{method:'POST',body:JSON.stringify({{enabled}})}});document.querySelectorAll('.channel-card').forEach(c=>paintToggle(c,enabled));updateCounts();toast(enabled?'All channels enabled':'All channels paused')}}catch(e){{toast(e.message)}}}}
function filterCards(){{let q=document.getElementById('filter').value.toLowerCase();document.querySelectorAll('.channel-card').forEach(c=>c.hidden=!c.textContent.toLowerCase().includes(q))}}
async function add(){{let d={{name:document.getElementById('n').value,platform:document.getElementById('p').value,url:document.getElementById('u').value,key:document.getElementById('k').value,enabled:true}};try{{await A('/api/destination',{{method:'POST',body:JSON.stringify(d)}});location.reload()}}catch(e){{toast(e.message)}}}}
async function sv(b){{let t=b.closest('.channel-card');let d={{name:t.querySelector('.name').value,platform:t.querySelector('.platform').value,url:t.querySelector('.url').value,key:t.querySelector('.key').value,enabled:t.dataset.enabled==='true',icon:t.dataset.icon}};try{{await A('/api/destination/'+encodeURIComponent(t.dataset.id),{{method:'PUT',body:JSON.stringify(d)}});t.querySelector('.channel-name').textContent=d.name;t.querySelector('.platform-name').textContent=d.platform;toast('Channel saved')}}catch(e){{toast(e.message)}}}}
async function deleteDestination(b){{let t=b.closest('.channel-card');if(!confirm('Permanently delete this destination? Forwarding will stop and the saved destination will be removed.'))return;try{{await A('/api/destination/'+encodeURIComponent(t.dataset.id),{{method:'DELETE'}});location.reload()}}catch(e){{toast(e.message)}}}}
async function pickArt(b,art){{let t=b.closest('.channel-card');if([...document.querySelectorAll('.channel-card')].some(c=>c!==t&&c.dataset.icon===art)){{toast('That portrait is already assigned. Choose another ♡');return}}let d={{name:t.querySelector('.name').value,platform:t.querySelector('.platform').value,url:t.querySelector('.url').value,key:t.querySelector('.key').value,enabled:t.dataset.enabled==='true',icon:art}};b.disabled=true;try{{await A('/api/destination/'+encodeURIComponent(t.dataset.id),{{method:'PUT',body:JSON.stringify(d)}});t.dataset.icon=art;let img=t.querySelector('.channel-art');img.dataset.icon=art;img.src='/assets/'+art;t.querySelectorAll('.art-choice').forEach(x=>x.classList.toggle('selected',x.querySelector('img').getAttribute('src')==='/assets/'+art));toast('Unique destination portrait updated ♡')}}catch(e){{toast(e.message)}}finally{{b.disabled=false}}}}
async function regen(){{if(!confirm('Create a new OBS ingest key? Your encoder will need the new key.'))return;try{{let x=await A('/api/stream-key/regenerate',{{method:'POST'}});document.getElementById('key').textContent=x.stream_key;toast('New ingest key created')}}catch(e){{toast(e.message)}}}}
async function logout(){{await fetch('/api/logout',{{method:'POST'}});location='/login'}}
async function refreshStatus(){{try{{let x=await A('/api/status');let dot=document.getElementById('sourceDot'),label=document.getElementById('sourceState');let on=!!(x.source&&x.source.online);dot.className='dot'+(on?' online':'');label.textContent=on?'LIVE':'OFFLINE'}}catch(_){{}}}}
updateCounts();setInterval(refreshStatus,5000);
</script></body></html>"""
class H(BaseHTTPRequestHandler):
    server_version='StreamHub/5.0'
    def log_message(self,*a):pass
    def page(self,x,code=200):
        b=x.encode();self.send_response(code);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Cache-Control','no-store, no-cache, must-revalidate, max-age=0');self.send_header('Pragma','no-cache');self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b)
    def do_GET(self):
        if self.path=='/healthz':sj(self,200,{'ok':True});return
        if self.path.startswith('/assets/'):
            requested=urllib.parse.unquote(self.path.split('?',1)[0][8:])
            if not requested or '/' in requested or chr(92) in requested:
                self.send_error(404);return
            asset=ASSET_DIR/requested
            if not asset.is_file():
                self.send_error(404);return
            body=asset.read_bytes()
            self.send_response(200);self.send_header('Content-Type',mimetypes.guess_type(str(asset))[0] or 'application/octet-stream')
            self.send_header('Cache-Control','public, max-age=86400');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body);return
        if self.path=='/login':self.page(login_page());return
        if not authed(self):self.send_response(302);self.send_header('Location','/login');self.end_headers();return
        if self.path in ('/','/index.html'):self.page(dash(load()));return
        if self.path=='/api/status':sj(self,200,{'source':source_status(),'outputs':output_status()});return
        if self.path=='/api/state':
            s=load();sj(self,200,{'host':s['host'],'stream_key':s['stream_key'],'destinations':[{k:('••••••••' if k=='key' and v else v) for k,v in d.items()} for d in s.get('destinations',[])]});return
        sj(self,404,{'error':'not found'})
    def do_POST(self):
        if self.path=='/login':
            raw=self.rfile.read(int(self.headers.get('Content-Length','0'))).decode();pw=urllib.parse.parse_qs(raw).get('password',[''])[0];s=load()
            if phash(pw,s['admin_hash']):
                c=cookies.SimpleCookie();c['streamhub_session']=token(int(time.time())+86400);c['streamhub_session']['path']='/';c['streamhub_session']['httponly']=True;c['streamhub_session']['secure']=True;c['streamhub_session']['samesite']='Strict';self.send_response(302);self.send_header('Set-Cookie',c.output(header='').strip());self.send_header('Location','/');self.end_headers()
            else:self.page(login_page('Invalid password'),401)
            return
        if self.path=='/api/logout':
            c=cookies.SimpleCookie();c['streamhub_session']='';c['streamhub_session']['path']='/';c['streamhub_session']['max-age']=0;c['streamhub_session']['secure']=True;c['streamhub_session']['samesite']='Strict';self.send_response(204);self.send_header('Set-Cookie',c.output(header='').strip());self.end_headers();return
        if not authed(self):sj(self,401,{'error':'login required'});return
        try:b=bj(self)
        except Exception:sj(self,400,{'error':'invalid JSON'});return
        s=load()
        if self.path=='/api/destinations/bulk':
            enabled=bool(b.get('enabled',False))
            old=[dict(d) for d in s.get('destinations',[])]
            for d in s.get('destinations',[]):d['enabled']=enabled
            save(s);ok,msg=apply()
            if not ok:
                s['destinations']=old;save(s);sj(self,500,{'error':'Could not update destination switches','details':msg});return
            sj(self,200,{'ok':True,'enabled':enabled,'count':len(s.get('destinations',[]))});return
        if self.path.startswith('/api/destination/') and self.path.endswith('/enabled'):
            ident=urllib.parse.unquote(self.path[len('/api/destination/'):-len('/enabled')].strip('/'))
            target=next((d for d in s.get('destinations',[]) if d.get('id')==ident),None)
            if target is None:sj(self,404,{'error':'destination not found'});return
            old=bool(target.get('enabled',True));target['enabled']=bool(b.get('enabled',False))
            save(s);ok,msg=apply()
            if not ok:
                target['enabled']=old;save(s);sj(self,500,{'error':'Could not update destination switch','details':msg});return
            sj(self,200,{'ok':True,'enabled':target['enabled']});return
        if self.path=='/api/destination':
            if len(s.get('destinations',[]))>=MAX_DESTINATIONS:
                sj(self,400,{'error':f'Maximum of {MAX_DESTINATIONS} destinations reached'});return
            try:d=clean_dest(b)
            except ValueError as e:sj(self,400,{'error':str(e)});return
            used={str(x.get('icon') or '') for x in s.get('destinations',[])}
            if d['icon'] and d['icon'] in used:sj(self,400,{'error':'That portrait is already assigned to another destination'});return
            if not d['icon']:
                d['icon']=next((candidate for candidate in CHANNEL_ART if candidate not in used),'')
            if not d['icon']:sj(self,400,{'error':'No unused destination portraits remain'});return
            d['id']=secrets.token_hex(8);s['destinations'].append(d);save(s);ok,msg=apply()
            if not ok:
                s['destinations']=s['destinations'][:-1];save(s);sj(self,500,{'error':'Could not apply destination','details':msg});return
            sj(self,200,{'ok':True});return
        if self.path=='/api/stream-key/regenerate':
            old=s['stream_key'];s['stream_key']=secrets.token_hex(20);save(s);ok,msg=apply()
            if not ok:s['stream_key']=old;save(s);sj(self,500,{'error':'Could not apply new key','details':msg});return
            sj(self,200,{'ok':True,'stream_key':s['stream_key']});return
        if self.path=='/api/password':
            old=str(b.get('old',''));new=str(b.get('new',''))
            if not phash(old,s['admin_hash']):sj(self,400,{'error':'current password is incorrect'});return
            if len(new)<12:sj(self,400,{'error':'new password must be at least 12 characters'});return
            s['admin_hash']=newhash(new);save(s);sj(self,200,{'ok':True});return
        sj(self,404,{'error':'not found'})
    def do_PUT(self):
        if not authed(self):sj(self,401,{'error':'login required'});return
        if not self.path.startswith('/api/destination/'):sj(self,404,{'error':'not found'});return
        try:b=bj(self)
        except Exception:sj(self,400,{'error':'invalid JSON'});return
        ident=urllib.parse.unquote(self.path.rsplit('/',1)[-1]);s=load();idx=next((i for i,d in enumerate(s.get('destinations',[])) if d.get('id')==ident),None)
        if idx is None:sj(self,404,{'error':'destination not found'});return
        try:d=clean_dest(b)
        except ValueError as e:sj(self,400,{'error':str(e)});return
        old=s['destinations'][idx]
        if not d['icon']:d['icon']=str(old.get('icon') or CHANNEL_ART[idx % len(CHANNEL_ART)])
        used_elsewhere={str(x.get('icon') or '') for j,x in enumerate(s.get('destinations',[])) if j!=idx}
        if d['icon'] in used_elsewhere:sj(self,400,{'error':'That portrait is already assigned to another destination'});return
        d['id']=ident;s['destinations'][idx]=d;save(s);ok,msg=apply()
        if not ok:
            s['destinations'][idx]=old;save(s);sj(self,500,{'error':'Could not apply destination','details':msg});return
        sj(self,200,{'ok':True});return
    def do_DELETE(self):
        if not authed(self):sj(self,401,{'error':'login required'});return
        if not self.path.startswith('/api/destination/'):sj(self,404,{'error':'not found'});return
        ident=urllib.parse.unquote(self.path.rsplit('/',1)[-1]);s=load();old=list(s.get('destinations',[]));s['destinations']=[d for d in old if d.get('id')!=ident]
        if len(old)==len(s['destinations']):sj(self,404,{'error':'destination not found'});return
        save(s);ok,msg=apply()
        if not ok:
            s['destinations']=old;save(s);sj(self,500,{'error':'Could not apply destination','details':msg});return
        sj(self,200,{'ok':True});return

def clean_dest(b):
    n=str(b.get('name') or 'Destination').strip()[:80]
    p=str(b.get('platform') or 'Custom').strip()[:40]
    u=str(b.get('url') or '').strip()[:2000]
    k=str(b.get('key') or '').strip()[:2000]
    if not u:raise ValueError('destination URL is required')
    if not u.startswith(SCHEMES):raise ValueError('unsupported destination URL scheme')
    if '#' in u or '#' in k:raise ValueError('do not put # in URL or stream key')
    if k and not u.startswith(('rtmp://','rtmps://')):raise ValueError('separate stream key is only valid for RTMP/RTMPS')
    if u.startswith(('rtmp://','rtmps://')) and not k:raise ValueError('stream key is required for RTMP/RTMPS')
    enabled=b.get('enabled',True)
    if not isinstance(enabled,bool):enabled=str(enabled).lower() not in ('0','false','off','no')
    icon=str(b.get('icon') or '').strip()
    if icon and icon not in CHANNEL_ART:raise ValueError('unknown destination portrait')
    return {'id':'','name':n,'platform':p,'url':u,'key':k,'enabled':enabled,'icon':icon}

def serve():
    ThreadingHTTPServer(('127.0.0.1', WEB_PORT), H).serve_forever()


if __name__ == '__main__':
    serve()
