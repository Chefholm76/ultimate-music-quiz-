import json,time,secrets,threading,socket,os
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse
P=Path(__file__).parent
Q=json.loads((P/'questions.json').read_text())
KEY=os.environ.get('HOST_KEY') or secrets.token_urlsafe(18)
lock=threading.RLock()
S=dict(index=0,phase='lobby',deadline=0,players={},answers={})
def save():
    tmp=P/'state.tmp';tmp.write_text(json.dumps(S));tmp.replace(P/'state.json')
if (P/'state.json').exists():
    S.update(json.loads((P/'state.json').read_text()))
def expire():
    if S['phase']=='open' and len(S['answers'])>=len(S['players']):
        S['phase']='closed';save()
def snapshot(token,host):
    expire()
    q=Q[S['index']]
    reveal=S['phase'] in ('reveal','finish')
    d=dict(hostAuthorized=host,index=S['index'],total=len(Q),phase=S['phase'],deadline=S['deadline'],now=time.time(),round=q['round'],count=len(S['players']),answered=len(S['answers']),players=[v['name'] for v in S['players'].values()])
    if S['phase'] in ('open','closed','reveal','board','finish'):d.update(prompt=q['prompt'],options=q['options'],bonus_options=q['bonus_options'])
    if reveal or host:d.update(song=q,correct=q['correct'])
    if host:d['next_song']=Q[S['index']+1] if S['index']+1<len(Q) else None
    if S['phase']=='finish':d['board']=sorted(S['players'].values(),key=lambda x:-x['score'])
    if token in S['players']:d.update(me={'name':S['players'][token]['name'], **({'score':S['players'][token]['score']} if S['phase']=='finish' else {})},answer={'choice':S['answers'][token]['choice'],'bonus':S['answers'][token].get('bonus',-1)} if token in S['answers'] and not reveal else None)
    if S['phase']=='reveal':d['facit']=Q
    return d
class H(BaseHTTPRequestHandler):
    def send(self,data,status=200,typ='application/json'):
        b=data if isinstance(data,bytes) else json.dumps(data,ensure_ascii=False).encode()
        self.send_response(status);self.send_header('Content-Type',typ);self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b)
    def do_GET(self):
        path=urlparse(self.path).path
        if path=='/':self.send((P/'index.html').read_bytes(),typ='text/html; charset=utf-8')
        elif path=='/qr':
            try:
                import qrcode,io
                url=os.environ.get('PUBLIC_URL','http://'+self.headers['Host']).rstrip('/')+'/?view=player'
                f=io.BytesIO();qrcode.make(url).save(f,format='PNG');self.send(f.getvalue(),typ='image/png')
            except ImportError:self.send({},404)
        else:self.send({},404)
    def do_POST(self):
        try:
            d=json.loads(self.rfile.read(int(self.headers.get('Content-Length',0))))
            with lock:
                expire();a=d.get('action');t=d.get('token','');host=d.get('key')==KEY
                if a=='join':
                    name=str(d.get('name','')).strip()[:30]
                    if not name or S['phase']!='lobby':raise ValueError('Tilmelding er lukket eller navn mangler.')
                    t=secrets.token_urlsafe(18);S['players'][t]={'name':name,'score':0};save()
                elif a=='answer':
                    if t not in S['players'] or S['phase']!='open' or t in S['answers'] or d.get('index')!=S['index']:raise ValueError('Svaret kan ikke registreres.')
                    choice=d.get('choice'); bonus=d.get('bonus')
                    if type(bonus)!=int or not -1<=bonus<4:raise ValueError('Ugyldigt bonussvar.')
                    if type(choice)!=int or not 0<=choice<4:raise ValueError('Ugyldigt svar.')
                    correct=Q[S['index']]['correct']
                    points=0
                    if choice==correct:
                        points=1+int(not any(v['choice']==correct for v in S['answers'].values()))
                    points+=int(bonus==Q[S['index']]['bonus_correct'])
                    S['answers'][t]={'choice':choice,'bonus':bonus,'points':points};S['players'][t]['score']+=points;expire();save()
                elif a!='state':
                    if not host:raise ValueError('Værtsadgang kræves.')
                    phase=S['phase']
                    if a=='start' and phase=='lobby' and S['players']:S['phase']='listen'
                    elif a=='open' and phase=='listen':S.update(phase='open',deadline=0)
                    elif a=='close' and phase=='open':S['phase']='closed'
                    elif a=='next' and phase=='closed' and S['index']<len(Q)-1:
                        S.update(index=S['index']+1,phase='listen',answers={},deadline=0)
                    elif a=='reveal' and phase=='closed' and S['index']==len(Q)-1:S['phase']='reveal'
                    elif a=='board' and phase=='reveal':S['phase']='finish'
                    elif a=='reset':S.update(index=0,phase='lobby',deadline=0,players={},answers={})
                    else:raise ValueError('Handlingen er ikke mulig nu.')
                    save()
                self.send(dict(state=snapshot(t,host),token=t))
        except Exception as e:self.send({'error':str(e)},400)
if __name__=='__main__':
    port=int(os.environ.get('PORT','8765'))
    sock=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
    try:sock.connect(('192.0.2.1',80));ip=sock.getsockname()[0]
    except OSError:ip='127.0.0.1'
    finally:sock.close()
    print(f'VÆRT: http://{ip}:{port}/?view=host\nGÆSTER: http://{ip}:{port}/?view=player\nTV: http://{ip}:{port}/?view=screen',flush=True)
    ThreadingHTTPServer(('0.0.0.0',port),H).serve_forever()
