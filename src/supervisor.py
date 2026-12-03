#!/usr/bin/env python3
import json, os, signal, subprocess, threading, time, urllib.parse
from pathlib import Path

ETC=Path('/etc/streamhub')
STATE=ETC/'state.json'
STATUS=ETC/'output-status.json'
PID_DIR=ETC/'pids'
API='http://127.0.0.1:9997/v3/paths/list'
RTSP_BASE='rtsp://127.0.0.1:8554/live/'
FFMPEG='/usr/bin/ffmpeg'
POLL=2
LOCK=threading.Lock()
children={}
status={}
next_start={}

PID_DIR.mkdir(exist_ok=True)

def load_state():
    return json.loads(STATE.read_text())

def write_status():
    tmp=STATUS.with_suffix('.tmp')
    tmp.write_text(json.dumps(status,indent=2)+'\n')
    os.chmod(tmp,0o640)
    os.replace(tmp,STATUS)

def source_online(stream_key):
    try:
        import urllib.request
        with urllib.request.urlopen(API,timeout=2) as r:d=json.loads(r.read())
        name='live/'+stream_key
        for x in d.get('items',[]):
            if x.get('name')==name:return bool(x.get('ready'))
    except Exception:return False
    return False

def target_url(d):
    u=d['url'].strip(); key=d.get('key','').strip()
    if u.startswith(('rtmp://','rtmps://')):
        p=urllib.parse.urlsplit(u)
        if p.fragment: raise ValueError('destination URL must not contain a fragment')
        path=p.path.rstrip('/')+'/'+urllib.parse.quote(key,safe='')
        return urllib.parse.urlunsplit((p.scheme,p.netloc,path,p.query,''))
    return u

def command(d, stream_key):
    inp=RTSP_BASE+urllib.parse.quote(stream_key,safe='')
    out=target_url(d)
    u=d['url'].lower()
    base=['ffmpeg','-hide_banner','-nostdin','-loglevel','warning','-thread_queue_size','4096','-fflags','+genpts','-rtsp_transport','tcp','-i',inp,'-map','0:v:0','-map','0:a:0?','-c:v','copy','-c:a','copy','-copytb','1']
    if u.startswith(('rtmp://','rtmps://')):
        return base+['-f','flv','-flvflags','no_duration_filesize',out]
    if u.startswith(('srt://',)):
        return base+['-f','mpegts',out]
    if u.startswith(('rtsp://','rtsps://')):
        return base+['-rtsp_transport','tcp','-f','rtsp',out]
    raise ValueError('unsupported output protocol')

def redacted_error(d,line):
    key=d.get('key','')
    out=d.get('url','')
    x=line.strip()
    if key:x=x.replace(key,'***')
    if out:x=x.replace(out,out.rstrip('/')+'/***')
    return x[-500:]

def reader(dest_id,proc,d):
    try:
        for raw in iter(proc.stderr.readline,''):
            line=raw.rstrip()
            if not line: continue
            with LOCK:
                status.setdefault(dest_id,{})['last_error']=redacted_error(d,line)
                status[dest_id]['last_change']=int(time.time())
                write_status()
    except Exception:pass

def stop_child(dest_id):
    item=children.pop(dest_id,None)
    if not item:return
    p=item['proc']
    try:
        p.terminate()
        p.wait(timeout=5)
    except Exception:
        try:p.kill()
        except Exception:pass

def start_child(d,stream_key):
    did=d['id']
    try:cmd=command(d,stream_key)
    except Exception as e:
        status[did]={'state':'error','reconnects':status.get(did,{}).get('reconnects',0),'last_error':str(e),'last_change':int(time.time())}
        write_status();return
    proc=subprocess.Popen(cmd,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,text=True,bufsize=1,start_new_session=True)
    children[did]={'proc':proc,'fingerprint':json.dumps(d,sort_keys=True,separators=(',',':')),'started':time.time()}
    old=status.get(did,{})
    status[did]={'state':'starting','reconnects':old.get('reconnects',0),'last_error':old.get('last_error',''),'last_change':int(time.time()),'pid':proc.pid}
    write_status()
    threading.Thread(target=reader,args=(did,proc,d),daemon=True).start()

def main():
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(SystemExit))
    signal.signal(signal.SIGINT, lambda *_: (_ for _ in ()).throw(SystemExit))
    write_status()
    while True:
        try:s=load_state(); online=source_online(s['stream_key'])
        except Exception:time.sleep(POLL);continue
        configured={d['id']:d for d in s.get('destinations',[]) if not str(d.get('url','')).startswith(('rtmp://','rtmps://'))}
        wanted={did:d for did,d in configured.items() if d.get('enabled',True)}
        # Stop disabled or removed destinations; disabled entries remain visible in status.
        for did in list(children):
            if did not in wanted:
                stop_child(did)
        for did,d in configured.items():
            if not d.get('enabled',True):
                status[did]={'state':'disabled','reconnects':status.get(did,{}).get('reconnects',0),'last_error':'','last_change':int(time.time())}
        for did in list(status):
            if did not in configured:
                status.pop(did,None)
        write_status()
        # A temporary MediaMTX API/status miss must never tear down running outputs.
        # If an output process itself exits, the reconnect logic below handles it.
        if not online:
            time.sleep(POLL)
            continue
        now=time.time()
        for did,d in wanted.items():
            # only meaningful destinations can be started
            if not d.get('url'):continue
            if now < next_start.get(did,0): continue
            fp=json.dumps(d,sort_keys=True,separators=(',',':'))
            if did in children and children[did]['fingerprint']!=fp:
                stop_child(did)
                old=status.get(did,{})
                status[did]={'state':'starting','reconnects':old.get('reconnects',0)+1,'last_error':'destination settings changed','last_change':int(time.time())}
                write_status()
            if did not in children:
                old=status.get(did,{})
                if old.get('state') in ('connected','starting'):
                    rc=int(old.get('reconnects',0))
                else:
                    rc=int(old.get('reconnects',0))
                start_child(d,s['stream_key'])
                if did in status: status[did]['reconnects']=rc;write_status()
        # Process exits and automatic reconnects.
        for did,item in list(children.items()):
            p=item['proc']
            ret=p.poll()
            if ret is None:
                if time.time()-item['started']>=4 and status.get(did,{}).get('state')!='connected':
                    status.setdefault(did,{})['state']='connected';status[did]['last_change']=int(time.time());write_status()
                continue
            children.pop(did,None)
            old=status.get(did,{})
            reconnects=int(old.get('reconnects',0))+1
            status[did]={'state':'error','reconnects':reconnects,'last_error':old.get('last_error') or f'FFmpeg exited with code {ret}','last_change':int(time.time())}
            write_status()
            next_start[did]=time.time()+3
        time.sleep(POLL)

if __name__=='__main__':
    try:main()
    except SystemExit:
        for did in list(children):stop_child(did)
        write_status()
