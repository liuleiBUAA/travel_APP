"""全球地名库：把用户说的地名对上标准地点，并按远近给两个帖子的目的地打分。

数据：travel_guide/data/geo/places.json（scripts/build_places.py 生成，GeoNames + 攻略目的地）。
全部是代码规则，不用大模型：大模型只负责从话里摘出「福冈」这两个字。
"""
import json
import math
import re
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / "travel_guide/data/geo/places.json"
NEAR_KM = 150          # 两地相距多少公里以内算「离得很近」
REGION_KM = 300        # 北海道、九州这类大区：中心 300 公里内都算在区里
SCORE_SAME, SCORE_NEAR, SCORE_COUNTRY = 1.0, 0.7, 0.4


@lru_cache(maxsize=1)
def _index():
    d = json.loads(DATA.read_text(encoding="utf-8"))
    by_alias = {}
    for p in d["places"]:
        for a in p["aliases"]:
            by_alias.setdefault(a, []).append(p)
    for lst in by_alias.values():           # 重名时人口多的在前（「白河」先给日本的白河市）
        lst.sort(key=lambda p: (not p.get("ours"), -p["pop"]))
    country_by_name = {}
    for c in d["countries"].values():
        country_by_name[c["zh"]] = c
    return by_alias, country_by_name, d["countries"]


def resolve(name: str):
    """地名 → {"kind":"place", zh, cc, country, lat, lng} 或 {"kind":"country", zh, cc}；对不上返回 None。
    帖子里的城市常是攻略目的地名（「🔄 黄石大提顿环线」「冰岛（8天环线）」「挪威·南部峡湾经典」），
    整串对不上时，按 / · （ 拆开逐段找，再找名字里包含的已知地名（最长的优先）。"""
    name = re.sub(r"^🔄\s*", "", (name or "").strip())
    if not name:
        return None
    hit = _resolve_exact(name)
    if hit:
        return hit
    for part in re.split(r"[/·（(，,、]", name):
        hit = _resolve_exact(part.strip())
        if hit:
            return hit
    by_alias, country_by_name, _ = _index()
    for a in sorted((a for a in list(by_alias) + list(country_by_name) if len(a) >= 2 and a in name), key=len, reverse=True):
        return _resolve_exact(a)
    return None


def _resolve_exact(name: str):
    if not name:
        return None
    by_alias, country_by_name, countries = _index()
    if name in country_by_name:
        c = country_by_name[name]
        return {"kind": "country", "zh": c["zh"], "cc": c["cc"]}
    hits = by_alias.get(name)
    if not hits:
        return None
    p = hits[0]
    return {"kind": "place", "zh": p["zh"], "cc": p["cc"], "country": countries.get(p["cc"], {}).get("zh", ""),
            "lat": p["lat"], "lng": p["lng"], "region": p.get("region", False)}


def suggest(prefix: str, limit: int = 8):
    """输入补全：以 prefix 开头的地名，人口多的在前；国家排最前。"""
    prefix = (prefix or "").strip()
    if not prefix:
        return []
    by_alias, country_by_name, countries = _index()
    out = [{"zh": c["zh"], "sub": "国家"} for n, c in country_by_name.items() if n.startswith(prefix)][:3]
    seen = {o["zh"] for o in out}
    cands = []
    for a, lst in by_alias.items():
        if a.startswith(prefix):
            p = lst[0]
            if p["zh"] not in seen and p["zh"].startswith(prefix):
                seen.add(p["zh"])
                cands.append(p)
    cands.sort(key=lambda p: (len(p["zh"]), -p["pop"]))
    out += [{"zh": p["zh"], "sub": countries.get(p["cc"], {}).get("zh", "")} for p in cands]
    return out[:limit]


def km(a, b) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (a["lat"], a["lng"], b["lat"], b["lng"]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def match(want: list, theirs: list):
    """我要去的地方 vs 对方帖子的城市 → (分数, 一句理由)。0 分表示没关系。"""
    best = (0.0, "")
    mine = [r for r in (resolve(x) for x in want) if r]
    other = [(x, resolve(x)) for x in theirs]
    for a in mine:
        for raw, b in other:
            if b is None:
                if raw == a["zh"]:
                    best = max(best, (SCORE_SAME, f"你们都去{a['zh']}"))
                continue
            if a["zh"] == b["zh"]:
                best = max(best, (SCORE_SAME, f"你们都去{a['zh']}"))
            elif a["kind"] == b["kind"] == "place" and a["cc"] == b["cc"] and (a["region"] or b["region"]) \
                    and km(a, b) <= REGION_KM:
                big, small = (a, b) if a["region"] else (b, a)
                best = max(best, (SCORE_NEAR, f"Ta 去{b['zh']}，都在{big['zh']}" if big is a else f"Ta 去{b['zh']}，{small['zh']}就在里面"))
            elif a["kind"] == b["kind"] == "place" and a["cc"] == b["cc"] and km(a, b) <= NEAR_KM:
                best = max(best, (SCORE_NEAR, f"Ta 去{b['zh']}，离{a['zh']}约{round(km(a, b))}公里"))
            elif a["cc"] == b["cc"]:
                cname = a.get("country") or a["zh"] if a["kind"] == "place" else a["zh"]
                best = max(best, (SCORE_COUNTRY, f"你们都去{cname}"))
    return best
