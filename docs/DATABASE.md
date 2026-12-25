# Storage

XAMPP MariaDB 10.11.20 serves replypilot_db over loopback using PyMySQL and utf8mb4. Run Alembic from the repository root.

- 278e0383d814 creates users, hashed tokens, businesses, memberships and audit logs.
- a6d6a7961705 adds knowledge sources and tenant-constrained chunks.
- 1933a2672f62 adds retry scheduling, failure reasons and a vector destination fingerprint.

The SQL worker locks one stage using FOR UPDATE SKIP LOCKED. Connection loss rolls back uncommitted work. Failures retry after two and four seconds, then require manual retry. Vector cleanup precedes SQL deletion. These operations span two services and can require a retry after interruption. Business deletion is soft.

Migration 84b862a55c4e adds ai_assistants, ai_sessions, ai_usage_logs, ai_feedback and indexed_model on knowledge_sources. Conversation history is scoped to the business and owner, and usage and feedback use composite tenant constraints.

Migration f7acf0fdfc51 creates website_widgets, conversations and messages. Composite tenant keys bind each thread to its website widget and each message to its conversation. Visitor tokens are stored as digests. Sequence numbers and per-thread request IDs enforce message order and duplicate suppression.

Migrations a902cc9fc789, 53642cdb0065 and a6a91cced9d2 add contacts, conversation_assignments, conversation_reads, conversation_notes, business_invitations, and conversation/message inbox columns (`pending`, `closed`, `priority`, `tags`, `author`) with tenant-scoped foreign keys and member indexes.

Migration 43810c651d31 adds `channels`, `channel_credentials`, `channel_events`, and `webhook_events`, makes `conversations.widget_id` and `token_hash` nullable for non-website channels, and adds channel/delivery/media metadata columns to `conversations` and `messages`.

Migration a2767c899793 adds `leads`, `lead_activities`, `unanswered_questions`, `faqs`, `analytics_daily`, `notifications`, and `notification_preferences`.

Migration 5a468b3415e5 adds `plans`, `subscriptions`, `payment_transactions`, and `usage_records`.

Migration 4afb0c961637 adds `support_tickets`, `users.is_super_admin`, and `businesses.suspended_at`.

Migration ca102eab1391 adds `public_enquiries` for public contact form submissions.

Migration 2626ca64d086 introduces independent platform administration tables (`platform_admins`, `admin_sessions`, `admin_audit_logs`, `platform_settings`, `worker_heartbeats`, `support_ticket_messages`) and adds refund tracking (`refund_id`, `refund_amount_paise`, `refunded_at`) to `payment_transactions` plus SLA/assignment columns (`assigned_admin_id`, `first_response_at`, `resolved_at`) to `support_tickets`. Existing `users` with `is_super_admin = 1` are migrated into `platform_admins` with `role='owner'` without deleting customer records.
