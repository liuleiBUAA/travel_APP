"""Idempotent SQLite migration. No data deletion/backfill of contact consent.

Deployment: python backend/migrate_contact_quotas.py
Tests call migrate(engine) with a disposable DB, never the production engine.
"""
from sqlalchemy import inspect, text


def migrate(engine=None):
    if engine is None:
        from database import engine
    from models import ContactUnlock
    # A writer lock makes concurrent startup/migration safe as well as repeat runs.
    with engine.connect() as conn:
        conn.execute(text('BEGIN IMMEDIATE'))
        try:
            if inspect(conn).has_table('companions'):
                columns = {row[1] for row in conn.execute(text('PRAGMA table_info(companions)'))}
                if 'contact_consent' not in columns:
                    conn.execute(text('ALTER TABLE companions ADD COLUMN contact_consent BOOLEAN NOT NULL DEFAULT 0'))
            ContactUnlock.__table__.create(bind=conn, checkfirst=True)
            conn.commit()
        except Exception:
            conn.rollback()
            raise


if __name__ == '__main__':
    migrate()
    print('Contact quota migration complete; legacy consent remains false.')
