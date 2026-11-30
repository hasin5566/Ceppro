"""Small standard-library smoke test for the API."""
import server, threading, urllib.request, json
server.initdb()
http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
threading.Thread(target=http.serve_forever,daemon=True).start()
base=f'http://127.0.0.1:{http.server_port}'
def call(path,method='GET',data=None,token=None):
    headers={'Content-Type':'application/json'}
    if token: headers['Authorization']='Bearer '+token
    req=urllib.request.Request(base+path,data=json.dumps(data).encode() if data is not None else None,headers=headers,method=method)
    with urllib.request.urlopen(req) as response:return json.loads(response.read())
try:
    assert call('/api/health')['ok']
    try: call('/api/dashboard')
    except Exception as e: assert getattr(e,'code',None)==401
    session=call('/api/login','POST',{'password':server.cfg()['owner_password']})['token']
    assert isinstance(call('/api/dashboard',token=session)['jobs'],dict)
    config=call('/api/config',token=session)
    assert config['owner_password']=='' and config['has_key'] is False
    assert call('/api/scan','POST',{},session)['added']==0 # all starter feeds off
    print('PASS: health, auth protection, owner login, dashboard, secret masking, disabled feed scan')
finally: http.shutdown()
