"""Idempotent SQLite migration: companions.flex_before_days / flex_after_days（出发时间区间）。
init_db() 启动时自动调用；老帖两列为空，读取时回退到 flexibility_days。"""
from sqlalchemy import inspect, text


def migrate(engine=None):
    if engine is None:
        from database import engine
    with engine.connect() as conn:
        conn.execute(text('BEGIN IMMEDIATE'))
        try:
            if inspect(conn).has_table('companions'):
                cols = {row[1] for row in conn.execute(text('PRAGMA table_info(companions)'))}
                for col in ('flex_before_days', 'flex_after_days'):
                    if col not in cols:
                        conn.execute(text(f'ALTER TABLE companions ADD COLUMN {col} INTEGER'))
            conn.commit()
        except Exception:
            conn.rollback()
            raise


if __name__ == '__main__':
    migrate()
    print('date window columns ready.')
