# JebicksonShop Support Service

This lightweight FastAPI service owns support tickets, messages, read receipts, audit entries, and private attachment metadata. It uses the existing Redis and RabbitMQ services. Its PostgreSQL database and attachment volume are separate from customer, order, payment, and notification data.

## Configuration

Docker Compose reads these support settings from the repository root .env:

- ADMIN_USER_IDS: existing administrator UUIDs.
- SUPPORT_AGENT_USER_IDS: optional comma-separated support-agent UUIDs.
- SUPPORT_ALLOWED_ORIGINS: allowed browser origins for WebSockets, default http://localhost:3000.
- SECRET_KEY and ALGORITHM: the same JWT verification settings used by User Service.
- POSTGRES_USER and POSTGRES_PASSWORD: existing PostgreSQL settings.

For a host-run Next.js frontend, set SUPPORT_SERVICE_URL=http://localhost:8008 and NEXT_PUBLIC_SUPPORT_WS_URL=ws://localhost:8008 in frontend/.env.local. Set the same support-agent UUID list as SUPPORT_AGENT_USER_IDS in that file when agents need access to /admin/support. Existing administrators use the existing ADMIN_USER_IDS setting.

## Routes

Customer HTTP routes:

- GET /support/faqs
- POST /support/tickets
- GET /support/tickets?offset=0&limit=20
- GET /support/tickets/{ticket_id}
- GET and POST /support/tickets/{ticket_id}/messages
- POST /support/tickets/{ticket_id}/rating
- GET /support/tickets/{ticket_id}/attachments
- POST /support/tickets/{ticket_id}/attachments (multipart, maximum 5 MB)
- GET /support/attachments/{attachment_id}

Admin/support-agent HTTP routes:

- GET /admin/support/tickets?q=&status=&priority=&offset=0&limit=25
- GET /admin/support/tickets/{ticket_id}
- GET /admin/support/tickets/{ticket_id}/messages
- GET /admin/support/tickets/{ticket_id}/attachments
- GET /admin/support/tickets/{ticket_id}/audit
- PATCH /admin/support/tickets/{ticket_id} for assignment, status, priority, and internal notes
- POST /admin/support/tickets/{ticket_id}/messages
- GET /admin/support/agents and /admin/support/metrics

The WebSocket endpoint is /ws/support/tickets/{ticket_id}. It authenticates the existing HTTP-only store_access cookie, checks the session through User Service, checks the Origin, and then verifies ticket ownership or the support-agent allowlist. Chat messages are committed before acknowledgements; client_message_id is unique per ticket and sender. Reconnecting clients reload paginated history from the HTTP route.

## Start and migration

From the repository root, run docker compose up -d postgres-support support-service notification-service. On first start, Support Service runs Alembic revision 001_support_system. PostgreSQL records and attachment files live in the new postgres_support_data and support_attachments_data volumes. Do not remove either volume when restarting the application.
