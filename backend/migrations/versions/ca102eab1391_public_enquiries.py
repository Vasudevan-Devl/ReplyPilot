"""Store public enquiries for the support panel."""

from alembic import op
import sqlalchemy as sa

revision = "ca102eab1391"
down_revision = "4afb0c961637"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "public_enquiries",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("company", sa.String(120), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
    )


def downgrade():
    op.drop_table("public_enquiries")
