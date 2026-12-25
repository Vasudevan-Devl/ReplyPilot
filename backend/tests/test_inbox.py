from .plans import set_plan
from .test_widget import widget
from .test_api import client,a,b,creds
from backend.app.models import Member
from backend.app.widget_models import Thread,Message
from backend.app import gemini,rag
from sqlalchemy.orm import Session
from sqlalchemy import select
from uuid import uuid4
import pytest

base='/api/v1/conversations'
def conversation(widget):
 c,p,bot,post=widget
 token=post('session').json()['token']
 assert post('message',dict(token=token,request_id=str(uuid4()),text='Need a quote')).status_code==200
 rows=c.get(base,params=p).json()
 assert rows['items'][0]['unread']==1,rows
 return base+'/'+rows['items'][0]['id'],token

def test_inbox(widget):
 c,p,bot,post=widget
 path,token=conversation(widget)
 assert c.post(path+'/resume-ai',params=p).status_code==409
 assert c.post(path+'/read',params=p,json={'position':1}).status_code==200
 assert not c.get(base,params=p|{'status':'unread'}).json()['items']
 assert c.put(path+'/contact',params=p,json=dict(name='Ann',phone='123',email='ann@example.org',notes='Call later')).status_code==200
 assert c.get('/api/v1/contacts',params=p|{'q':'Ann'}).json()[0]['phone']=='123'
 assert c.put(path+'/labels',params=p,json=dict(priority=True,tags='refund')).status_code==200
 assert c.get(base,params=p|dict(q='refund',status='priority')).json()['items']
 assert c.post(path+'/notes',params=p,json=dict(text='Team secret')).status_code==200
 assert 'Team secret' not in post('history',dict(token=token)).text
 data=dict(request_id=str(uuid4()),text='Checking')
 for _ in range(2):assert c.post(path+'/messages',params=p,json=data).status_code==200
 assert len(c.get(path+'/messages',params=p).json())==2
 assert c.post(path+'/close',params=p).status_code==200
 assert c.get(path,params=p).json()['status']=='closed'
 assert c.post(path+'/reopen',params=p).status_code==200
 c.put('/api/v1/ai/assistant',params=p,json={'enabled':True})
 c.post(path+'/resume-ai',params=p)
 assert post('message',dict(token=token,request_id=str(uuid4()),text='Question')).json()['messages'][-1]['sender']=='assistant'
 c.post(path+'/takeover',params=p)
 assert post('message',dict(token=token,request_id=str(uuid4()),text='Agent')).json()['messages'][-1]['sender']=='visitor'

def test_agent_security(widget):
 set_plan(widget[0].db, widget[1]["business_id"])
 c,p,bot,post=widget
 path,token=conversation(widget)
 outsider={**creds,'email':'elsewhere@example.org'}
 uid=c.post(a+'register',json=outsider).json()['id']
 other={'business_id':c.post(b,json={'name':'Two'}).json()['id']}
 for suffix in ('','/messages'):assert c.get(path+suffix,params=other).status_code==404
 assert c.post(path+'/takeover',params=other).status_code==404
 assert c.get('/api/v1/contacts',params=other).json()==[]
 c.post(a+'login',json=creds)
 assert c.post(path+'/assign',params=p,json=dict(user_id=uid)).status_code==422
 with Session(c.db) as db:
  db.add(Member(**p,user_id=uid,role='agent'));db.commit()
 assert c.post(path+'/assign',params=p,json=dict(user_id=uid)).status_code==200
 c.post(a+'login',json=outsider)
 assert c.get(base,params=p|dict(agent=uid)).json()['items'][0]['assigned']==uid
 assert c.post(path+'/assign',params=p,json=dict(user_id=None)).status_code==403
 assert c.post(path+'/messages',params=p,json=dict(request_id=str(uuid4()),text='Here')).status_code==200

def test_takeover_during_generation(widget,monkeypatch):
 c,p,bot,post=widget
 c.put('/api/v1/ai/assistant',params=p,json={'enabled':True})
 token=post('session').json()['token']
 def interrupted(*args):
  with Session(c.db) as db:
   t=db.scalar(select(Thread))
   assert t.sequence==1 and t.pending
   t.handoff=True;t.pending=None;db.commit()
  return dict(outcome='unanswered',answer='must never be sent')
 monkeypatch.setattr(rag,'answer',interrupted)
 result=post('message',dict(token=token,text='Help',request_id=str(uuid4()))).json()
 assert result['handoff'] and len(result['messages'])==1 and 'must never' not in str(result)

def test_realtime(widget):
 c,p,bot,post=widget
 path,token=conversation(widget)
 with c.websocket_connect(str(c.base_url).replace('http','ws',1).rstrip('/')+'/api/v1/events',headers={'origin':str(c.base_url).rstrip('/')}) as ws:
  ws.send_json(p)
  assert ws.receive_json()['event']=='ready'
  with c.websocket_connect('/api/v1/events',headers={'origin':'http://localhost:8126'}) as visitor:
   visitor.send_json(dict(bot_id=bot,token=token))
   assert visitor.receive_json()['event']=='ready'
   visitor.send_json(dict(event='typing'))
   assert ws.receive_json()['event']=='typing'
   post('message',dict(token=token,text='Waiting',request_id=str(uuid4())))
   assert ws.receive_json()['thread']==path.split('/')[-1]
   assert visitor.receive_json()==dict(event='changed',thread=None)


def test_invite_once_and_revoke(widget):
 set_plan(widget[0].db, widget[1]["business_id"])
 c,p,bot,post=widget
 mail='newagent@example.org'
 code=c.post('/api/v1/team/invite',params=p,json={'email':mail}).json()
 assert c.post('/api/v1/team/accept',json=code).status_code==404
 agent={**creds,'email':mail}
 user=c.post(a+'register',json=agent).json()
 assert c.post('/api/v1/team/accept',json=code).status_code==200
 assert c.post('/api/v1/team/accept',json=code).status_code==404
 assert c.get(base,params=p).status_code==200
 assert c.post('/api/v1/team/invite',params=p,json={'email':mail}).status_code==403
 c.post(a+'login',json=creds)
 assert c.delete('/api/v1/team/agents/'+user['id'],params=p).status_code==200
 c.post(a+'login',json=agent)
 assert c.get(base,params=p).status_code==404
