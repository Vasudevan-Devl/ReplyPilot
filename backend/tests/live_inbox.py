"""Real three-party test. Use a disposable development DB with the normal worker paused."""
import secrets,time,threading
from uuid import uuid4
from sqlalchemy import select,delete
from playwright.sync_api import sync_playwright,expect
import uvicorn,pymupdf
from backend.app.main import app
from backend.app.config import settings
from backend.app import worker,vectors
from backend.app.database import Session,engine
from .plans import set_plan
from backend.app.models import Audit,User,Business
from backend.app.widget_models import Thread,Message
from backend.app.ai_models import Usage
from examples.store.site import server

settings.origin='http://127.0.0.1:8128'
settings.smtp_host=''
site='http://localhost:8126'
vectors.collection='rp_inbox_'+uuid4().hex
name='Inbox QA '+uuid4().hex
people=[]
errors=[]
def signup(browser,label):
 page=browser.new_page(viewport={'width':1480,'height':940})
 page.on('pageerror',lambda e:errors.append(e.stack))
 page.set_default_timeout(15000)
 email=uuid4().hex+'@example.org'
 page.goto(settings.origin+'/#register')
 page.fill('[name=name]',label)
 page.fill('[name=email]',email)
 page.fill('[name=password]',secrets.token_urlsafe(22))
 page.click('form button')
 page.click('.banner a')
 user=page.request.get(settings.origin+'/api/v1/auth/me').json()
 assert user['email']==email
 people.append(user)
 return page

def exercise(browser):
 owner=signup(browser,'Mira Patel')
 agent=signup(browser,'Arun Kumar')
 owner.fill('[name=name]',name)
 owner.click('form button')
 owner.wait_for_selector('.banner')
 bid=owner.input_value('#switch')
 set_plan(engine,bid)
 owner.click('aside a[href="#team"]')
 owner.fill('[name=email]',people[1]['email'])
 owner.click('form button')
 agent.goto(owner.input_value('[name=invite]'))
 agent.get_by_text('Accept invitation',exact=True).click()
 expect(agent.locator('#live')).to_contain_text('Live')
 owner.click('aside a[href="#knowledge"]')
 with pymupdf.open() as doc:
  doc.new_page().insert_text((50,80),'The Indigo travel bag costs INR 749. Its warranty lasts 18 months.')
  owner.set_input_files('input[type=file]',dict(name='policy.pdf',mimeType='application/pdf',buffer=doc.tobytes()))
 owner.click('form button')
 expect(owner.locator('#sources')).to_contain_text('Queued')
 owner.click('aside a[href="#assistant"]')
 owner.check('input[name=enabled]')
 owner.click('form button')
 expect(owner.locator('#notice')).to_contain_text('Assistant settings saved')
 for i in range(4):assert worker.run_once(bid)
 owner.click('aside a[href="#website"]')
 owner.fill('[name=origins]',site)
 owner.fill('[name=title]','Indigo support')
 owner.check('[name=enabled]')
 owner.click('form button')
 snippet=owner.input_value('textarea[readonly]')
 owner.click('aside a[href="#inbox"]')
 expect(owner.locator('#live')).to_contain_text('Live')
 print('Owner and invited agent subscribed')
 with server(snippet) as shop:
  web=threading.Thread(target=shop.serve_forever,daemon=True)
  web.start()
  try:
   v=browser.new_page()
   v.on('pageerror',lambda e:errors.append(e.stack))
   v.goto(site)
   v.click('#open')
   v.fill('#lead-name','Priya Visitor')
   v.fill('#lead-phone','+91 98765 44332')
   v.click('#start-chat')
   expect(v.locator('[aria-label=Message]')).to_be_visible()
   def send(text):
    v.fill('[aria-label=Message]',text)
    with v.expect_response(lambda r:'/api/v1/chat/message?' in r.url and r.request.method=='POST',timeout=600000) as resp:
     v.click('[aria-label="Send message"]')
    assert resp.value.ok,resp.value.status
    return resp.value.json()['messages']
   rows=send('How much is the Indigo travel bag?')
   assert '749' in rows[-1]['text']
   print('AI before takeover:',rows[-1]['text'])
   expect(owner.locator('#chats button')).to_have_count(1,timeout=8000)
   owner.click('#chats button')
   expect(owner.locator('.messages')).to_contain_text('749')
   owner.select_option('#assign',people[1]['id'])
   agent.click('#chats button')
   expect(agent.locator('#assign')).to_have_value(people[1]['id'])
   expect(agent.locator('#assign')).to_be_disabled()
   owner.click('#edit summary')
   owner.fill('#edit [name=name]','Priya Rao')
   owner.fill('#edit [name=email]','priya@example.org')
   owner.click('#edit button')
   expect(agent.locator('.identity')).to_contain_text('Priya Rao')
   agent.fill('#note textarea','Check warranty terms privately')
   agent.click('#note button')
   expect(owner.locator('#notes')).to_contain_text('privately')
   agent.click('[data-action=takeover]')
   expect(owner.locator('[data-action=resume-ai]')).to_be_visible()
   expect(v.locator('#status')).to_contain_text('support team',timeout=7500)
   v.fill('[aria-label=Message]','Can you help?')
   expect(agent.locator('#typing')).to_contain_text('typing',timeout=3500)
   manual=send('Can you help?')
   assert manual[-1]['sender']=='visitor' and len(manual)==len(rows)+1
   expect(agent.locator('.messages')).to_contain_text('Can you help?')
   agent.fill('#composer textarea','Certainly. What else would you like to know?')
   expect(v.locator('#status')).to_contain_text('typing',timeout=3500)
   agent.click('#composer button')
   expect(v.locator('.msg.agent')).to_contain_text('Certainly',timeout=6000)
   assert 'privately' not in v.locator('#log').inner_text()
   print('Assignment, contact update, private note, typing and human-only reply passed')
   owner.click('[data-action=resume-ai]')
   expect(agent.locator('[data-action=takeover]')).to_be_visible()
   after=send('How long is the warranty on the Indigo travel bag?')
   assert after[-1]['sender']=='assistant' and '18' in after[-1]['text']
   print('AI after resume:',after[-1]['text'])
   expect(owner.locator('.messages')).to_contain_text('18')
   with Session() as db:
    for row in [rows[-1],after[-1]]:
     msg=db.get(Message,row['id'])
     log=db.get(Usage,msg.usage_id)
     assert log.business_id==bid and log.outcome=='website_answered'
     print([(u['operation'],u['total_tokens']) for u in log.calls])
   owner.screenshot(path='.local/inbox.png')
   for width in [820,390]:
    owner.set_viewport_size({'width':width,'height':844})
    if width==390:
     owner.click('.back')
     assert owner.evaluate('document.documentElement.scrollWidth<=innerWidth')
     owner.click('#chats button')
    assert owner.evaluate('document.documentElement.scrollWidth<=innerWidth')
    owner.click('#profileButton')
    expect(owner.locator('#summary')).to_contain_text('Priya Rao')
    owner.click('#hideProfile')
    owner.screenshot(path=f'.local/inbox-{width}.png')
   agent.click('[data-action=close]')
   expect(owner.locator('[data-action=reopen]')).to_be_visible()
   agent.click('[data-action=reopen]')
   expect(owner.locator('[data-action=takeover]')).to_be_visible()
   agent.click('aside a[href="#contacts"]')
   expect(agent.locator('#directory')).to_contain_text('Priya Rao')
   assert not errors,errors
   print('Responsive layout, close, reopen and directory passed with zero page errors')
  finally:
   shop.shutdown()
   web.join(5)

if __name__=='__main__':
 assert worker.configured() and settings.generation_model
 service=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=8128,log_level='warning'))
 thread=threading.Thread(target=service.run,daemon=True)
 thread.start()
 try:
  for _ in range(100):
   if service.started:break
   time.sleep(.05)
  assert service.started
  with sync_playwright() as p:
   browser=p.chromium.launch(channel='chrome',headless=True)
   try:exercise(browser)
   finally:browser.close()
 finally:
  service.should_exit=True
  thread.join(10)
  with Session.begin() as db:
   for u in people:
    assert db.get(User,u['id']).email==u['email']
    db.execute(delete(Audit).filter_by(actor=u['id']))
   db.execute(delete(Business).filter_by(name=name))
   for u in people:db.execute(delete(User).filter_by(id=u['id']))
  client=vectors.qdrant()
  if client.collection_exists(vectors.collection):client.delete_collection(vectors.collection)
  print('Test records and isolated collection cleaned up')
