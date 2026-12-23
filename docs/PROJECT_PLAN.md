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
- [ ] Add database migration strategy.
- [x] Expand edge-case and API tests for pagination and role-scoped dashboard metrics.

## Milestone 3 — identity and permissions

- [ ] Add password-hashed accounts.
- [ ] Add requester and support-agent roles.
- [ ] Enforce authorisation on every state-changing route.
- [ ] Add login/logout and account tests.

## Milestone 4 — portfolio release

- [ ] Add screenshots and architecture diagram.
- [ ] Review security and privacy limitations.
- [ ] Verify clean installation and deployment instructions.
- [ ] Publish a tagged release only after CI passes.

## Scope boundary

Use synthetic data only. Do not claim the project is production-ready until authentication, authorisation, deployment hardening, operational logging, and a security review are complete.
