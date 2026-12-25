from typing import Literal
from uuid import UUID
from datetime import date, timedelta
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, ConfigDict,EmailStr
from sqlalchemy import select,func,or_,and_
from .widget import team_thread,commit_event,append,contact_for,Reply
from .auth import auth, dbdep
from .businesses import tenant,require
from .models import User,Member,Audit,now
from .widget_models import Thread,Message
from .inbox_models import Assignment,Contact,ReadPosition,Note
from . import ai, billing

router=APIRouter()
scoped=Depends(tenant)
thread=Depends(team_thread)
def stamp(t):return t.isoformat()+'Z'
def profile(c,t):
 return dict(id=c.id if c else None,conversation_id=t.id,name=c.name if c else '',email=c.email if c else '',phone=c.phone if c else '',notes=c.notes if c else '',provided=t.contact,first=stamp(t.created_at),last=stamp(t.updated_at),channel=t.channel)
def item(t,c,assigned):
 return dict(id=t.id,contact=profile(c,t),assigned=assigned,origin=t.origin,channel=t.channel,priority=t.priority,tags=t.tags,status='closed' if t.closed else 'human' if t.handoff else 'ai',pending=bool(t.pending),sequence=t.sequence,updated=stamp(t.updated_at),expired=t.expires<=now())
def assignment(db,t):return db.scalar(select(Assignment).filter_by(business_id=t.business_id,conversation_id=t.id))
def audit(db,t,user,action):
 db.add(Audit(actor=user.id,business_id=t.business_id,action='inbox.'+action))
 t.updated_at=now()
 commit_event(db,t)
 return {'ok':True}

@router.get('/conversations')
def conversations(ctx=scoped,db=dbdep,q:str=Query('',max_length=120),status:str='',agent:str='',channel:str='',day:date|None=None,offset:int=Query(0,ge=0)):
 b,m=ctx
 unread=select(func.count(Message.id)).where(Message.conversation_id==Thread.id,Message.business_id==b.id,Message.sender=='visitor',Message.position>func.coalesce(ReadPosition.position,0)).correlate(Thread,ReadPosition).scalar_subquery()
 from sqlalchemy.orm import aliased
 last=aliased(Message)
 query=(select(Thread,Contact,Assignment.user_id,unread,last.content)
 .outerjoin(Contact,Contact.conversation_id==Thread.id)
 .outerjoin(Assignment,Assignment.conversation_id==Thread.id)
 .outerjoin(ReadPosition,and_(ReadPosition.conversation_id==Thread.id,ReadPosition.user_id==m.user_id))
 .outerjoin(last,and_(last.conversation_id==Thread.id,last.position==Thread.sequence))
 .where(Thread.business_id==b.id,or_(Thread.sequence>0,Contact.id!=None)))
 filters={'open':~Thread.closed,'closed':Thread.closed,'human':and_(Thread.handoff,~Thread.closed),'ai':and_(~Thread.handoff,~Thread.closed),'priority':Thread.priority,'unread':unread>0,'assigned':Assignment.id!=None}
 if status in filters:query=query.where(filters[status])
 if agent:query=query.where(Assignment.id==None if agent=='none' else Assignment.user_id==agent)
 if channel:query=query.where(Thread.channel==channel)
 if day:query=query.where(Thread.updated_at>=day,Thread.updated_at<day+timedelta(days=1))
 if q:
  match=select(Message.id).where(Message.conversation_id==Thread.id,Message.business_id==b.id,Message.content.contains(q,autoescape=True)).exists()
  query=query.where(or_(match,*[col.contains(q,autoescape=True) for col in (Contact.name,Contact.email,Contact.phone,Thread.contact,Thread.tags,Thread.id)]))
 rows=db.execute(query.order_by(Thread.updated_at.desc(),Thread.id).offset(offset).limit(41)).all()
 return dict(items=[item(t,c,a)|dict(unread=n,preview=(text or 'Support requested')[:140]) for t,c,a,n,text in rows[:40]],more=len(rows)>40)

@router.get('/contacts')
def contacts(ctx=scoped,db=dbdep,q:str=Query('',max_length=120),offset:int=Query(0,ge=0)):
 query=select(Contact,Thread).join(Thread,Thread.id==Contact.conversation_id).where(Contact.business_id==ctx[0].id,Thread.business_id==ctx[0].id)
 if q:query=query.where(or_(*[col.contains(q,autoescape=True) for col in (Contact.name,Contact.email,Contact.phone,Thread.contact,Thread.id)]))
 return [profile(c,t) for c,t in db.execute(query.order_by(Thread.updated_at.desc(),Thread.id).limit(40).offset(offset))]

@router.get('/conversations/{thread_id}')
def detail(t=thread,db=dbdep):
 c=db.scalar(select(Contact).filter_by(business_id=t.business_id,conversation_id=t.id))
 a=assignment(db,t)
 notes=db.scalars(select(Note).filter_by(business_id=t.business_id,conversation_id=t.id).order_by(Note.created_at.desc()).limit(50))
 return item(t,c,a.user_id if a else None)|dict(notes=[dict(author=n.author,text=n.content,at=stamp(n.created_at)) for n in notes],enabled=ai.config(db,t.business_id).enabled)

@router.get('/conversations/{thread_id}/messages')
def messages(t=thread,db=dbdep,before:int=Query(2147483647,ge=1)):
 rows=db.scalars(select(Message).filter_by(business_id=t.business_id,conversation_id=t.id).where(Message.position<before).order_by(Message.position.desc()).limit(100)).all()
 return [dict(id=m.id,position=m.position,text=m.content,sender=m.sender,author=m.author,helpful=m.helpful,delivery_status=m.delivery_status,status_error=m.status_error,media_type=m.media_type,at=stamp(m.created_at)) for m in reversed(rows)]

class Seen(BaseModel):position:int=Field(ge=0)
@router.post('/conversations/{thread_id}/read')
def read(data:Seen,t=thread,user=auth,db=dbdep):
 row=db.scalar(select(ReadPosition).filter_by(business_id=t.business_id,conversation_id=t.id,user_id=user.id))
 if not row:
  row=ReadPosition(business_id=t.business_id,conversation_id=t.id,user_id=user.id,position=0)
  db.add(row)
 row.position=max(row.position,min(t.sequence,data.position))
 db.commit()
 return {'position':row.position}

class Send(Reply):request_id:UUID
@router.post('/conversations/{thread_id}/messages')
def send(data:Send,t=thread,user=auth,db=dbdep):
 if t.closed:raise HTTPException(409,'Reopen the conversation before sending a reply.')
 if t.expires<=now():
  if t.channel=='whatsapp':raise HTTPException(409,'24-hour WhatsApp customer service window expired. Send an approved template message or wait for a customer reply.')
  if t.channel=='instagram':raise HTTPException(409,'24-hour Instagram messaging window expired. Wait for the customer to send a new message.')
  raise HTTPException(409,'Reopen the conversation or check visitor expiry.')
 rid=str(data.request_id)
 if db.scalar(select(Message.id).filter_by(conversation_id=t.id,business_id=t.business_id,request_id=rid)):return {'ok':True}
 out_id=None
 if t.channel=='whatsapp':
  from . import channels
  out_id=channels.send_whatsapp_reply(db,t,data.text)
 elif t.channel=='instagram':
  from . import channels
  out_id=channels.send_instagram_reply(db,t,data.text)
 t.handoff=True
 t.pending=None
 msg=append(db,t,'agent',data.text,rid,author=user.name)
 if out_id:
  msg.external_message_id=out_id
  msg.delivery_status='sent'
 return audit(db,t,user,'reply')

class TemplateSend(BaseModel):
 model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
 template_name:str=Field(min_length=1,max_length=120)
 language_code:str=Field(default='en_US',min_length=2,max_length=20)
 request_id:UUID
@router.post('/conversations/{thread_id}/template')
def send_template(data:TemplateSend,t=thread,user=auth,db=dbdep):
 if t.channel!='whatsapp':raise HTTPException(422,'Templates are only supported on WhatsApp conversations.')
 rid=str(data.request_id)
 if db.scalar(select(Message.id).filter_by(conversation_id=t.id,business_id=t.business_id,request_id=rid)):return {'ok':True}
 from . import channels
 out_id=channels.send_whatsapp_template(db,t,data.template_name,data.language_code)
 t.closed=False
 t.handoff=True
 t.pending=None
 msg=append(db,t,'agent',f'[Template: {data.template_name}]',rid,author=user.name)
 msg.external_message_id=out_id
 msg.delivery_status='sent'
 return audit(db,t,user,'template')

@router.post('/conversations/{thread_id}/takeover')
def takeover(t=thread,db=dbdep,user=auth):
 t.closed=False
 t.handoff=True
 t.pending=None
 return audit(db,t,user,'takeover')

@router.post('/conversations/{thread_id}/resume-ai')
def resume(t=thread,db=dbdep,user=auth):
 if not ai.config(db,t.business_id).enabled:raise HTTPException(409,'Enable the business assistant first.')
 t.closed=t.handoff=False
 t.pending=None
 return audit(db,t,user,'resume')

@router.post('/conversations/{thread_id}/close')
def close(t=thread,db=dbdep,user=auth):
 t.closed=True
 t.pending=None
 return audit(db,t,user,'close')

@router.post('/conversations/{thread_id}/reopen')
def reopen(t=thread,db=dbdep,user=auth):
 t.closed=False
 return audit(db,t,user,'reopen')

class Assignee(BaseModel):user_id:UUID|None
@router.post('/conversations/{thread_id}/assign')
def assign(data:Assignee,t=thread,ctx=scoped,db=dbdep,user=auth):
 require(ctx[1],'owner','admin')
 row=assignment(db,t)
 if data.user_id:
  billing.require_feature(db,t.business_id,"team")
  member=db.scalar(select(Member).join(User).where(Member.business_id==t.business_id,Member.user_id==str(data.user_id),User.active==True,Member.role.in_(['agent','admin','owner'])))
  if not member:raise HTTPException(422,'Choose an active member of this business.')
  if not row:
   row=Assignment(business_id=t.business_id,conversation_id=t.id)
   db.add(row)
  row.user_id=member.user_id
 elif row:db.delete(row)
 return audit(db,t,user,'assign')

@router.post('/conversations/{thread_id}/notes')
def note(data:Reply,t=thread,db=dbdep,user=auth):
 db.add(Note(business_id=t.business_id,conversation_id=t.id,content=data.text,author=user.name))
 return audit(db,t,user,'note')

class Labels(BaseModel):
 priority:bool
 tags:str=Field(max_length=240)
@router.put('/conversations/{thread_id}/labels')
def labels(data:Labels,t=thread,db=dbdep,user=auth):
 t.tags=data.tags.strip()
 t.priority=data.priority
 return audit(db,t,user,'labels')

class Edit(BaseModel):
 model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
 name:str=Field(max_length=120)
 email:EmailStr|Literal['']
 phone:str=Field(max_length=40)
 notes:str=Field(max_length=2000)
@router.put('/conversations/{thread_id}/contact')
def update(data:Edit,t=thread,db=dbdep,user=auth):
 c=contact_for(db,t)
 for key,value in data.model_dump().items():setattr(c,key,value)
 return audit(db,t,user,'contact')

from .inbox_models import Invitation
from .models import Business
from .auth import digest, Email, Code
from sqlalchemy import delete
import secrets

@router.post('/team/invite')
def invite(data:Email,ctx=scoped,db=dbdep):
 b,m=ctx
 require(m,'owner')
 billing.require_feature(db,b.id,"team")
 email=data.email.lower()
 if db.scalar(select(Member).join(User).where(User.email==email,Member.business_id==b.id)):
  raise HTTPException(409,'This person is already on the team.')
 db.execute(delete(Invitation).filter_by(business_id=b.id,email=email))
 token=secrets.token_urlsafe(32)
 db.add(Invitation(business_id=b.id,email=email,digest=digest(token),expires=now()+timedelta(hours=24)))
 db.commit()
 return dict(token=token)

@router.post('/team/accept')
def accept(data:Code,user=auth,db=dbdep):
 invite=db.scalar(select(Invitation).join(Business).where(Invitation.digest==digest(data.token),Invitation.email==user.email,Invitation.expires>now(),Business.deleted_at.is_(None),Business.suspended_at.is_(None)).with_for_update())
 if not invite:raise HTTPException(404,'This invitation is expired, already used or meant for another account.')
 bid=invite.business_id
 billing.require_feature(db,bid,"team")
 if not db.scalar(select(Member).filter_by(business_id=bid,user_id=user.id)):
  db.add(Member(business_id=bid,user_id=user.id,role='agent'))
 db.add(Audit(business_id=bid,actor=user.id,action='team.joined'))
 db.delete(invite)
 db.commit()
 return dict(business_id=bid,user_id=user.id)

@router.delete('/team/agents/{user_id}')
def remove_agent(user_id:UUID,ctx=scoped,db=dbdep):
 b,m=ctx
 require(m,'owner')
 agent=db.scalar(select(Member).filter_by(business_id=b.id,user_id=str(user_id),role='agent').with_for_update())
 if not agent:raise HTTPException(404,'Agent unavailable.')
 db.delete(agent)
 db.add(Audit(business_id=b.id,actor=m.user_id,action='team.removed_agent'))
 db.commit()
 return {'ok':True}
