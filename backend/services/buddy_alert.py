"""新搭子提醒：有人发了和你同期、同城（或附近）的帖子 → 给你推一条微信订阅消息，把你拉回来看。

规则和找搭子一样：出发时间区间有重叠 + 地点同城/附近（同国家不算，太泛了会刷屏）；
只提醒还在组队中的帖子主人，不提醒发帖人自己；每条新帖最多提醒 30 人。
订阅消息要用户发帖后点过「允许」才有余量，没余量的自动跳过（notify_service 管）。
"""
from datetime import date

from services import notify_service
from services.place_service import SCORE_NEAR, match as place_match
from services.team_service import date_window, team_info, windows_overlap

MAX_ALERTS = 30


def alert_matching_owners(db, new_post) -> int:
    from models import Companion
    start, end = date_window(new_post)
    mine = [x for x in (new_post.cities or "").split(",") if x]
    rows = (db.query(Companion)
            .filter(Companion.id != new_post.id, Companion.user_id != new_post.user_id,
                    Companion.travel_date >= date.today())
            .all())
    notified, seen_owner = 0, set()
    for c in rows:
        if c.user_id in seen_owner or team_info(c)["team_status"] != "recruiting":
            continue
        if not windows_overlap(c, start, end):
            continue
        score, _ = place_match([x for x in (c.cities or "").split(",") if x], mine)
        if score < SCORE_NEAR:
            continue
        place = next((x for x in mine if x), "同一个地方")
        if notify_service.notify(db, c.user_id, f"有人和你同期去{place}，来看看"[:20], new_post.id):
            notified += 1
        seen_owner.add(c.user_id)
        if notified >= MAX_ALERTS:
            break
    return notified
