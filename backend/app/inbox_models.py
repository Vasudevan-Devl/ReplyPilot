from sqlalchemy import Index,Column,ForeignKeyConstraint,UniqueConstraint,String,Integer,Text
from .models import Record,ref

def thread_fk():
 return ForeignKeyConstraint(['business_id','conversation_id'],['conversations.business_id','conversations.id'],ondelete='CASCADE')
def member_fk():
 return ForeignKeyConstraint(['business_id','user_id'],['business_members.business_id','business_members.user_id'],ondelete='CASCADE')
class Contact(Record):
 __tablename__='contacts'
 __table_args__=(thread_fk(),UniqueConstraint('conversation_id'))
 business_id=ref('businesses')
 conversation_id=Column(String(36),nullable=False)
 name=Column(String(120),nullable=False,default='')
 email=Column(String(254),nullable=False,default='')
 phone=Column(String(40),nullable=False,default='')
 notes=Column(Text,nullable=False,default='')
class Assignment(Record):
 __tablename__='conversation_assignments'
 __table_args__=(thread_fk(),member_fk(),Index('ix_assignment_member','business_id','user_id'),UniqueConstraint('conversation_id'))
 business_id=ref('businesses')
 conversation_id=Column(String(36),nullable=False)
 user_id=Column(String(36),nullable=False)
class ReadPosition(Record):
 __tablename__='conversation_reads'
 __table_args__=(thread_fk(),member_fk(),Index('ix_reader_member','business_id','user_id'),UniqueConstraint('conversation_id','user_id'))
 business_id=ref('businesses')
 conversation_id=Column(String(36),nullable=False)
 user_id=Column(String(36),nullable=False)
 position=Column(Integer,nullable=False)
class Note(Record):
 __tablename__='conversation_notes'
 __table_args__=(thread_fk(),)
 business_id=ref('businesses')
 conversation_id=Column(String(36),nullable=False,index=True)
 author=Column(String(100),nullable=False)
 content=Column(Text,nullable=False)

from sqlalchemy import DateTime
class Invitation(Record):
 __tablename__='business_invitations'
 business_id=ref('businesses')
 digest=Column(String(64),nullable=False,unique=True)
 email=Column(String(254),nullable=False)
 expires=Column(DateTime,nullable=False)
