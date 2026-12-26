"""Update Growth (3) and Business (6) plan business/chatbot limits.

Revision ID: 2c8a4f1b9e01
Revises: 611f680d4225
Create Date: 2026-12-26 09:55:00.000000
"""

from alembic import op
import sqlalchemy as sa

revision = "2c8a4f1b9e01"
down_revision = "611f680d4225"
branch_labels = None
depends_on = None


def upgrade() -> None:
    plans = sa.table(
        "plans",
        sa.column("code", sa.String),
        sa.column("description", sa.String),
        sa.column("max_businesses", sa.Integer),
        sa.column("max_chatbots", sa.Integer),
    )
    op.execute(
        plans.update()
        .where(plans.c.code == "growth")
        .values(
            max_businesses=3,
            max_chatbots=3,
            description="Up to 3 businesses/chatbots, 1,000 AI replies/month, website widget, basic WhatsApp support, and lead capture.",
        )
    )
    op.execute(
        plans.update()
        .where(plans.c.code == "business")
        .values(
            max_businesses=6,
            max_chatbots=6,
            description="Up to 6 businesses/chatbots, 5,000 AI replies/month, Website + WhatsApp + Instagram, human takeover, team & analytics.",
        )
    )


def downgrade() -> None:
    plans = sa.table(
        "plans",
        sa.column("code", sa.String),
        sa.column("description", sa.String),
        sa.column("max_businesses", sa.Integer),
        sa.column("max_chatbots", sa.Integer),
    )
    op.execute(
        plans.update()
        .where(plans.c.code == "growth")
        .values(
            max_businesses=1,
            max_chatbots=1,
            description="1 business, 1 chatbot, 1,000 AI replies/month, website widget, basic WhatsApp support, and lead capture.",
        )
    )
    op.execute(
        plans.update()
        .where(plans.c.code == "business")
        .values(
            max_businesses=3,
            max_chatbots=3,
            description="Up to 3 chatbots, 5,000 AI replies/month, Website + WhatsApp + Instagram, human takeover, team & analytics.",
        )
    )
