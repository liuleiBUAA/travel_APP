"""组队人数：队长手动维护已有人数/目标人数，状态按规则推算。

状态（对外）：
- recruiting 组队中
- formed     已成团：已有人数 >= 目标人数，或队长手动点了「已成团」（存为 team_status='full'）
- ended      已结束：出发日期已过
"""
import json
from datetime import date

from fastapi import HTTPException

MAX_TEAM = 20
# 「🔥热门」门槛：点赞或浏览（登录用户去重）任一达到即算
HOT_LIKES = 5
HOT_VIEWS = 50
STATUS_TEXT = {'recruiting': '组队中', 'formed': '已成团', 'ended': '已结束'}


def current_count(c) -> int:
    return (c.user_male_count or 0) + (c.user_female_count or 0)


def target_size(c) -> int:
    """目标总人数；老帖没存 team_size 时按 已有人数 + 想找人数上限 推算。"""
    if c.team_size:
        return c.team_size
    try:
        people_max = int(json.loads(c.seeking or '{}').get('people_max') or 2)
    except (ValueError, TypeError):
        people_max = 2
    return current_count(c) + people_max


def team_info(c, today: date = None) -> dict:
    today = today or date.today()
    cur, size = current_count(c), target_size(c)
    if c.travel_date and c.travel_date < today:
        status = 'ended'
    elif c.team_status == 'full' or cur >= size:
        status = 'formed'
    else:
        status = 'recruiting'
    return {
        'team_size': size,
        'current_count': cur,
        'missing_count': max(0, size - cur) if status == 'recruiting' else 0,
        'team_status': status,
        'team_status_text': STATUS_TEXT[status],
        'manual_formed': c.team_status == 'full',
        'is_hot': (c.like_count or 0) >= HOT_LIKES or (c.view_count or 0) >= HOT_VIEWS,
    }


def update_team(c, male: int, female: int, size: int, formed: bool) -> None:
    """队长修改人数；校验不过抛 400。"""
    for v in (male, female, size):
        if v < 0 or v > MAX_TEAM:
            raise HTTPException(400, f'人数需在 0~{MAX_TEAM} 之间')
    cur = male + female
    if cur < 1:
        raise HTTPException(400, '已有人数至少 1 人（含你自己）')
    if size < cur:
        raise HTTPException(400, '目标人数不能少于已有人数')
    c.user_male_count, c.user_female_count, c.team_size = male, female, size
    c.team_status = 'full' if formed else 'recruiting'
