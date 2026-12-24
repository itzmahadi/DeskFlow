# DeskFlow development plan

## Milestone 1 — working local MVP

- [x] Flask application factory and SQLite database.
- [x] Ticket creation, dashboard, search, and status filter.
- [x] Priority and status updates.
- [x] Ticket activity comments.
- [x] Read-only JSON summary endpoint.
- [x] CSRF validation, server-side input validation, parameterised SQL, security headers.
- [x] Automated integration tests and CI matrix.

## Milestone 2 — reliability and data design

- [x] Add pagination and deterministic sorting.
- [x] Add ticket event history for creation, status, priority, and assignment changes.
- [x] Add ordered, versioned SQLite migrations.
- [x] Preserve existing ticket and user data during schema upgrades.
- [x] Test fresh database setup, legacy database upgrades, and repeated migration runs.

## Milestone 3 — identity and permissions

- [x] Add password-hashed accounts and CLI account provisioning.
- [x] Add Admin and Support Agent roles.
- [x] Enforce ticket visibility and permissions on protected routes.
- [x] Add login/logout and account tests.
- [ ] Review session expiry, account deactivation, and password policy.

## Milestone 4 — API and security hardening

- [ ] Add API pagination and dedicated API authorization tests.
- [ ] Add rate limiting and login-abuse protections.
- [ ] Review CSRF, session cookie settings, headers, and error handling.
- [ ] Add audit-focused tests for authorization boundaries.

## Milestone 5 — portfolio release

- [ ] Add screenshots and an architecture diagram.
- [ ] Verify clean installation and upgrade instructions on Windows and Linux.
- [ ] Complete a security and privacy review.
- [ ] Publish a tagged release only after CI passes.

## Scope boundary

Use synthetic data only. DeskFlow is an educational local demo, not a production helpdesk. Do not claim production readiness until deployment hardening, operational logging, account lifecycle controls, and a security review are complete.
