"""经典路线：清单在 travel_guide/config/classic_routes_app.json，内容全部用路线引擎按城市攻略现生成（带缓存）。"""
import json
import re
from functools import lru_cache
from pathlib import Path

CONFIG = Path(__file__).resolve().parents[2] / "travel_guide/config/classic_routes_app.json"


def _routes():
    return json.loads(CONFIG.read_text(encoding="utf-8"))["routes"]


@lru_cache(maxsize=64)
def _generate(rid: str) -> str:
    from main import route_service  # 复用已加载好的引擎
    r = next((x for x in _routes() if x["id"] == rid), None)
    if r is None:
        return ""
    route = route_service.generate_from_cities(r["cities"], force_order=True, force_gateway_departure=False)
    return json.dumps(route, ensure_ascii=False)


def _cover(itinerary, by_city, cover_city=None):
    """默认用行程里第一张图；清单里写了 cover_city 就用那个城市的（日本线到达日那张配成了石垣岛）"""
    for d in [g for g in by_city if g["city"] == cover_city] + itinerary:
        for img in d.get("images") or []:
            return img.get("url")
    return None


# 行程里的英文/并列住宿名 → 能在地名库里对上的城市名（发帖、找搭子要用）
CITY_NAME = {"Page": "佩吉", "Denali Park": "迪纳利", "Seward": "西沃德", "船宿": "科莫多", "旦尼丁": "达尼丁"}
# 玩法按名字里的字对，「环球影城」「大峡谷」会串到别的地方；这两篇只在对应城市下显示
PLAYBOOK_ONLY = {"洛杉矶环球影城": {"洛杉矶"}, "大峡谷国家公园": {"佩吉", "拉斯维加斯", "图萨扬"}}


def _play_text(act, city):
    """去掉赶路的话，只留玩什么：「旧金山→蒙特雷、17英里」→「17英里」，「佩吉→大峡谷（南缘），返回」→「大峡谷（南缘）」"""
    t = re.sub(r" \+ 适时前往.*$|，前往[^，]+（.*$|，晚上(坐|飞)[^，]*到.*$", "", act)
    t = re.sub(r"[，、]?(准备)?(返回|离开)[^，、]*$", "", t)
    m = re.match(r"[^，、：→]*→\s*([^，、：→]*)", t)
    if m:
        t = t[m.end():].lstrip("，、：") if m.group(1).startswith(city) else t[m.start(1):]
    t = "，".join(x for x in t.split("，") if not re.search(r"\d ?小时|约\d+分钟", x)).strip()
    if t.startswith(f"{city}："):
        t = t[len(city) + 1:]
    return "" if t in ("返程", "") or "查漏补缺" in t else t


def _by_city(itinerary):
    """逐日行程按城市归拢成「这个城市玩什么」：只留玩法、图片、玩法链接，不写哪天去、车程多久。
    换城市那天玩的是上一个城市，晚上才到下一个，所以归到上一个城市。"""
    out, prev = [], None
    for d in itinerary:
        act = str(d.get("activity") or "")
        stay = re.split(r"[（(/]", d.get("stay") or "-")[0].strip()
        stay = CITY_NAME.get(stay, stay)
        moved = re.search(r" \+ 适时前往|，前往[^，]+（|，晚上(坐|飞)[^，]*到", act)
        city = prev if moved and prev else stay
        if stay != "-":
            prev = stay
        text = _play_text(act, city) if city else ""
        if act.startswith("【") or city in ("-", None) or not text:   # 到达/离开/赶路/机动日
            continue
        g = next((x for x in out if x["city"] == city), None)
        if g is None:
            g = {"city": city, "plays": [], "images": [], "playbooks": []}
            out.append(g)
        if text not in g["plays"]:
            g["plays"].append(text)
        g["images"] += [i for i in d.get("images") or [] if i not in g["images"]]
        g["playbooks"] += [p["name"] for p in d.get("playbooks") or []
                           if p["name"] not in g["playbooks"] and city in PLAYBOOK_ONLY.get(p["name"], {city})]
    for g in out:
        g["images"] = g["images"][:3]
    return out


def get(rid: str):
    raw = _generate(rid)
    if not raw:
        return None
    meta = next(x for x in _routes() if x["id"] == rid)
    route = json.loads(raw)
    # 玩几天 = 去掉引擎自动加的「到达日」「离开日」（飞来飞去那两天）
    play = sum(1 for d in route.get("itinerary", []) if not str(d.get("activity", "")).startswith(("【到达日】", "【离开日】")))
    by_city = _by_city(route.get("itinerary", []))
    main = max(by_city, key=lambda g: len(g["plays"]))["city"] if by_city else ""   # 玩得最久的城市，找同路搭子时用它搜
    return {**meta, "by_city": by_city, "main_city": main, "total_days": route.get("total_days"), "play_days": play, "route": route, "cover": _cover(route.get("itinerary", []), by_city, meta.get("cover_city"))}


def list_all():
    out = []
    for r in _routes():
        d = get(r["id"])
        out.append({k: d[k] for k in ("id", "name", "area", "cities", "best_months", "total_days", "play_days", "cover")})
    return out
