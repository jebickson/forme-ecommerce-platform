# JebicksonShop developer documentation

Use the [getting started guide](getting-started.md) for local installation,
the [architecture diagrams](ARCHITECTURE.md) for service boundaries, and the
[API reference](api/index.md) for direct FastAPI contracts and Postman examples.

The storefront is a Next.js application with eight FastAPI services. Each
domain owns its data. PostgreSQL handles durable business records, Redis
handles cart state, selected caches and chat fan-out, and RabbitMQ carries
durable events. Razorpay and the selected email provider are separate from
local Mailpit and checkout fixtures.

- [Database ownership](database/index.md)
- [Security configuration](SECURITY.md)
- [Testing and deployment](CICD.md)
- [Monitoring](MONITORING.md)
- [Backup and disaster recovery](DISASTER_RECOVERY.md)
- [Troubleshooting](troubleshooting.md)
