# Deployment infrastructure

The root Compose file defines the local application. The production overlay supplies a private database network, Caddy HTTPS, same-origin web/API access and the authenticated MCP route. The backup helper captures PostgreSQL and the artifact volume, encrypts the bundle and restores into fresh Compose volumes.

See the [deployment runbook](../docs/deployment.md) for host configuration, smoke checks, encrypted backups and rollback.
