# DeskFlow — IT Helpdesk & Ticket Management

DeskFlow is a small full-stack helpdesk application built with Python, Flask, SQLite, HTML, and CSS. It demonstrates a realistic support-ticket workflow: request intake, prioritisation, status updates, activity comments, filtering, and a small JSON API.

> **Portfolio project / local demo.** This is an early development build, not a production service. It includes basic authentication and role-based access, but has not had a production security review. Use fictional data only; do not expose it to the public internet or store sensitive support information.

## Features

- Create support tickets with requester, category, priority, and description.
- View a dashboard with status counts, search, status filtering, and 10-ticket pagination.
- Update ticket status and priority through a defined workflow.
- Add timestamped comments and automatic system events to a chronological ticket activity timeline.
- Record ticket creation, status changes, priority changes, and assignment changes with the acting user's name.
- Read ticket summaries through `GET /api/tickets`.
- SQLite schema with foreign keys and indexes.
- Email/password sign-in and sign-out with Werkzeug password hashing.
- Admin and Support Agent roles; admin-only user directory.
- Admin ticket assignment and reassignment to active Support Agents.
- Support Agents see and update only tickets assigned to them; Admins retain full ticket visibility.
- Ordered, versioned SQLite migrations recorded in `schema_migrations`; existing users and tickets are preserved when upgrading.
- CLI-provisioned accounts (public registration is disabled).
- Server-side validation, parameterised SQL, CSRF tokens, and basic browser security headers.
- Automated tests and a Python 3.10–3.13 GitHub Actions matrix.

## Quick start

```bash
python -m venv .venv
```

Activate the environment:

```powershell
# Windows PowerShell
.venv\Scripts\Activate.ps1
```

```bash
# macOS / Linux
source .venv/bin/activate
```

Install and initialise:

```bash
python -m pip install -e ".[test]"
flask --app deskflow init-db
flask --app deskflow create-user --name 'DeskFlow Admin' --email admin@example.com --role Admin
flask --app deskflow run --debug
```

Open `http://127.0.0.1:5000` and sign in with the account created by the CLI. The CLI securely prompts for a password (minimum 12 characters). Create Support Agent accounts by using `--role 'Support Agent'`.

The app currently has basic account authentication and role-gated admin pages. The `init-db` command applies any pending versioned migrations and records them in `schema_migrations`. It is still a local educational demo, not a production identity system. Set a stable, random `DESKFLOW_SECRET_KEY` environment variable before relying on persistent sessions.

## Run tests

```bash
python -m pytest -q
```

## Project structure

```text
deskflow/
  __init__.py             # app factory, routes, validation, database
  templates/              # server-rendered pages
  static/style.css        # responsive interface
  migrations/              # ordered, versioned schema upgrades
tests/                    # Flask integration tests
.github/workflows/ci.yml  # CI matrix
```

## API

`GET /api/tickets` returns a paginated JSON object with `items`, `pagination`, and `filters`. Supported query parameters are `page` (default `1`), `per_page` (default `10`, maximum `50`), `status` (one of the supported ticket statuses), and `q` (searches title and requester, up to 100 characters). The endpoint requires sign-in and applies the same visibility rules as the dashboard: Support Agents only see tickets assigned to them, while Admins see all tickets. Invalid parameters return a JSON `400` response. Ticket descriptions and comments are not included.

## Design notes

- SQLite is used to keep local setup simple and reproducible.
- SQL values are parameterised; dynamic SQL is limited to internally assembled filter clauses.
- Jinja autoescaping is enabled for rendered user-submitted text.
- POST forms require a session-bound CSRF token.
- The app binds to Flask's local development server by default. Do not deploy this development configuration as-is.

## Roadmap

- [x] Add basic authentication and Admin/Support Agent roles.
- [x] Add Admin ticket assignment and Support Agent ticket visibility controls.
- [x] Add pagination and deterministic sorting.
- [x] Add activity events for ticket creation, status, priority, and assignment changes.
- [ ] Add API tests and OpenAPI documentation if the API expands.
- [ ] Add deployment configuration only after production security review.

## License

MIT. See [LICENSE](LICENSE).
