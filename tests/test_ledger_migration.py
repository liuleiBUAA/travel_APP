"""服务器上按 12-08 第一版建的 ledgers 表 base_currency 是 NOT NULL，新建账本会报错；迁移后能建、老数据保留。"""
from sqlalchemy import create_engine, text

import models
from migrate_ledger_currency import migrate


def test_old_ledger_table_becomes_nullable(tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path}/old.db')
    with engine.begin() as c:
        c.execute(text('CREATE TABLE ledgers (id INTEGER PRIMARY KEY, name VARCHAR(50) NOT NULL, base_currency VARCHAR(3) NOT NULL, '
                       'owner_id INTEGER NOT NULL, invite_code VARCHAR(32) NOT NULL, created_at DATETIME)'))
        c.execute(text('CREATE UNIQUE INDEX ix_ledgers_invite_code ON ledgers (invite_code)'))
        c.execute(text("INSERT INTO ledgers VALUES (1, '冰岛', 'ISK', 2, 'abc', '2026-12-08 10:00:00')"))
    migrate(engine)
    migrate(engine)                     # 再跑一次不出错
    models.Base.metadata.create_all(engine)
    with engine.begin() as c:
        c.execute(text("INSERT INTO ledgers (name, base_currency, owner_id, invite_code) VALUES ('新账本', NULL, 3, 'xyz')"))
        rows = c.execute(text('SELECT id, name, base_currency, invite_code FROM ledgers ORDER BY id')).fetchall()
    assert [tuple(r) for r in rows] == [(1, '冰岛', 'ISK', 'abc'), (2, '新账本', None, 'xyz')]
