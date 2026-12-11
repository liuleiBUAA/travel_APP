"""老帖子的城市补上地名库标准名（幂等，启动时自动跑）。

以前发的帖子城市可能写成「福岡」「🔄 黄石大提顿环线」「冰岛（8天环线）」，
这里把对上的标准名（福冈 / 黄石 / 冰岛）追加进 cities 搜索字段；展示用的 route_json 不动。
"""
import json

from sqlalchemy import inspect, text


def standardize(cities_str: str, route_json: str) -> str:
    from services.place_service import resolve
    names = [x for x in (cities_str or "").split(",") if x]
    if not names:
        try:
            names = list(json.loads(route_json or "{}").get("cities") or [])
        except (ValueError, TypeError):
            names = []
    out = list(dict.fromkeys(names))
    for n in names:
        r = resolve(n)
        if r and r["zh"] not in out:
            out.append(r["zh"])
    return ",".join(out)


def migrate(engine):
    with engine.begin() as conn:
        if not inspect(conn).has_table("companions"):
            return 0
        cols = {row[1] for row in conn.execute(text("PRAGMA table_info(companions)"))}
        if not {"cities", "route_json"} <= cols:          # 很老的库还没有 cities 列，先不处理
            return 0
        rows = conn.execute(text("SELECT id, cities, route_json FROM companions")).fetchall()
        changed = 0
        for cid, cities, route_json in rows:
            new = standardize(cities, route_json)
            if new and new != (cities or ""):
                conn.execute(text("UPDATE companions SET cities = :c WHERE id = :i"), {"c": new, "i": cid})
                changed += 1
    if changed:
        print(f"✅ 老帖子城市补标准名：{changed} 条")
    return changed


if __name__ == "__main__":
    from database import engine
    migrate(engine)
