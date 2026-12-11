"""意见箱 / 留言板：提建议、+1、运营标记已处理。

同一个地方被重复提（如两个人都提「葡萄牙」）不再新开一条，直接给已有那条 +1，方便看大家最想加哪儿。
"""
from fastapi import HTTPException

from models import Feedback, FeedbackVote

KINDS = {"place": "想加的地方", "feature": "功能建议", "other": "其他"}


def _row(f, voted: set):
    return {"id": f.id, "kind": f.kind, "kind_text": KINDS.get(f.kind, f.kind), "place": f.place or "",
            "content": f.content, "votes": f.votes, "voted": f.id in voted,
            "status": f.status, "status_text": "已加上" if f.status == "done" else "收集中",
            "reply": f.reply or "", "created_at": f.created_at.strftime("%m-%d") if f.created_at else ""}


def list_feedback(db, user_id=None, kind=None, limit=50):
    q = db.query(Feedback)
    if kind:
        q = q.filter(Feedback.kind == kind)
    rows = q.order_by(Feedback.status.asc(), Feedback.votes.desc(), Feedback.id.desc()).limit(limit).all()
    voted = set()
    if user_id and rows:
        voted = {v.feedback_id for v in db.query(FeedbackVote).filter(
            FeedbackVote.user_id == user_id, FeedbackVote.feedback_id.in_([r.id for r in rows]))}
    return [_row(r, voted) for r in rows]


def create(db, user_id: int, kind: str, place: str, content: str):
    if kind not in KINDS:
        raise HTTPException(400, "类型只能是 想加的地方 / 功能建议 / 其他")
    place = (place or "").strip()[:50]
    content = (content or "").strip()[:300]
    if kind == "place" and not place:
        raise HTTPException(400, "请写上想加的地方")
    if not content:
        content = f"希望加上「{place}」" if place else ""
    if not content:
        raise HTTPException(400, "请写点内容")
    if kind == "place":
        same = db.query(Feedback).filter(Feedback.kind == "place", Feedback.place == place).first()
        if same:                                   # 已经有人提过：直接 +1
            vote(db, user_id, same.id, on=True)
            return same, False
    f = Feedback(user_id=user_id, kind=kind, place=place or None, content=content, votes=1)
    db.add(f)
    db.flush()
    db.add(FeedbackVote(feedback_id=f.id, user_id=user_id))
    db.commit()
    return f, True


def vote(db, user_id: int, feedback_id: int, on: bool = None):
    f = db.get(Feedback, feedback_id)
    if f is None:
        raise HTTPException(404, "这条意见不存在")
    v = db.query(FeedbackVote).filter_by(feedback_id=feedback_id, user_id=user_id).first()
    want = (v is None) if on is None else on
    if want and v is None:
        db.add(FeedbackVote(feedback_id=feedback_id, user_id=user_id))
        f.votes = (f.votes or 0) + 1
    elif not want and v is not None:
        db.delete(v)
        f.votes = max(0, (f.votes or 0) - 1)
    db.commit()
    return {"votes": f.votes, "voted": want}
