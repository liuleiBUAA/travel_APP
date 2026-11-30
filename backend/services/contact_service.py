"""Explicit post consent + lifetime publisher unlocks with monthly Beijing quotas.

SQLite BEGIN IMMEDIATE locks before any read/check/debit, including first usage.
The UNIQUE(viewer_id, publisher_id) ledger constraint is the final duplicate guard.
No process-local locks, in-memory counters, or payment/upgrade behavior.
"""
import os
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import text

from models import Companion, ContactUnlock, UserMembership

BEIJING = ZoneInfo('Asia/Shanghai')
DEFAULT_LIMITS = {'free': 3, 'basic': 20, 'vip': 60}
TIER_NAMES = {'free': '免费用户', 'basic': '基础会员', 'vip': 'VIP会员'}


def utc_now():
    return datetime.now(timezone.utc)


def contact_tiers():
    """Configure nonnegative quotas via CONTACT_LIMIT_FREE/BASIC/VIP."""
    return {tier: {'name': TIER_NAMES[tier], 'contact_limit': max(0, int(os.environ.get(f'CONTACT_LIMIT_{tier.upper()}', limit)))}
            for tier, limit in DEFAULT_LIMITS.items()}


def membership_status(db, viewer_id, now=None):
    now = now or utc_now()
    month = now.astimezone(BEIJING).strftime('%Y-%m')
    membership = db.query(UserMembership).filter_by(user_id=str(viewer_id)).first()
    tier = 'free'
    if membership and membership.tier in DEFAULT_LIMITS:
        expiry = membership.expired_at
        # SQLite DateTime stores legacy UTC timestamps without a timezone.
        if expiry is not None and expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)
        if expiry is None or expiry > now:
            tier = membership.tier
    tiers = contact_tiers()
    limit = tiers[tier]['contact_limit']
    used = db.query(ContactUnlock).filter_by(viewer_id=str(viewer_id), charged_month=month).count()
    return {'success': True, 'tier': tier, 'tier_name': tiers[tier]['name'],
            'contact_month': month, 'contact_limit': limit, 'contact_used': used,
            'contact_remaining': max(0, limit - used), 'tiers': tiers, 'pricing_pending': True}


def contact_status(db, companion_id, viewer_id, unlock=False):
    """Caller owns a fresh Session. Only POST takes the SQLite writer lock."""
    try:
        if unlock:
            # Acquire the database lock BEFORE reading post/consent/usage/entitlement.
            db.execute(text('BEGIN IMMEDIATE'))
        companion = db.query(Companion).filter_by(id=companion_id).first()
        if companion is None:
            raise HTTPException(404, '行程不存在')
        quota = membership_status(db, viewer_id)
        result = {'success': True, 'unlocked': False, 'available': False,
                  **{k: quota[k] for k in ('contact_limit', 'contact_used', 'contact_remaining')}}
        wechat = (companion.contact_wechat or '').strip()
        reason = '发布者尚未授权查看本帖微信' if not companion.contact_consent else ('发布者尚未填写微信号' if not wechat else None)
        if reason:
            if unlock:
                raise HTTPException(403, reason)
            return {**result, 'reason': reason}
        result['available'] = True
        mine = str(companion.user_id) == str(viewer_id)
        existing = db.query(ContactUnlock).filter_by(viewer_id=str(viewer_id), publisher_id=str(companion.user_id)).first()
        if unlock and not mine and existing is None:
            if quota['contact_remaining'] <= 0:
                raise HTTPException(403, '本月查看微信额度已用完，请下月再试')
            db.add(ContactUnlock(viewer_id=str(viewer_id), publisher_id=str(companion.user_id), charged_month=quota['contact_month']))
            db.flush()
            result['contact_used'] += 1
            result['contact_remaining'] -= 1
        result['unlocked'] = mine or existing is not None or unlock
        if result['unlocked']:
            result['wechat_id'] = wechat
        if unlock:
            db.commit()
        return result
    except Exception:
        db.rollback()
        raise
