"""Idempotent SQLite migration: backfill companions.team_size for old posts.

team_size = 已有人数(男+女) + seeking.people_max（缺省 2）。只填 NULL，不覆盖队长改过的值。
init_db() 启动时自动调用；也可手动运行：python3 migrate_team_count.py
"""
import json

from sqlalchemy import inspect, text


def migrate(engine=None):
    if engine is None:
        from database import engine
    with engine.connect() as conn:
        conn.execute(text('BEGIN IMMEDIATE'))
        try:
            columns = ({row[1] for row in conn.execute(text('PRAGMA table_info(companions)'))}
                       if inspect(conn).has_table('companions') else set())
            if {'team_size', 'user_male_count', 'user_female_count', 'seeking'} <= columns:
                rows = conn.execute(text(
                    'SELECT id, user_male_count, user_female_count, seeking FROM companions WHERE team_size IS NULL'
                )).fetchall()
                for cid, male, female, seeking in rows:
                    try:
                        people_max = int(json.loads(seeking or '{}').get('people_max') or 2)
                    except (ValueError, TypeError, AttributeError):
                        people_max = 2
                    conn.execute(text('UPDATE companions SET team_size = :n WHERE id = :id'),
                                 {'n': (male or 0) + (female or 0) + people_max, 'id': cid})
            conn.commit()
        except Exception:
            conn.rollback()
            raise


if __name__ == '__main__':
    migrate()
    print('team_size backfill complete.')
