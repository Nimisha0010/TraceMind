from fastapi.testclient import TestClient
from main import app

def test_workflow(tmp_path,monkeypatch):
    monkeypatch.setenv('TRACEMIND_DB',str(tmp_path/'api.db'))
    c=TestClient(app)
    assert c.get('/api/v1/overview').status_code==401
    def login(name,password):
        r=c.post('/api/v1/login',json={'username':name,'password':password}); assert r.status_code==200; return {'Authorization':'Bearer '+r.json()['token']}
    a=login('alice','operator-demo-2026'); b=login('bob','approver-demo-2026')
    assert c.post('/api/v1/demo/cache_outage',headers=b).status_code==403
    r=c.post('/api/v1/demo/connection_leak',headers=a); assert r.status_code==200; assert r.json()['hypotheses'][0]['service']=='postgres'
    assert c.get('/api/v1/investigation',headers=a).json()['suspect']=='postgres'
    p=c.post('/api/v1/remediations',headers=a).json(); url='/api/v1/remediations/'+p['id']+'/approve'; body={'action_hash':p['hash']}
    assert c.post(url,headers=a,json=body).status_code==403
    assert c.post(url,headers=b,json={'action_hash':'wrong'}).status_code==409
    assert c.post(url,headers=b,json=body).json()['status']=='succeeded'
    assert c.post(url,headers=b,json=body).status_code==409
    assert c.get('/api/v1/overview',headers=a).json()['anomalies']=={}
    assert len(c.get('/api/v1/telemetry/postgres',headers=a).json())==70
    assert c.post('/api/v1/telemetry',headers=a,json={'service':'postgres','latency_ms':10,'error_rate':0,'saturation':.5}).status_code==202
    assert c.get('/api/v1/overview',headers=a).json()['mode']=='external'
