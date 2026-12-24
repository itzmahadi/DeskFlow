"""Add optional Support Agent assignment to tickets."""


def upgrade(db):
    columns = {row["name"] for row in db.execute("PRAGMA table_info(tickets)")}
    if "assigned_to" not in columns:
        db.execute("ALTER TABLE tickets ADD COLUMN assigned_to INTEGER REFERENCES users(id)")
    db.execute("CREATE INDEX IF NOT EXISTS idx_tickets_assigned_to ON tickets(assigned_to)")
