"""语音助手的「说一句话出攻略」和「问去哪 → 推荐」。

大模型只负责听出意图和地点/月份/天数；路线、天数、最佳月份全部来自经典路线清单和路线引擎，
回话也由这里按数据拼出来，不让大模型自己写内容。
"""
import re

from services import classic_service

AREA_ALIASES = {
    "欧洲": "欧洲", "北美": "北美", "美国": "北美", "加拿大": "北美", "美洲": "北美",
    "大洋洲": "大洋洲", "澳洲": "大洋洲", "澳大利亚": "大洋洲", "新西兰": "大洋洲",
    "东南亚": "东南亚", "亚洲": "东南亚", "中东": "中东·非洲", "非洲": "中东·非洲",
}


def best_month_set(text: str) -> set:
    """「4–6月、9–10月」「11月–次年4月」「6月下旬–7月中旬」→ 月份集合（跨年自动绕回）。"""
    months = set()
    for part in re.split(r"[、,，]", text or ""):
        nums = [int(n) for n in re.findall(r"\d{1,2}", part)]
        if len(nums) == 1:
            months.add(nums[0])
        elif len(nums) >= 2:
            a, b = nums[0], nums[1]
            m = a
            while True:
                months.add(m)
                if m == b:
                    break
                m = m % 12 + 1
    return {m for m in months if 1 <= m <= 12}


def _matches(route: dict, place: str) -> bool:
    return place in route["name"] or any(place in c or c.replace("🔄 ", "") in place for c in route["cities"])


def _score(route: dict, month, days, places) -> tuple:
    """当季的优先 → 天数接近的优先 → 路线名里直接带这个地名的优先 → 城市少（更专门）的优先。"""
    in_season = month in best_month_set(route.get("best_months", "")) if month else True
    gap = abs(route["play_days"] - days) if days else 0
    named = sum(1 for p in places if p in route["name"])
    return (0 if in_season else 1, gap, -named, len(route["cities"]))


def _summary(route: dict, month, days) -> dict:
    """路线卡要用的字段：每天住哪、干什么，外加月份是否合适。"""
    full = classic_service.get(route["id"])
    return _card(full["route"], name=full["name"], classic_id=full["id"], play_days=full["play_days"],
                 best_months=full.get("best_months", ""), cities=full["cities"], month=month, days=days)


def _card(route: dict, name: str, play_days: int, cities: list, month, days,
          classic_id: str = None, best_months: str = "") -> dict:
    day_list = []
    for d in route.get("itinerary", []):
        act = str(d.get("activity", ""))
        if act.startswith(("【到达日】", "【离开日】")):
            continue
        day_list.append({"stay": d.get("stay") or "", "activity": act.split(" + 适时前往")[0][:40]})
    ok = (month in best_month_set(best_months)) if (month and best_months) else None
    return {"name": name, "classic_id": classic_id, "play_days": play_days, "best_months": best_months,
            "cities": [c.replace("🔄 ", "") for c in cities], "raw_cities": cities,
            "month": month, "days_wanted": days, "month_ok": ok, "days": day_list}


def make_guide(places: list, month=None, days=None, generate=None, exclude=None, only=False) -> dict:
    """返回 {card, reply}；找不到就 card=None。
    先找经典路线（所有地点都在同一条经典路线里），没有再用路线引擎按这些地点现场排。"""
    places = [p for p in (places or []) if p]
    if not places:
        return {"card": None, "reply": "想去哪里呢？说个国家或城市就行，比如「7月去瑞士玩10天」。"}
    exclude = [x for x in (exclude or []) if x]
    routes = classic_service.list_all()
    hits = [r for r in routes if all(_matches(r, p) for p in places)]
    best = min(hits, key=lambda r: _score(r, month, days, places)) if hits else None
    card = None
    if best:
        by_name = any(p in best["name"] for p in places)              # 说的是国家/路线名（如「瑞士」）
        dropped = [c for c in best["cities"] if any(x in c for x in exclude)]
        picked = [c for c in best["cities"] if any(p in c for p in places)]
        # 只说了一个城市（「去采尔马特」）且没说「只去」：给它所在的整条经典路线，回话里说明
        whole = not only and len(places) == 1
        if not dropped and (by_name or whole or len(picked) == len(best["cities"])):
            card = _summary(best, month, days)
            card["source"] = "classic"
            if whole and not by_name:
                card["note"] = (f"{places[0]}在「{best['name']}」这条线里，按整条线排的；"
                                f"只想去{places[0]}，就说「只去{places[0]}」。")
        else:
            # 只要其中几个城市 / 不要某几个：保持经典路线里的先后顺序，用剩下的城市现排
            places = [c for c in (best["cities"] if by_name else picked) if c not in dropped] or places
    else:
        places = [p for p in places if not any(x in p for x in exclude)] or places
    if card is None:
        if generate:
            try:
                route = generate(places)  # 现排：用户点名的城市，或经典路线去掉不要的城市
            except Exception as e:  # 引擎不认识这些地点
                print(f"⚠️ 语音出攻略生成失败: {e}")
                route = None
            play = sum(1 for d in (route or {}).get("itinerary", [])
                       if not str(d.get("activity", "")).startswith(("【到达日】", "【离开日】")))
            if play:
                name = " + ".join(c.replace("🔄 ", "") for c in places)
                card = _card(route, name=name, play_days=play, cities=places, month=month, days=days,
                             best_months=best.get("best_months", "") if best else "")
                card["source"] = "generated"
        if card is None:
            return {"card": None, "reply": f"暂时排不出「{'、'.join(c.replace('🔄 ', '') for c in places)}」的路线，换个具体点的城市试试？"}
    # 回话里写清排了哪些城市：用户下一句说「去掉X」时，大模型从对话里就知道上一条是哪几个城市
    reply = (f"给你排好了「{card['name']}」（{' → '.join(card['cities'])}），玩{card['play_days']}天。"
             + card.get("note", ""))
    if days and abs(card["play_days"] - days) >= 2:
        reply += f"你说的是{days}天，可以点「照这条路线去」再加减城市。"
    if card["month_ok"] is False:
        reply += f"提醒一下：这条线最佳月份是{card['best_months']}，{month}月去要多留意天气。"
    elif card["month_ok"]:
        reply += f"{month}月正好是最佳月份。"
    return {"card": card, "reply": reply}


def recommend(places: list = None, month=None, days=None, limit: int = 3) -> dict:
    """按最佳月份、天数、地区从经典路线里挑几条。"""
    routes = classic_service.list_all()
    areas = {AREA_ALIASES[p] for p in (places or []) if p in AREA_ALIASES}
    named = [p for p in (places or []) if p not in AREA_ALIASES]
    pool = [r for r in routes
            if (not areas or r["area"] in areas)
            and (not named or any(_matches(r, p) for p in named))]
    if month:
        pool = [r for r in pool if month in best_month_set(r.get("best_months", ""))]
    if days:
        pool.sort(key=lambda r: (abs(r["play_days"] - days), r["play_days"]))
    picks = pool[:limit]
    cards = [{"id": r["id"], "name": r["name"], "play_days": r["play_days"], "best_months": r.get("best_months", ""),
              "cover": r.get("cover"), "cityText": " → ".join(c.replace("🔄 ", "") for c in r["cities"])} for r in picks]
    cond = "、".join(x for x in [f"{month}月" if month else "", f"玩{days}天左右" if days else "",
                                "/".join(places or [])] if x)
    if not cards:
        return {"list": [], "reply": f"经典路线里暂时没有适合{cond}的，换个月份或天数试试？"}
    return {"list": cards, "reply": f"{cond}可以看看这{len(cards)}条：" if cond else f"推荐这{len(cards)}条："}
