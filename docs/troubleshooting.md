# Troubleshooting

| Symptom | Check |
| --- | --- |
| Swagger, ReDoc or OpenAPI returns 404 | Confirm the documentation override is enabled for the isolated service and its image has been rebuilt. |
| Documentation returns 401 | Use the dedicated documentation login. Storefront access does not authenticate the documentation reference. |
| Documentation assets return 404 | Run the asset preparation step after `npm ci`, and check the read-only asset mount. |
| OpenAPI differs from an endpoint | Regenerate from the checked-out app and compare the source and running image versions. A frontend `/api` handler can use a different contract. |
| Postman request is skipped | Select the isolated environment. Enable fixture writes only for a synthetic account on the prescribed loopback ports. |
| Container or broker is unhealthy | Check the named project with `docker compose ps`, then consult [Monitoring](MONITORING.md) and [Resilience](RESILIENCE.md). |
| Load lab stops at startup | Check host RAM and review the safety measurements in [Load testing](LOAD_TESTING.md). |

Preserve the main database and volumes during diagnosis. Use
[Disaster recovery](DISASTER_RECOVERY.md) to restore a verified copy into
an isolated project when data consistency is in doubt.
