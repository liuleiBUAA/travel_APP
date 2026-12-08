"""有人查看了你的微信 / 收藏了你的路线 → 给发帖人推一条微信订阅消息。

微信规则：一次性订阅，用户每点一次「允许」只能收一条，所以用 notify_credits 记余量。
配置（服务器 .env）：
  WX_SUBSCRIBE_TEMPLATE_ID  公众平台「订阅消息」里选的模板 ID；不填则整个功能关闭
  WX_SUBSCRIBE_KEYS         模板里「内容」「时间」两个字段的 key，默认 thing1,time2（按所选模板改）
"""
import json
import os
import threading
import urllib.request
from datetime import datetime, timedelta

from models import NotifyCredit, User

MAX_CREDITS = 20  # 存太多没意义，防刷


def template_id() -> str:
    return os.environ.get("WX_SUBSCRIBE_TEMPLATE_ID", "").strip()


def add_credit(db, user_id: int) -> int:
    row = db.get(NotifyCredit, user_id)
    if row is None:
        row = NotifyCredit(user_id=user_id, credits=0)
        db.add(row)
    row.credits = min(MAX_CREDITS, (row.credits or 0) + 1)
    db.commit()
    return row.credits


def _send(openid: str, tmpl: str, text: str, page: str):
    from services.wx_service import get_access_token
    k_text, k_time = (os.environ.get("WX_SUBSCRIBE_KEYS", "thing1,time2").split(",") + ["time2"])[:2]
    now_bj = (datetime.utcnow() + timedelta(hours=8)).strftime("%Y-%m-%d %H:%M")
    body = {"touser": openid, "template_id": tmpl, "page": page,
            "data": {k_text.strip(): {"value": text[:20]}, k_time.strip(): {"value": now_bj}}}
    try:
        url = f"https://api.weixin.qq.com/cgi-bin/message/subscribe/send?access_token={get_access_token()}"
        req = urllib.request.Request(url, data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=6) as resp:
            res = json.loads(resp.read())
        if res.get("errcode"):
            print(f"⚠️ 订阅消息发送失败: {res}")
    except Exception as e:
        print(f"⚠️ 订阅消息发送异常: {e}")


def notify(db, user_id, text: str, companion_id: int, sender=None) -> bool:
    """有余量就扣一条并后台发送；返回是否发了。sender 供测试替换。"""
    tmpl = template_id()
    if not tmpl:
        return False
    row = db.get(NotifyCredit, int(user_id))
    user = db.get(User, int(user_id))
    if row is None or row.credits <= 0 or user is None or not user.openid:
        return False
    row.credits -= 1
    db.commit()
    page = f"pages/trip-detail/trip-detail?id={companion_id}"
    if sender is not None:
        sender(user.openid, tmpl, text, page)
    else:
        threading.Thread(target=_send, args=(user.openid, tmpl, text, page), daemon=True).start()
    return True
