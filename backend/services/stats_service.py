"""运营数据：搜得到率、交换微信次数、回访率等。

搜索类事件在 search / match / voice_find 三个入口落一条 Event；打开小程序由前端 onShow 调 /api/events/open。
发帖、交换微信、解锁联系方式直接数业务表，不重复埋点。时间都是 UTC。
"""
from datetime import datetime, timedelta

from sqlalchemy import func

from models import Companion, ContactExchange, ContactUnlock, Event, User

SEARCH_KINDS = ("search", "match", "voice_find")


def log(db, kind, user_id=None, hit=None, keyword=None):
    """埋点失败不能影响业务，调用方自己 try。"""
    db.add(Event(kind=kind, user_id=user_id, hit=hit, keyword=(keyword or "")[:100] or None))
    db.commit()


def _active_users(db, start, end):
    return {u for (u,) in db.query(Event.user_id).filter(
        Event.user_id.isnot(None), Event.created_at >= start, Event.created_at < end).distinct()}


def stats(db, days=7, now=None):
    now = now or datetime.utcnow()
    start = now - timedelta(days=days)

    searches = db.query(Event).filter(Event.kind.in_(SEARCH_KINDS), Event.created_at >= start).all()
    by_kind = {}
    for k in SEARCH_KINDS:
        rows = [e for e in searches if e.kind == k]
        hits = sum(1 for e in rows if (e.hit or 0) > 0)
        by_kind[k] = {"total": len(rows), "hit": hits}
    total = len(searches)
    hit = sum(1 for e in searches if (e.hit or 0) > 0)

    missed = {}
    for e in searches:
        if not e.hit and e.keyword:
            missed[e.keyword] = missed.get(e.keyword, 0) + 1
    top_missed = sorted(missed.items(), key=lambda t: -t[1])[:15]

    # 回访率：上一个周期出现过的用户，这个周期还来的比例
    prev = _active_users(db, start - timedelta(days=days), start)
    cur = _active_users(db, start, now)
    new_users = db.query(func.count(User.id)).filter(User.created_at >= start).scalar() or 0

    ex_q = db.query(ContactExchange).filter(ContactExchange.created_at >= start)
    return {
        "days": days,
        "search": {"total": total, "hit": hit, "hit_rate": round(hit / total, 3) if total else None,
                   "by_kind": by_kind, "top_missed": [{"keyword": k, "count": c} for k, c in top_missed]},
        "publish": db.query(func.count(Companion.id)).filter(Companion.created_at >= start).scalar() or 0,
        "open_posts": db.query(func.count(Companion.id)).filter(
            Companion.travel_date >= now.date(), Companion.team_status == "recruiting").scalar() or 0,
        "exchange": {"requested": ex_q.count(),
                     "accepted": ex_q.filter(ContactExchange.status == "accepted").count()},
        "unlock": db.query(func.count(ContactUnlock.id)).filter(ContactUnlock.created_at >= start).scalar() or 0,
        "users": {"new": new_users, "active": len(cur),
                  "prev_active": len(prev), "returned": len(prev & cur),
                  "return_rate": round(len(prev & cur) / len(prev), 3) if prev else None},
    }
