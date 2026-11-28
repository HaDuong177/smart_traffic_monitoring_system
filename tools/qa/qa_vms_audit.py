"""Independent, evidence-preserving recheck of the initial VMS QA results."""
from __future__ import annotations
import json, os, re, time, sqlite3, hashlib
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit
import requests
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options

REPO_ROOT = Path(__file__).resolve().parents[2]
ROOT = Path(os.environ.get('VMS_QA_AUDIT_ROOT', REPO_ROOT / 'runs' / 'qa' / 'audit'))
ROOT.mkdir(parents=True, exist_ok=True)
(ROOT/'evidence').mkdir(parents=True, exist_ok=True)
BASE = os.environ.get('VMS_TEST_URL', 'https://127.0.0.1/').rstrip('/') + '/'
requests.packages.urllib3.disable_warnings()

def save(name, data):
    (ROOT/(name+'.json')).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')

def driver():
    o=Options()
    for a in ['--headless=new','--ignore-certificate-errors','--window-size=1600,1100','--no-first-run']:
        o.add_argument(a)
    o.set_capability('goog:loggingPrefs',{'browser':'ALL','performance':'ALL'})
    d=webdriver.Chrome(options=o);d.set_page_load_timeout(30)
    return d

def go(d,path):
    d.get(BASE+path);time.sleep(1.2)

def login(d,base=BASE,password=None):
    d.get(base+'login.php')
    d.find_element(By.ID,'membername').send_keys('admin')
    d.find_element(By.ID,'memberpass').send_keys(password or os.environ['VMS_TEST_PASSWORD'])
    d.find_element(By.CSS_SELECTOR,'button[type=submit]').click();time.sleep(1.5)

def tables(d):
    return d.execute_script("""return [...document.querySelectorAll('table')]
      .filter(t=>!t.querySelector('table') && t.getBoundingClientRect().width>0)
      .map(t=>({id:t.id,cls:t.className,rows:[...t.rows].map(r=>[...r.cells].map(c=>c.innerText.trim())),
        parent:t.parentElement.id,html:t.outerHTML.slice(0,450)}));""")

def controls(d):
    return d.execute_script("""return [...document.querySelectorAll('input,select,button')]
      .filter(e=>e.getBoundingClientRect().width>0 && e.type!=='password').map(e=>({tag:e.tagName,id:e.id,
      type:e.type,text:e.tagName==='INPUT'?'':e.innerText.slice(0,150),value:e.value,cls:e.className}));""")

def evidence(d,name):
    d.save_screenshot(str(ROOT/'evidence'/(name+'.png')))
    logs=d.get_log('browser')
    data={'time':datetime.now().astimezone().isoformat(),'url':d.current_url,'tables':tables(d),
          'controls':controls(d),'console':logs}
    save(name,data)
    return data

def video_state(d):
    return d.execute_script("""return [...document.querySelectorAll('video')].map(v=>({
      time:v.currentTime,ready:v.readyState,paused:v.paused,network:v.networkState,src:v.currentSrc,
      width:v.videoWidth,height:v.videoHeight,duration:Number.isFinite(v.duration)?v.duration:null,
      error:v.error?{code:v.error.code,message:v.error.message}:null,
      frames:v.getVideoPlaybackQuality?v.getVideoPlaybackQuality().totalVideoFrames:null,
      stream:v.srcObject?{active:v.srcObject.active,tracks:v.srcObject.getTracks().map(t=>({kind:t.kind,
        enabled:t.enabled,muted:t.muted,state:t.readyState}))}:null}));""")

def network(d):
    out=[]
    for e in d.get_log('performance'):
        x=json.loads(e['message'])['message'];p=x.get('params',{})
        if x['method']=='Network.responseReceived':
            r=p['response'];u=r['url']
            if '/webrtc?' in u or '/record/' in u:
                row={'url':u,'status':r['status'],'mime':r.get('mimeType')}
                if '/webrtc?' in u:
                    try:
                        body=json.loads(d.execute_cdp_cmd('Network.getResponseBody',{'requestId':p['requestId']})['body'])
                        row['body']={k:body[k] for k in ('code','msg','message','id') if k in body}
                    except Exception as ex: row['body_error']=type(ex).__name__
                out.append(row)
        elif x['method']=='Network.loadingFailed':out.append({'failed':p.get('errorText'),'blocked':p.get('blockedReason'),'type':p.get('type')})
    return out

def discover():
    d=driver()
    try:
        login(d)
        for path in ['admin/user.php','admin/camera.php','admin/report.php','admin/report_week.php',
                     'admin/camdetail.php?cameraid=13','admin/cameraSos.php','admin/system.php','admin/image.php?cameraid=13']:
            go(d,path);name='inspect_'+path.split('/')[-1].split('?')[0]
            data=evidence(d,name)
            print(name,json.dumps({'tables':[{'id':t['id'],'cls':t['cls'],'n':len(t['rows']),'sample':t['rows'][:3]} for t in data['tables']],
                'controls':data['controls'],'errors':[x for x in data['console'] if x['level']=='SEVERE']},ensure_ascii=False),flush=True)
        for scheme in ['https','http']:
            parsed=urlsplit(BASE)
            base=f'{scheme}://{parsed.netloc}/'
            login(d,base)
            d.get(base+'admin/video.php?locationfid=1&cameraid=13');time.sleep(3)
            a=video_state(d);time.sleep(8);b=video_state(d)
            data=evidence(d,'live_'+scheme)
            net=network(d);save('live_'+scheme+'_network',{'before':a,'after':b,'network':net})
            print('LIVE',scheme,json.dumps({'before':a,'after':b,'network':net},ensure_ascii=False),flush=True)
    finally:
        d.get(BASE+'login.php?action=logout');d.quit()

if __name__=='__main__':discover()
