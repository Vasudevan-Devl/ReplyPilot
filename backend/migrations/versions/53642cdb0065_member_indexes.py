"""member_indexes

Revision ID: 53642cdb0065
Revises: a902cc9fc789
Create Date: 2026-12-24 14:28:22.945724

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '53642cdb0065'
down_revision: Union[str, Sequence[str], None] = 'a902cc9fc789'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    for table,name in [('conversation_assignments','ix_assignment_member'),('conversation_reads','ix_reader_member')]:
        indexes=sa.inspect(op.get_bind()).get_indexes(table)
        match=next((i for i in indexes if i['column_names']==['business_id','user_id']),None)
        if match:
            op.execute(f"ALTER TABLE {table} RENAME INDEX `{match['name']}` TO `{name}`")
        else:
            op.create_index(name,table,['business_id','user_id'])


def downgrade() -> None:
    for table,name in [('conversation_assignments','ix_assignment_member'),('conversation_reads','ix_reader_member')]:
        op.execute(f"ALTER TABLE {table} RENAME INDEX `{name}` TO business_id_2")
