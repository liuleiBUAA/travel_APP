"""数据库模型"""

from sqlalchemy import Column, Integer, String, Text, Date, DateTime, Boolean, Float, UniqueConstraint
from sqlalchemy.sql import func
from database import Base


class User(Base):
    """用户表"""
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    openid = Column(String(100), unique=True, nullable=False, index=True, comment="微信openid")
    union_id = Column(String(100), nullable=True, index=True, comment="微信union_id（跨平台）")
    username = Column(String(50), nullable=True, unique=True, index=True, comment="网页版用户名")
    password_hash = Column(String(128), nullable=True, comment="网页版密码哈希")
    nickname = Column(String(50), nullable=True, comment="昵称")
    avatar_url = Column(String(500), nullable=True, comment="头像URL")
    gender = Column(String(10), nullable=True, comment="性别")
    login_type = Column(String(20), default="miniprogram", comment="登录方式: miniprogram/web")

    # 旅行名片（全部可选，发帖时作为默认值预填）
    bio = Column(String(200), nullable=True, comment="一句话自我介绍")
    budget_level = Column(String(20), nullable=True, comment="消费习惯：穷游/经济/舒适/轻奢")
    good_at_photo = Column(String(10), nullable=True, comment="拍照技能：一般/擅长/大师")
    accommodation_pref = Column(String(20), nullable=True, comment="住宿偏好：不限/可拼房/各住各的")
    travel_pace = Column(String(20), nullable=True, comment="旅游节奏：特种兵/适中/慢悠悠/不限")
    driving = Column(String(20), nullable=True, comment="驾驶：不会开车/会开但尽量不开/愿意当司机")
    tags = Column(String(300), nullable=True, comment="兴趣标签（逗号分隔）：早起党/夜猫子/美食控等")
    mbti = Column(String(10), nullable=True, comment="MBTI人格类型（选填）：INTJ/INFP等16型")
    zodiac = Column(String(10), nullable=True, comment="星座（选填）：白羊座/金牛座等12星座")
    wechat_id = Column(String(100), nullable=True, comment="微信号（私密，仅交换成功的对方可见）")

    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    def __repr__(self):
        return f"<User {self.id}: {self.nickname}>"


class Companion(Base):
    """找搭子发布表"""
    __tablename__ = "companions"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    user_id = Column(String(50), nullable=False, index=True, comment="用户ID")
    user_name = Column(String(50), nullable=False, comment="用户昵称")

    # 路线信息（JSON存储）
    route_json = Column(Text, nullable=False, comment="完整路线JSON")

    # 🚀 性能优化：独立存储城市列表，用于快速搜索
    cities = Column(String(500), nullable=True, index=True, comment="城市列表（逗号分隔），用于搜索优化")

    # 时间信息
    travel_date = Column(Date, nullable=False, index=True, comment="出发日期")
    duration_days = Column(Integer, nullable=False, comment="行程天数")
    flexibility_days = Column(Integer, default=3, comment="时间灵活度（天，老字段：前后对称）")
    # 出发时间是个区间：[出发日 - 最多提前, 出发日 + 最多推后]；为空时用 flexibility_days
    flex_before_days = Column(Integer, nullable=True, comment="最多提前几天出发")
    flex_after_days = Column(Integer, nullable=True, comment="最多推后几天出发")

    # 找搭子需求（JSON存储）
    seeking = Column(Text, nullable=False, comment="找搭子需求：人数范围/性别/年龄")

    # 出行偏好（必填）
    transport_mode = Column(String(50), nullable=True, comment="交通方式：不限/公共交通为主/自驾为主/混合")
    accommodation = Column(String(50), nullable=True, comment="住宿安排：不限/可拼房/各住各的")
    budget_level = Column(String(100), nullable=True, comment="消费水平（多选，逗号分隔）：穷游/经济/舒适/轻奢")
    travel_pace = Column(String(20), nullable=True, comment="旅游节奏：特种兵/适中/慢悠悠/不限")

    # 个人信息
    good_at_photo = Column(String(10), nullable=True, comment="拍照技能：一般/擅长/大师")
    user_male_count = Column(Integer, nullable=True, comment="男生人数")
    user_female_count = Column(Integer, nullable=True, comment="女生人数")
    contact_wechat = Column(String(100), nullable=True, comment="私密微信号，仅本帖授权且解锁后可见")
    contact_consent = Column(Boolean, nullable=False, default=False, server_default="0", comment="发帖者显式授权展示微信")

    # 其他偏好（JSON存储，可选）
    preferences = Column(Text, nullable=True, comment="其他偏好")

    # 组队 + 社交热度
    team_size = Column(Integer, nullable=True, comment="队伍目标总人数（含队长）= people_max + 1")
    team_status = Column(String(20), default="recruiting", index=True, comment="组队状态: recruiting/full/closed")
    view_count = Column(Integer, default=0, comment="浏览量（去重后登录用户数）")
    like_count = Column(Integer, default=0, comment="点赞数")

    # 时间戳
    created_at = Column(DateTime, server_default=func.now(), comment="创建时间")
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间")

    def __repr__(self):
        return f"<Companion {self.id}: {self.user_name} - {self.travel_date}>"


class TeamMember(Base):
    """组队成员表（队长也是一条 role=leader 的成员记录）"""
    __tablename__ = "team_members"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    companion_id = Column(Integer, nullable=False, index=True, comment="所属行程帖ID")
    user_id = Column(Integer, nullable=False, index=True, comment="成员用户ID")
    role = Column(String(10), default="member", comment="角色: leader/member")
    status = Column(String(20), default="pending", index=True,
                    comment="状态: pending/approved/rejected/removed/quit")
    flight_status = Column(String(10), default="none",
                           comment="机票状态(自我声明): none/searching/booked")
    message = Column(String(200), nullable=True, comment="申请附言")
    created_at = Column(DateTime, server_default=func.now(), comment="申请时间")
    handled_at = Column(DateTime, nullable=True, comment="队长处理时间")

    def __repr__(self):
        return f"<TeamMember {self.id}: c{self.companion_id} u{self.user_id} {self.status}>"


class CompanionLike(Base):
    """行程点赞表（user_id + companion_id 唯一）"""
    __tablename__ = "companion_likes"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    companion_id = Column(Integer, nullable=False, index=True, comment="行程帖ID")
    user_id = Column(Integer, nullable=False, index=True, comment="点赞用户ID")
    created_at = Column(DateTime, server_default=func.now(), comment="点赞时间")


class CompanionView(Base):
    """浏览去重表（同一登录用户对同一帖只计一次）"""
    __tablename__ = "companion_views"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    companion_id = Column(Integer, nullable=False, index=True, comment="行程帖ID")
    user_id = Column(Integer, nullable=False, index=True, comment="浏览用户ID")
    created_at = Column(DateTime, server_default=func.now(), comment="首次浏览时间")


class Comment(Base):
    """帖子留言表"""
    __tablename__ = "comments"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    companion_id = Column(Integer, nullable=False, index=True, comment="所属搭子帖ID")
    user_id = Column(String(50), nullable=False, index=True, comment="留言用户ID")
    content = Column(String(500), nullable=False, comment="留言内容")
    created_at = Column(DateTime, server_default=func.now(), comment="创建时间")

    def __repr__(self):
        return f"<Comment {self.id} on companion {self.companion_id}>"


class ContactExchange(Base):
    """交换微信申请表（双向：帖主和留言者都可发起）"""
    __tablename__ = "contact_exchanges"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    companion_id = Column(Integer, nullable=False, index=True, comment="关联的搭子帖ID")
    from_user_id = Column(Integer, nullable=False, index=True, comment="发起方用户ID")
    to_user_id = Column(Integer, nullable=False, index=True, comment="接收方用户ID")
    message = Column(String(200), nullable=True, comment="申请附言")
    status = Column(String(20), default="pending", index=True, comment="状态: pending/accepted/rejected")
    created_at = Column(DateTime, server_default=func.now(), comment="发起时间")
    handled_at = Column(DateTime, nullable=True, comment="处理时间")

    def __repr__(self):
        return f"<ContactExchange {self.id}: {self.from_user_id}->{self.to_user_id} {self.status}>"


class ContactUnlock(Base):
    """Lifetime directional viewer→publisher unlock, also the monthly debit ledger.

    No FK cascade: deleting a post must never erase usage or lifetime entitlement.
    charged_month is the Beijing calendar month; timestamps are UTC.
    """
    __tablename__ = "contact_unlocks"
    __table_args__ = (UniqueConstraint("viewer_id", "publisher_id", name="uq_contact_viewer_publisher"),)

    id = Column(Integer, primary_key=True)
    viewer_id = Column(String(50), nullable=False, index=True)
    publisher_id = Column(String(50), nullable=False)
    charged_month = Column(String(7), nullable=False, index=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)


class UserMembership(Base):
    """用户会员表"""
    __tablename__ = "user_memberships"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    user_id = Column(String(50), unique=True, nullable=False, index=True, comment="用户ID")
    tier = Column(String(20), default="free", comment="会员等级: free/basic/vip")
    guide_used = Column(Integer, default=0, comment="AI攻略已用次数")
    publish_used = Column(Integer, default=0, comment="发布已用次数")
    expired_at = Column(DateTime, nullable=True, comment="到期时间")
    created_at = Column(DateTime, server_default=func.now(), comment="创建时间")
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间")

    def __repr__(self):
        return f"<UserMembership {self.user_id}: {self.tier}>"


class Ledger(Base):
    """AA 记账本：分享邀请码拉人。base_currency 是内部记账基准（第一笔账的币种），结算时可任选币种展示"""
    __tablename__ = "ledgers"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    name = Column(String(50), nullable=False, comment="账本名称")
    base_currency = Column(String(3), nullable=True, comment="记账基准币种：建账本时不用选，第一笔账记成什么币种就是什么")
    owner_id = Column(Integer, nullable=False, index=True, comment="创建人用户ID")
    invite_code = Column(String(32), nullable=False, unique=True, index=True, comment="分享邀请码")
    created_at = Column(DateTime, server_default=func.now())


class LedgerMember(Base):
    __tablename__ = "ledger_members"
    __table_args__ = (UniqueConstraint("ledger_id", "user_id", name="uq_ledger_member"),)

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    ledger_id = Column(Integer, nullable=False, index=True)
    user_id = Column(Integer, nullable=False, index=True)
    joined_at = Column(DateTime, server_default=func.now())


class LedgerExpense(Base):
    """一笔支出。金额一律存最小货币单位（分/日元）整数，记账时锁定汇率"""
    __tablename__ = "ledger_expenses"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    ledger_id = Column(Integer, nullable=False, index=True)
    title = Column(String(50), nullable=False, comment="用途，如 晚饭/租车")
    payer_id = Column(Integer, nullable=False, comment="谁付的钱")
    creator_id = Column(Integer, nullable=False, comment="谁记的账")
    currency = Column(String(3), nullable=False, comment="支付币种")
    amount_minor = Column(Integer, nullable=False, comment="支付金额（支付币种最小单位）")
    rate = Column(Float, nullable=False, comment="1 支付币种 = rate 结算币种（记账时锁定）")
    base_amount_minor = Column(Integer, nullable=False, comment="折合结算币种金额（最小单位）")
    created_at = Column(DateTime, server_default=func.now())


class LedgerShare(Base):
    """每笔支出里每个人摊多少（结算币种最小单位）。平摊之外的分法以后只改这里的写入"""
    __tablename__ = "ledger_shares"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    expense_id = Column(Integer, nullable=False, index=True)
    user_id = Column(Integer, nullable=False, index=True)
    share_minor = Column(Integer, nullable=False)


class FxRate(Base):
    """汇率缓存：1 USD = rate 该币种（open.er-api.com 每日更新）"""
    __tablename__ = "fx_rates"

    currency = Column(String(3), primary_key=True)
    rate = Column(Float, nullable=False)
    fetched_at = Column(DateTime, nullable=False)


class CompanionFavorite(Base):
    """收藏路线：不参与组队，只是存下来以后照着走。存一份路线快照，原帖删了也还在"""
    __tablename__ = "companion_favorites"
    __table_args__ = (UniqueConstraint("user_id", "companion_id", name="uq_favorite_user_companion"),)

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    user_id = Column(Integer, nullable=False, index=True)
    companion_id = Column(Integer, nullable=False, index=True)
    route_json = Column(Text, nullable=False, comment="收藏时的路线快照")
    duration_days = Column(Integer, nullable=True)
    author_name = Column(String(50), nullable=True)
    created_at = Column(DateTime, server_default=func.now())


class Report(Base):
    """举报：先落库，运营在数据库里处理（status 改 handled）"""
    __tablename__ = "reports"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    reporter_id = Column(Integer, nullable=False, index=True)
    target_type = Column(String(20), nullable=False, comment="companion=行程帖 / user=用户")
    target_id = Column(Integer, nullable=False, index=True)
    reason = Column(String(20), nullable=False)
    detail = Column(String(200), nullable=True)
    status = Column(String(20), nullable=False, default="pending", index=True)
    created_at = Column(DateTime, server_default=func.now())


class UserBlock(Base):
    """拉黑：双向生效——双方互相看不到帖子，也不能查看对方微信"""
    __tablename__ = "user_blocks"
    __table_args__ = (UniqueConstraint("blocker_id", "blocked_id", name="uq_user_block"),)

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    blocker_id = Column(Integer, nullable=False, index=True)
    blocked_id = Column(Integer, nullable=False, index=True)
    created_at = Column(DateTime, server_default=func.now())


class NotifyCredit(Base):
    """微信一次性订阅消息：用户每点一次「允许」只能收一条，这里记还剩几条可发"""
    __tablename__ = "notify_credits"

    user_id = Column(Integer, primary_key=True)
    credits = Column(Integer, nullable=False, default=0)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class Feedback(Base):
    """意见箱 / 留言板：用户提「想加哪些地方」「想要什么功能」，大家可以 +1；运营把做完的标成 done"""
    __tablename__ = "feedbacks"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    user_id = Column(Integer, nullable=False, index=True)
    kind = Column(String(20), nullable=False, index=True, comment="place=想加的地方 / feature=功能建议 / other=其他")
    place = Column(String(50), nullable=True, comment="想加的地方名（kind=place 时）")
    content = Column(String(300), nullable=False)
    votes = Column(Integer, nullable=False, default=1, comment="+1 人数（含提的人自己）")
    status = Column(String(20), nullable=False, default="open", index=True, comment="open=待处理 / done=已加上")
    reply = Column(String(200), nullable=True, comment="官方回复")
    created_at = Column(DateTime, server_default=func.now())


class FeedbackVote(Base):
    """意见 +1：一人一票"""
    __tablename__ = "feedback_votes"
    __table_args__ = (UniqueConstraint("feedback_id", "user_id", name="uq_feedback_vote"),)

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    feedback_id = Column(Integer, nullable=False, index=True)
    user_id = Column(Integer, nullable=False, index=True)
    created_at = Column(DateTime, server_default=func.now())


class Event(Base):
    """运营埋点：搜索有没有结果、打开小程序。只记行为，不记内容以外的个人信息。"""
    __tablename__ = "events"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    user_id = Column(Integer, nullable=True, index=True, comment="没登录为空")
    kind = Column(String(20), nullable=False, index=True, comment="search=关键词搜 / match=按路线匹配 / voice_find=语音找搭子 / open=打开小程序")
    hit = Column(Integer, nullable=True, comment="搜索类：结果条数")
    keyword = Column(String(100), nullable=True, comment="搜索词（看大家搜什么搜不到）")
    created_at = Column(DateTime, server_default=func.now(), index=True)
