"""Idempotent SQLite migration: ledgers.base_currency 改成可空。

12-08 第一版建表时 base_currency 是 NOT NULL；后来改成「建账本不用选币种，第一笔账的币种就是基准」，
新建账本时这一列是空的。服务器上按第一版建过表的话，create_all 不会改已有表，新建账本就报 NOT NULL 错。
SQLite 不能直接改约束，只能按新结构重建表再把数据拷回去。init_db() 启动时自动调用。
"""
from sqlalchemy import inspect, text


def migrate(engine=None):
    if engine is None:
        from database import engine
    with engine.connect() as conn:
        if not inspect(conn).has_table('ledgers'):
            return
        cols = {row[1]: row for row in conn.execute(text('PRAGMA table_info(ledgers)'))}
        if 'base_currency' not in cols or not cols['base_currency'][3]:   # [3] = notnull
            return
        from models import Ledger
        conn.execute(text('BEGIN IMMEDIATE'))   # 改名、建新表、拷数据、删旧表在同一个事务里，中途失败整体回滚
        try:
            conn.execute(text('ALTER TABLE ledgers RENAME TO ledgers_old'))
            for (name,) in conn.execute(text("SELECT name FROM sqlite_master WHERE type='index' "
                                             "AND tbl_name='ledgers_old' AND sql IS NOT NULL")).fetchall():
                conn.execute(text(f'DROP INDEX IF EXISTS "{name}"'))
            Ledger.__table__.create(conn)
            conn.execute(text('INSERT INTO ledgers (id, name, base_currency, owner_id, invite_code, created_at) '
                              'SELECT id, name, base_currency, owner_id, invite_code, created_at FROM ledgers_old'))
            conn.execute(text('DROP TABLE ledgers_old'))
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    print('✅ ledgers.base_currency 已改成可空（新建账本不再报错）')


if __name__ == '__main__':
    migrate()
