"""Tenant-scoped change notifications. Clients re-fetch data through authorized routes."""
import asyncio,time,threading
import anyio
from uuid import UUID
from fastapi import APIRouter,WebSocket,WebSocketDisconnect,HTTPException
from starlette.concurrency import run_in_threadpool
from sqlalchemy import select
from .auth import current,digest,dbdep
from .businesses import tenant
from .models import Business,now
from .widget_models import Thread,Widget
from .config import settings

router=APIRouter()
listeners={}
mutex=threading.Lock()

def notify(bid,tid,event='changed',audience='both'):
 with mutex:targets=list(listeners.items())
 for queue,(business,thread,loop) in targets:
  if bid!=business or (thread and (thread!=tid or audience=='team')) or (not thread and audience=='visitor'):continue
  def offer(q=queue,msg={'event':event,'thread':None if thread else tid}):
   if not q.full():q.put_nowait(msg)
  if not loop.is_closed():loop.call_soon_threadsafe(offer)

def authorize(socket,hello,db):
 try:
  origin=socket.headers.get('origin')
  if 'business_id' in hello:
   if origin!=settings.origin:raise HTTPException(403)
   user=current(socket,db)
   business,_=tenant(str(UUID(hello['business_id'])),user,db)
   return business.id,None
  token=hello.get('token','')
  if not origin or not 40<=len(token)<=70:raise HTTPException(403)
  row=db.execute(select(Thread,Widget).join(Widget,Thread.widget_id==Widget.id).join(Business,Business.id==Thread.business_id).where(
    Thread.token_hash==digest(token),Thread.widget_id==str(UUID(hello['bot_id'])),Thread.origin==origin,Thread.expires>now(),Business.deleted_at.is_(None),Business.suspended_at.is_(None),Widget.business_id==Thread.business_id)).first()
  if not row or not row.Widget.config['enabled'] or origin not in row.Widget.verified:raise HTTPException(403)
  return row.Thread.business_id,row.Thread.id
 finally:db.close()

@router.websocket('/events')
async def stream(socket:WebSocket,db=dbdep):
 await socket.accept()
 queue=asyncio.Queue(maxsize=50)
 tasks=set()
 try:
  hello=await asyncio.wait_for(socket.receive_json(),8)
  if not isinstance(hello,dict):raise ValueError()
  bid,tid=await run_in_threadpool(authorize,socket,hello,db)
  with mutex:listeners[queue]=(bid,tid,asyncio.get_running_loop())
  await socket.send_json({'event':'ready'})
  next_check=time.monotonic()+45
  typing=0
  reader=asyncio.create_task(socket.receive_json())
  writer=asyncio.create_task(queue.get())
  tasks={reader,writer}
  while True:
   done,_=await asyncio.wait(tasks,timeout=20,return_when=asyncio.FIRST_COMPLETED)
   if time.monotonic()>=next_check:
    await run_in_threadpool(authorize,socket,hello,db)
    next_check=time.monotonic()+45
   if not done:await socket.send_json({'event':'ping'})
   if reader in done:
    payload=reader.result()
    if isinstance(payload,dict) and payload.get('event')=='typing' and time.monotonic()>typing:
     typing=time.monotonic()+1
     notify(bid,tid or str(UUID(payload['thread'])),'typing','team' if tid else 'visitor')
    tasks.remove(reader)
    reader=asyncio.create_task(socket.receive_json())
    tasks.add(reader)
   if writer in done:
    await socket.send_json(writer.result())
    tasks.remove(writer)
    writer=asyncio.create_task(queue.get())
    tasks.add(writer)
 except (WebSocketDisconnect,RuntimeError):pass
 except (KeyError,ValueError,TypeError,AttributeError,HTTPException,asyncio.TimeoutError):
  await socket.close(code=1008)
 finally:
  with mutex:listeners.pop(queue,None)
  for task in tasks:task.cancel()
  if tasks:
   with anyio.CancelScope(shield=True):
    await asyncio.gather(*tasks,return_exceptions=True)
