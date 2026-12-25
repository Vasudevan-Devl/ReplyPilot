
# Versioned API

Prefix paths below with /api/v1. Use cookie sessions, same-origin requests and the X-ReplyPilot header set to 1 for writes. Import http://127.0.0.1:8000/openapi.json in Postman for request schemas. Use JSON except multipart uploads.

| Method | Relative path | Purpose |
|---|---|---|
| GET | /health | Database check |
| POST | /auth/register, /auth/login | Create session |
| GET | /auth/me | Current account |
| POST | /auth/refresh, /auth/logout | Rotate or revoke tokens |
| POST | /auth/forgot-password, /auth/reset-password | Recovery |
| POST | /auth/request-verification, /auth/verify-email | Email confirmation |
| POST | /auth/send-otp, /auth/verify-otp | 6-digit registration email OTP verification |
| GET, POST | /businesses | List or create |
| GET, PUT, DELETE | /businesses/{id} | View, replace or soft-delete |
| GET | /businesses/{id}/members | Team |
| POST | /knowledge/upload | Multipart file field named file |
| POST | /knowledge/manual | title and content |
| POST | /knowledge/website | url |
| GET | /knowledge/sources | Status, timestamps and counts |
| GET, DELETE | /knowledge/sources/{id} | Preview or delete |
| POST | /knowledge/sources/{id}/reprocess | Rebuild |
| POST | /knowledge/sources/{id}/retry | Reset attempts |

Knowledge requests require ?business_id=<UUID> and an owner or admin membership.

## AI
All routes below require an owner session and ?business_id=<UUID>.

| Method | Path | Purpose |
|---|---|---|
| GET, PUT | /api/v1/ai/assistant | Read or replace assistant settings |
| GET | /api/v1/ai/status | Check Qdrant reachability, Gemini configuration and eligible source count |
| POST | /api/v1/ai/test | Send question and optional session_id. Returns answer, outcome, handoff advice, references, retrieval scores, session_id, usage_id and usage |
| POST | /api/v1/ai/feedback | Save or revise a boolean helpful rating using usage_id |

## Website widget
Load /widget.js with data-bot-id set to the public widget UUID. See [widget guide](WIDGET.md). POST JSON to /api/v1/chat/{action}?bot_id=<UUID> from the exact verified origin. Browser credentials must be omitted.

| Public action | Payload |
|---|---|
| config | Empty object |
| session | Empty object. Returns a private visitor token |
| lead | token, name, and phone (saves pre-chat contact and lead) |
| history | token |
| message | token, text and a fresh UUID request_id. Reuse it only to retry the same message |
| feedback | token, message_id and boolean helpful |
| handoff | token and optional contact |

Use the existing signed-in session and ?business_id=<UUID> for dashboard requests under /api/v1/channels/website. Owners can GET settings, POST or PUT settings and POST /verify with an origin. Business members can GET /conversations, GET /conversations/{id} and POST /conversations/{id}/reply with text.

## Unified Inbox & Team (Phase 6)
All inbox and team endpoints use the authenticated session and ?business_id=<UUID> (except `/team/accept`).

| Method | Path | Purpose |
|---|---|---|
| GET | /api/v1/conversations | Filter by `q`, `status`, `agent`, `channel`, `day`, `offset` |
| GET | /api/v1/conversations/{id} | Conversation detail, contact profile, assignment, notes |
| GET | /api/v1/conversations/{id}/messages | Paginated messages (`before`) |
| POST | /api/v1/conversations/{id}/read | Update read position |
| POST | /api/v1/conversations/{id}/messages | Send agent reply (`request_id`, pauses AI) |
| POST | /api/v1/conversations/{id}/takeover | Pause AI and switch to human support |
| POST | /api/v1/conversations/{id}/resume-ai | Resume AI replies when assistant is enabled |
| POST | /api/v1/conversations/{id}/close, /reopen | Close or reopen conversation |
| POST | /api/v1/conversations/{id}/assign | Assign/unassign team member (owner/admin) |
| POST | /api/v1/conversations/{id}/notes | Add internal team-only note |
| PUT | /api/v1/conversations/{id}/labels | Update priority and tags |
| PUT | /api/v1/conversations/{id}/contact | Update contact profile |
| GET | /api/v1/contacts | Search business contacts |
| POST | /api/v1/team/invite | Create 24h one-time agent invite link (owner) |
| POST | /api/v1/team/accept | Accept invite token as authenticated user |
| DELETE | /api/v1/team/agents/{user_id} | Remove support agent from business (owner) |
| WS | /api/v1/events | Real-time notifications and typing indicators |

## Channels & WhatsApp (Phase 7)
| Method | Path | Purpose |
|---|---|---|
| GET | /api/v1/channels | Channel statuses and recent events (owner/admin) |
| GET | /api/v1/channels/whatsapp/oauth-url | Meta OAuth / Embedded Signup URL |
| POST | /api/v1/channels/whatsapp/connect | Verify via Graph API and store encrypted WhatsApp credentials |
| POST | /api/v1/channels/whatsapp/toggle | Enable or pause WhatsApp AI auto-replies |
| POST | /api/v1/channels/whatsapp/disconnect | Revoke stored WhatsApp credentials and disconnect |
| POST | /api/v1/conversations/{id}/template | Send approved WhatsApp template message |
| GET, POST | /webhooks/whatsapp | Meta webhook verification handshake and HMAC-signed events |
| GET | /api/v1/channels/instagram/oauth-url | Meta Instagram OAuth URL (owner/admin) |
| POST | /api/v1/channels/instagram/connect | Verify Professional account via Graph API and store encrypted token |
| POST | /api/v1/channels/instagram/toggle | Enable or pause Instagram AI auto-replies |
| POST | /api/v1/channels/instagram/disconnect | Revoke stored Instagram credentials and disconnect |
| GET, POST | /webhooks/instagram | Instagram webhook verification and HMAC-signed DM events |

## CRM, Analytics & Notifications (Phase 9)
| Method | Path | Purpose |
|---|---|---|
| GET, POST | /api/v1/leads | Filter/list or create leads (`?business_id=`) |
| PUT | /api/v1/leads/{id} | Update lead status, details, or assignment |
| GET, POST | /api/v1/leads/{id}/activities, /notes | View lead timeline or add follow-up note |
| GET | /api/v1/leads/export | Export CSV with formula sanitization |
| GET | /api/v1/unanswered | List unanswered AI questions |
| POST | /api/v1/unanswered/{id}/resolve, /dismiss | Convert to FAQ + queue indexing, or dismiss |
| GET, POST, DELETE | /api/v1/faqs | Manage business FAQs |
| GET | /api/v1/analytics/overview, /channels, /usage, /leads | Database-driven analytics (`today`, `7d`, `30d`, `custom`) |
| GET, POST | /api/v1/notifications, /notifications/read | In-app notifications feed and read status |
| GET, PUT | /api/v1/notifications/preferences | Per-user notification preferences |

## Billing & Subscriptions (Phase 10)
| Method | Path | Purpose |
|---|---|---|
| GET | /api/v1/billing/plans | List active subscription plans |
| GET | /api/v1/billing/subscription | Current subscription, monthly usage, and transactions (owner) |
| POST | /api/v1/billing/checkout | Switch to Free or create Razorpay/Cashfree order (owner) |
| POST | /api/v1/billing/verify | Verify Razorpay checkout signature server-side (owner) |
| POST | /api/v1/billing/cancel | Cancel paid renewal at period end (owner) |
| GET | /api/v1/billing/invoices/{tx_id} | Retrieve paid invoice details (owner) |
| POST | /api/v1/billing/webhook | HMAC-verified Razorpay/Cashfree payment webhook |

## Independent Platform Super Admin & Support
All `/admin/*` endpoints require an independent `PlatformAdmin` cookie session (`rp_admin_access`, JWT `aud="replypilot-admin"`, backed by `admin_sessions`). Customer user accounts cannot access `/admin/*`.

| Method | Path | Purpose |
|---|---|---|
| GET | /admin/login, /admin/ | Independent Platform Admin login and console UI |
| POST | /api/v1/admin/auth/login, /mfa/verify, /refresh, /logout | Platform Admin authentication, MFA challenge, and session management |
| GET, POST | /api/v1/admin/auth/me, /mfa/setup, /mfa/enable, /mfa/disable, /sessions | Admin profile, TOTP MFA configuration, and session revocation |
| GET, POST, PATCH | /api/v1/admin/admins, /admins/{id} | List or provision Platform Admins (owner role required to create/edit) |
| GET | /api/v1/admin/overview | Platform metrics, plan distribution, revenue, tickets, AI, DB & worker health |
| GET, POST, DELETE | /api/v1/admin/users, /users/{id}, /suspend, /activate | Search/filter users, inspect details, suspend, reactivate, anonymize/delete |
| GET, POST | /api/v1/admin/businesses, /businesses/{id}, /suspend, /reactivate | Inspect owner/team/subscription/channels, suspend, reactivate |
| GET, PUT | /api/v1/admin/plans, /plans/{id}, /subscriptions | Manage configurable pricing/limits and inspect all subscriptions |
| GET, POST | /api/v1/admin/payments, /{id}/invoice, /{id}/refund | Inspect transactions/webhooks, view invoices, issue verified provider refunds |
| GET, PATCH | /api/v1/admin/tickets, /tickets/{id} | Global ticket queue, staff assignment, replies, internal notes, SLA tracking |
| GET, PUT | /api/v1/admin/ai, /integrations, /health, /settings, /audit-logs, /enquiries | AI & channel telemetry (secrets masked), health, settings, immutable audit logs |
| GET, POST | /api/v1/support/tickets, /support/tickets/{id}/reply | Tenant-isolated customer ticket creation, public thread view, and follow-up replies |
| POST | /api/v1/public/contact | Submit public contact enquiry |
| PUT, POST, DELETE | /api/v1/auth/me, /auth/deactivate | Edit customer account name, deactivate, or delete account |
