"""AA 记账：多币种记账（记账时锁定汇率）+ 平摊 + 最少转账结算。

金额全程用最小货币单位整数（人民币=分，日元=元），避免浮点误差。
汇率来自 open.er-api.com（免费、每日更新、160+ 币种），缓存在 fx_rates 表；
拉取失败时沿用库里上一次的汇率，库里也没有就让用户手动填汇率。
"""
import json
import secrets
import urllib.request
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from fastapi import HTTPException

from models import FxRate, Ledger, LedgerExpense, LedgerMember, LedgerShare, User

FX_URL = "https://open.er-api.com/v6/latest/USD"
FX_TTL = timedelta(hours=12)

# 常见旅行币种（顺序即下拉顺序）。按 ISO 4217，这几种没有小数位。
CURRENCIES = [
    ("CNY", "人民币"), ("EUR", "欧元"), ("USD", "美元"), ("GBP", "英镑"), ("CHF", "瑞士法郎"),
    ("JPY", "日元"), ("KRW", "韩元"), ("HKD", "港币"), ("MOP", "澳门元"), ("TWD", "新台币"),
    ("THB", "泰铢"), ("SGD", "新加坡元"), ("MYR", "马来西亚林吉特"), ("IDR", "印尼盾"),
    ("VND", "越南盾"), ("PHP", "菲律宾比索"), ("KHR", "柬埔寨瑞尔"), ("LKR", "斯里兰卡卢比"),
    ("MVR", "马尔代夫拉菲亚"), ("NPR", "尼泊尔卢比"), ("INR", "印度卢比"),
    ("AUD", "澳元"), ("NZD", "新西兰元"), ("FJD", "斐济元"), ("CAD", "加元"), ("MXN", "墨西哥比索"),
    ("NOK", "挪威克朗"), ("SEK", "瑞典克朗"), ("DKK", "丹麦克朗"), ("ISK", "冰岛克朗"),
    ("CZK", "捷克克朗"), ("HUF", "匈牙利福林"), ("PLN", "波兰兹罗提"),
    ("TRY", "土耳其里拉"), ("AED", "阿联酋迪拉姆"), ("QAR", "卡塔尔里亚尔"), ("EGP", "埃及镑"),
    ("MAD", "摩洛哥迪拉姆"), ("ZAR", "南非兰特"), ("KES", "肯尼亚先令"), ("BRL", "巴西雷亚尔"),
    ("ARS", "阿根廷比索"), ("CLP", "智利比索"), ("PEN", "秘鲁索尔"), ("RUB", "俄罗斯卢布"),
    ("GEL", "格鲁吉亚拉里"), ("KZT", "哈萨克斯坦坚戈"),
]
CURRENCY_NAMES = dict(CURRENCIES)
# 搜币种时额外能命中的词：国家/地区名、俗称（输入「泰国」「克朗」都能找到）
CURRENCY_KEYWORDS = {
    "CNY": "中国 人民币 元 RMB", "EUR": "欧洲 欧盟 法国 德国 意大利 西班牙 希腊 荷兰 奥地利 芬兰 葡萄牙 克罗地亚 爱尔兰 比利时",
    "USD": "美国 美金 刀", "GBP": "英国 镑", "CHF": "瑞士", "JPY": "日本 円", "KRW": "韩国", "HKD": "香港",
    "MOP": "澳门", "TWD": "台湾", "THB": "泰国", "SGD": "新加坡 新币", "MYR": "马来西亚 马币 令吉",
    "IDR": "印尼 印度尼西亚 巴厘岛", "VND": "越南", "PHP": "菲律宾", "KHR": "柬埔寨", "LKR": "斯里兰卡",
    "MVR": "马尔代夫", "NPR": "尼泊尔", "INR": "印度", "AUD": "澳大利亚 澳洲", "NZD": "新西兰", "FJD": "斐济",
    "CAD": "加拿大", "MXN": "墨西哥", "NOK": "挪威 克朗", "SEK": "瑞典 克朗", "DKK": "丹麦 克朗", "ISK": "冰岛 克朗",
    "CZK": "捷克 克朗", "HUF": "匈牙利", "PLN": "波兰", "TRY": "土耳其", "AED": "阿联酋 迪拜", "QAR": "卡塔尔",
    "EGP": "埃及", "MAD": "摩洛哥", "ZAR": "南非", "KES": "肯尼亚", "BRL": "巴西", "ARS": "阿根廷", "CLP": "智利",
    "PEN": "秘鲁", "RUB": "俄罗斯 卢布", "GEL": "格鲁吉亚", "KZT": "哈萨克斯坦",
}
ZERO_DECIMAL = {"JPY", "KRW", "ISK", "VND", "CLP"}


def decimals(cur: str) -> int:
    return 0 if cur in ZERO_DECIMAL else 2


def to_minor(amount, cur: str) -> int:
    try:
        d = Decimal(str(amount))
    except (InvalidOperation, ValueError):
        raise HTTPException(400, "金额格式不对")
    if not d.is_finite() or d <= 0:
        raise HTTPException(400, "金额必须大于 0")
    minor = int((d * (10 ** decimals(cur))).quantize(Decimal(1), ROUND_HALF_UP))
    if minor <= 0 or minor > 10 ** 13:
        raise HTTPException(400, "金额超出范围")
    return minor


def from_minor(minor: int, cur: str) -> float:
    return minor / (10 ** decimals(cur))


def check_currency(cur: str) -> str:
    cur = (cur or "").upper()
    if cur not in CURRENCY_NAMES:
        raise HTTPException(400, f"暂不支持币种 {cur}")
    return cur


# ---------------- 汇率 ----------------

def _fetch_usd_rates() -> dict:
    with urllib.request.urlopen(FX_URL, timeout=6) as resp:
        data = json.loads(resp.read().decode())
    if data.get("result") != "success":
        raise RuntimeError("fx api error")
    return data["rates"]


def refresh_rates(db, now=None, fetch=None) -> bool:
    """缓存过期才拉；失败返回 False（保留旧缓存）。"""
    now = now or datetime.utcnow()
    newest = db.query(FxRate).order_by(FxRate.fetched_at.desc()).first()
    if newest and now - newest.fetched_at < FX_TTL:
        return True
    try:
        rates = (fetch or _fetch_usd_rates)()
    except Exception as e:  # 网络/接口问题：沿用旧汇率，调用方据 fetched_at 告知用户
        print(f"⚠️ 汇率拉取失败，沿用缓存: {e}")
        return False
    for cur in CURRENCY_NAMES:
        if cur in rates:
            row = db.get(FxRate, cur)
            if row is None:
                db.add(FxRate(currency=cur, rate=float(rates[cur]), fetched_at=now))
            else:
                row.rate, row.fetched_at = float(rates[cur]), now
    db.commit()
    return True


def get_rate(db, src: str, dst: str, fetch=None):
    """返回 (1 src = ? dst, 汇率时间)。拿不到抛 503，让前端提示手动填。"""
    if src == dst:
        return 1.0, None
    refresh_rates(db, fetch=fetch)
    a, b = db.get(FxRate, src), db.get(FxRate, dst)
    if a is None or b is None:
        raise HTTPException(503, "汇率暂时获取不到，请手动填写汇率")
    return b.rate / a.rate, min(a.fetched_at, b.fetched_at)


# ---------------- 账本 ----------------

def new_invite_code() -> str:
    return secrets.token_urlsafe(12)


def require_member(db, ledger_id: int, user_id: int) -> Ledger:
    ledger = db.get(Ledger, ledger_id)
    if ledger is None:
        raise HTTPException(404, "账本不存在")
    if not db.query(LedgerMember).filter_by(ledger_id=ledger_id, user_id=user_id).first():
        raise HTTPException(403, "你还不是这个账本的成员")
    return ledger


def member_ids(db, ledger_id: int) -> list:
    return [m.user_id for m in db.query(LedgerMember).filter_by(ledger_id=ledger_id)
            .order_by(LedgerMember.joined_at, LedgerMember.id)]


def equal_shares(total_minor: int, user_ids: list) -> dict:
    """平摊：除不尽的零头按顺序给前几个人各多摊 1 分，保证加起来正好等于总额。"""
    ids = sorted(set(user_ids))
    base, rest = divmod(total_minor, len(ids))
    return {uid: base + (1 if i < rest else 0) for i, uid in enumerate(ids)}


def add_expense(db, ledger: Ledger, creator_id: int, title: str, amount, currency: str,
                payer_id: int, participant_ids: list, manual_rate=None) -> LedgerExpense:
    title = (title or "").strip()
    if not title or len(title) > 50:
        raise HTTPException(400, "请填写用途（50字以内）")
    currency = check_currency(currency)
    members = set(member_ids(db, ledger.id))
    if payer_id not in members:
        raise HTTPException(400, "付款人不在账本里")
    if not participant_ids or not set(participant_ids) <= members:
        raise HTTPException(400, "请选择平摊的人（必须是账本成员）")
    amount_minor = to_minor(amount, currency)
    if ledger.base_currency is None:  # 第一笔账：它的币种就作为记账基准
        ledger.base_currency = currency
    if currency == ledger.base_currency:
        rate = 1.0
    elif manual_rate is not None:
        try:
            rate = float(manual_rate)
        except (TypeError, ValueError):
            raise HTTPException(400, "汇率格式不对")
        if not rate > 0:
            raise HTTPException(400, "汇率必须大于 0")
    else:
        rate, _ = get_rate(db, currency, ledger.base_currency)
    base_minor = int((Decimal(amount_minor) * Decimal(str(rate))
                      * (Decimal(10) ** (decimals(ledger.base_currency) - decimals(currency))))
                     .quantize(Decimal(1), ROUND_HALF_UP))
    if base_minor <= 0:
        raise HTTPException(400, "折算后金额太小")
    exp = LedgerExpense(ledger_id=ledger.id, title=title, payer_id=payer_id, creator_id=creator_id,
                        currency=currency, amount_minor=amount_minor, rate=rate,
                        base_amount_minor=base_minor)
    db.add(exp)
    db.flush()
    for uid, share in equal_shares(base_minor, participant_ids).items():
        db.add(LedgerShare(expense_id=exp.id, user_id=uid, share_minor=share))
    db.commit()
    return exp


def delete_expense(db, ledger: Ledger, expense_id: int, user_id: int) -> None:
    exp = db.get(LedgerExpense, expense_id)
    if exp is None or exp.ledger_id != ledger.id:
        raise HTTPException(404, "这笔账不存在")
    if user_id not in (exp.creator_id, ledger.owner_id):
        raise HTTPException(403, "只有记账人或账本创建人能删除")
    db.query(LedgerShare).filter_by(expense_id=exp.id).delete()
    db.delete(exp)
    db.commit()


def balances(db, ledger_id: int) -> dict:
    """每人净额（结算币种最小单位）：正数=该收钱，负数=该付钱。"""
    bal = {uid: 0 for uid in member_ids(db, ledger_id)}
    exps = db.query(LedgerExpense).filter_by(ledger_id=ledger_id).all()
    for e in exps:
        bal[e.payer_id] = bal.get(e.payer_id, 0) + e.base_amount_minor
    if exps:
        for s in db.query(LedgerShare).filter(LedgerShare.expense_id.in_([e.id for e in exps])):
            bal[s.user_id] = bal.get(s.user_id, 0) - s.share_minor
    return bal


def settle(bal: dict) -> list:
    """把净额配对成转账：每次让欠得最多的人付给该收最多的人，最多 n-1 笔。"""
    debtors = sorted([[uid, -v] for uid, v in bal.items() if v < 0], key=lambda x: (-x[1], x[0]))
    creditors = sorted([[uid, v] for uid, v in bal.items() if v > 0], key=lambda x: (-x[1], x[0]))
    out, i, j = [], 0, 0
    while i < len(debtors) and j < len(creditors):
        pay = min(debtors[i][1], creditors[j][1])
        out.append({"from": debtors[i][0], "to": creditors[j][0], "amount_minor": pay})
        debtors[i][1] -= pay
        creditors[j][1] -= pay
        if debtors[i][1] == 0:
            i += 1
        if creditors[j][1] == 0:
            j += 1
    return out


def ledger_view(db, ledger: Ledger, viewer_id: int, display: str = None) -> dict:
    """display：结算时想看的币种（随时可换）。记账基准 → display 按当前汇率换算；
    每笔账在记账时已锁定到基准币种，换展示币种不改变谁欠谁的比例。"""
    ids = member_ids(db, ledger.id)
    users = {u.id: u for u in db.query(User).filter(User.id.in_(ids))} if ids else {}
    name = lambda uid: (users[uid].nickname if uid in users and users[uid].nickname else f"旅行者{uid}")
    display = check_currency(display) if display else None
    base = ledger.base_currency or display or "CNY"
    disp, factor, rate_at, fx_failed = display or base, 1.0, None, False
    if disp != base:
        try:
            factor, rate_at = get_rate(db, base, disp)
        except HTTPException:  # 拿不到汇率就退回按基准币种展示
            disp, factor, fx_failed = base, 1.0, True
    conv = lambda minor: round(from_minor(minor, base) * factor, decimals(disp))
    exps = db.query(LedgerExpense).filter_by(ledger_id=ledger.id) \
        .order_by(LedgerExpense.created_at.desc(), LedgerExpense.id.desc()).all()
    shares = {}
    if exps:
        for s in db.query(LedgerShare).filter(LedgerShare.expense_id.in_([e.id for e in exps])):
            shares.setdefault(s.expense_id, []).append(s.user_id)
    bal = balances(db, ledger.id)
    return {
        "id": ledger.id,
        "name": ledger.name,
        "base_currency": base,
        "base_currency_name": CURRENCY_NAMES.get(base, base),
        "base_locked": ledger.base_currency is not None,  # False=还没记过账，第一笔的币种会成为基准
        "display_currency": disp,
        "display_currency_name": CURRENCY_NAMES.get(disp, disp),
        "display_rate": factor if disp != base else None,
        "display_rate_at": (rate_at + timedelta(hours=8)).strftime("%m-%d %H:%M") if rate_at else None,
        "fx_failed": fx_failed,
        "invite_code": ledger.invite_code,
        "is_owner": ledger.owner_id == viewer_id,
        "my_user_id": viewer_id,
        "members": [{"user_id": uid, "nickname": name(uid),
                     "avatar_url": users[uid].avatar_url if uid in users else None,
                     "balance": conv(bal.get(uid, 0))} for uid in ids],
        "expenses": [{
            "id": e.id, "title": e.title, "payer_id": e.payer_id, "payer_name": name(e.payer_id),
            "currency": e.currency, "amount": from_minor(e.amount_minor, e.currency),
            "rate": e.rate, "base_amount": from_minor(e.base_amount_minor, base),
            "display_amount": conv(e.base_amount_minor),
            "participant_ids": sorted(shares.get(e.id, [])),
            "participant_names": [name(u) for u in sorted(shares.get(e.id, []))],
            "can_delete": viewer_id in (e.creator_id, ledger.owner_id),
            "created_at": (e.created_at + timedelta(hours=8)).strftime("%m-%d %H:%M") if e.created_at else "",  # 库里是 UTC，展示北京时间
        } for e in exps],
        "total": conv(sum(e.base_amount_minor for e in exps)),
        "settlement": [{"from": t["from"], "from_name": name(t["from"]), "to": t["to"],
                        "to_name": name(t["to"]), "amount": conv(t["amount_minor"])}
                       for t in settle(bal)],
    }
