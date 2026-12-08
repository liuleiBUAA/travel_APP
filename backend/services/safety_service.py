"""举报 + 拉黑。拉黑双向生效：任一方拉黑，双方互相看不到帖子、不能查看对方微信。"""
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import or_

from models import Report, UserBlock

REPORT_REASONS = ["骚扰", "虚假信息", "广告营销", "违法违规内容", "其他"]
REPORT_DAILY_LIMIT = 20


def hidden_user_ids(db, viewer) -> set:
    """viewer 拉黑的人 + 拉黑 viewer 的人（字符串，便于和 Companion.user_id 比较）。"""
    if viewer is None:
        return set()
    rows = db.query(UserBlock).filter(or_(UserBlock.blocker_id == viewer.id, UserBlock.blocked_id == viewer.id)).all()
    return {str(r.blocked_id if r.blocker_id == viewer.id else r.blocker_id) for r in rows}


def is_blocked_between(db, a_id, b_id) -> bool:
    a, b = int(a_id), int(b_id)
    return db.query(UserBlock).filter(or_(
        (UserBlock.blocker_id == a) & (UserBlock.blocked_id == b),
        (UserBlock.blocker_id == b) & (UserBlock.blocked_id == a))).first() is not None


def add_report(db, reporter_id: int, target_type: str, target_id: int, reason: str, detail: str = None):
    if target_type not in ("companion", "user"):
        raise HTTPException(400, "举报对象不对")
    if reason not in REPORT_REASONS:
        raise HTTPException(400, "请选择举报原因")
    detail = (detail or "").strip()[:200] or None
    since = datetime.utcnow() - timedelta(days=1)
    if db.query(Report).filter(Report.reporter_id == reporter_id, Report.created_at >= since).count() >= REPORT_DAILY_LIMIT:
        raise HTTPException(429, "今天举报次数太多了，明天再试")
    db.add(Report(reporter_id=reporter_id, target_type=target_type, target_id=target_id, reason=reason, detail=detail))
    db.commit()


def block(db, blocker_id: int, blocked_id: int):
    if blocker_id == blocked_id:
        raise HTTPException(400, "不能拉黑自己")
    if not db.query(UserBlock).filter_by(blocker_id=blocker_id, blocked_id=blocked_id).first():
        db.add(UserBlock(blocker_id=blocker_id, blocked_id=blocked_id))
        try:
            db.commit()
        except Exception:  # 并发重复点：唯一约束兜底
            db.rollback()


def unblock(db, blocker_id: int, blocked_id: int):
    db.query(UserBlock).filter_by(blocker_id=blocker_id, blocked_id=blocked_id).delete()
    db.commit()
