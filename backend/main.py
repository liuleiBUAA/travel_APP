#!/usr/bin/env python3
"""
找搭子小程序后端 - FastAPI
核心功能：发布行程 → 生成路线 → 匹配算法

Harness Engineering 集成：
- hooks: 自动验证 API 返回格式、记录指标、检测慢接口
- constraints: 权限边界、循环检测
"""

from fastapi import FastAPI, HTTPException, Header, Depends, UploadFile, File
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, StrictBool, StrictStr
from typing import List, Optional, Dict, Any
from datetime import datetime, date, timedelta
import json
import sys
import os
from pathlib import Path

# 添加 backend 和 travel_guide 到路径
sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "travel_guide"))

# ==================== Harness 集成 ====================
from harness import harness
from harness.constraints import PermissionBoundary

# 创建权限边界
boundary = PermissionBoundary()

# 注册自定义 Hook：API 返回后检查数据完整性
@harness.on("after_api_call")
async def check_data_integrity(context):
    """检查返回数据中不应包含的敏感信息"""
    result = context.get("result", {})
    if not isinstance(result, dict):
        return

    sensitive_keys = ["password", "secret", "token", "openid", "session_key"]
    found = [k for k in result if k in sensitive_keys]
    if found:
        harness.record_violation(f"API返回包含敏感字段: {found}", {"endpoint": context.get("endpoint", "")})

# 注册自定义 Hook：错误发生时记录详情
@harness.on("on_error")
async def log_error_detail(context):
    """记录错误详情到经验库"""
    error = context.get("error", "")
    endpoint = context.get("endpoint", "")
    print(f"🔴 Harness 错误捕获 [{endpoint}]: {error[:100]}")

# Harness 健康检查端点（仅开发环境使用）
# ==================== end Harness ====================

from database import init_db, get_db
from services.route_service import RouteService
from services.match_service import MatchService
from services.place_normalize import normalize_cities, normalize_place
from services.auth_service import (wx_code2session, login_or_register, get_current_user,
                                    register_web, login_web, update_profile, verify_token)
from services.wx_service import msg_sec_check, get_wxacode_unlimited
from services.team_service import team_info, update_team, current_count, date_info, windows_overlap, MAX_FLEX
from services.safety_service import hidden_user_ids, is_blocked_between
from services import notify_service
from services.llm_service import parse_intent
from models import User

app = FastAPI(title="找搭子小程序API", version="1.0.0")

# 景点图片静态托管。挂在 /api/ 下是为了复用 nginx 现有的 /api/ 代理，生产不用改 nginx
from fastapi.staticfiles import StaticFiles
_attractions_dir = Path(__file__).parent.parent / "travel_guide" / "data" / "images"
if _attractions_dir.exists():
    app.mount("/api/static/attractions", StaticFiles(directory=str(_attractions_dir)), name="attractions")

# 交通图（市内/城市间地形图）静态托管
_maps_dir = Path(__file__).parent.parent / "travel_guide" / "data" / "maps"
if _maps_dir.exists():
    app.mount("/api/static/maps", StaticFiles(directory=str(_maps_dir)), name="maps")

# 用户上传图片（自定义路线图/手账等）静态托管。目录不存在则自动创建
_uploads_dir = Path(__file__).parent / "uploads"
_uploads_dir.mkdir(parents=True, exist_ok=True)
app.mount("/api/static/uploads", StaticFiles(directory=str(_uploads_dir)), name="uploads")

# CORS配置 - 修复：使用白名单替代 *
ALLOWED_ORIGINS = [
    "https://ht.awesometravelpartner.cn",
    "https://awesometravelpartner.cn",
    "http://localhost:8080",
    "http://localhost:3000",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 静态图片（景点图/交通图/用户上传图）文件名不变内容就不变：让手机缓存 30 天，第二次打开不用再下载。
# 注意：以后换图请换文件名，同名覆盖的话已缓存的手机最多 30 天后才看到新图。
STATIC_CACHE_SECONDS = 30 * 24 * 3600


@app.middleware("http")
async def cache_static_images(request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/static/") and response.status_code in (200, 304):
        response.headers["Cache-Control"] = f"public, max-age={STATIC_CACHE_SECONDS}"
    return response


# 初始化数据库
init_db()

# 服务实例
route_service = RouteService()
match_service = MatchService()

# ==================== 鉴权依赖 ====================
def get_current_user_from_token(authorization: Optional[str] = Header(None)) -> User:
    """统一鉴权：从 Authorization header 获取当前用户"""
    if not authorization:
        raise HTTPException(status_code=401, detail="未登录，请先登录")

    # 验证 token
    payload = verify_token(authorization)
    if not payload:
        raise HTTPException(status_code=401, detail="Token 无效或已过期")

    # 从数据库获取用户
    db = next(get_db())
    try:
        user = db.query(User).filter(User.id == payload["uid"]).first()
        if not user:
            raise HTTPException(status_code=401, detail="用户不存在")
        return user
    finally:
        db.close()

def _get_display_name(db, user_id_str: str, fallback_name: str) -> str:
    """从 User 表获取最新昵称，user_id 可能是整数字符串或旧格式如 'user_xxx'"""
    try:
        uid = int(user_id_str)
        owner = db.query(User).filter(User.id == uid).first()
        if owner and owner.nickname:
            return owner.nickname
    except (ValueError, TypeError):
        pass
    return fallback_name

def get_optional_user(authorization: Optional[str] = Header(None)) -> Optional[User]:
    """可选鉴权：token 存在时返回用户，不存在返回 None"""
    if not authorization:
        return None
    try:
        payload = verify_token(authorization)
        if not payload:
            return None
        db = next(get_db())
        try:
            return db.query(User).filter(User.id == payload["uid"]).first()
        finally:
            db.close()
    except:
        return None


# ==================== 数据模型 ====================

class RouteGenerateRequest(BaseModel):
    """路线生成请求"""
    mode: str  # "recommend" | "manual" | "destination"
    cities: Optional[List[str]] = None  # 手动模式：城市列表
    destinations: Optional[List[str]] = None  # 目的地模式：目的地名称
    travel_month: Optional[int] = None  # 推荐模式：旅行月份
    duration_days: Optional[int] = None  # 推荐模式：天数
    manual_route: Optional[Dict[str, Any]] = None  # 手动输入的完整路线

    # 推荐模式额外参数（完整推荐算法）
    region: Optional[str] = None  # 区域筛选：Europe/Asia/North_America/Oceania
    countries: Optional[List[str]] = None  # 国家筛选：["法国", "意大利"]
    tags: Optional[List[str]] = None  # 标签筛选：["自然风光", "人文历史"]
    start_city: Optional[str] = None  # 起点城市（推荐算法用）

    # 路线生成选项
    force_gateway_departure: Optional[bool] = False  # 是否强制从大城市出发/离开（默认否：首个城市进、最后城市走）
    force_order: Optional[bool] = False  # 是否保持输入顺序
    same_day_max_hours: Optional[float] = 4.0  # 单日最大行程时间（小时）
    start_node: Optional[str] = None  # 指定起始城市（路线生成用）
    end_node: Optional[str] = None  # 指定结束城市
    transport_preference: Optional[str] = "auto"  # 交通偏好：auto/train/flight
    options_display_mode: Optional[str] = "compact"  # 显示模式：compact/detailed


class CompanionContactRequest(BaseModel):
    contact_wechat: StrictStr  # 仅本帖授权且解锁后可见
    contact_consent: StrictBool  # 只接受 JSON 布尔值，不接受字符串或数字

    def confirmed_wechat(self) -> str:
        wechat = self.contact_wechat.strip()
        if not wechat:
            raise HTTPException(400, "请填写微信号")
        if len(wechat) > 100:
            raise HTTPException(400, "微信号不能超过 100 个字符")
        if not self.contact_consent:
            raise HTTPException(400, "请确认授权查看本帖微信号")
        return wechat


@app.exception_handler(RequestValidationError)
async def redact_private_contact_validation_error(request, exc):
    # Missing fields can make Pydantic include the entire submitted body in `input`.
    if request.scope.get("endpoint") in (publish_companion, update_companion_contact):
        exc = RequestValidationError([{k: error[k] for k in ("loc", "msg", "type")} for error in exc.errors()])
    return await request_validation_exception_handler(request, exc)


class CompanionPublishRequest(CompanionContactRequest):
    """发布找搭子请求 - 已修复：user_id 和 user_name 从 token 自动获取"""
    route_json: Dict[str, Any]  # 完整的路线JSON（自定义帖 route_type="custom"）
    travel_date: str  # "2026-05-01"
    duration_days: Optional[int] = None  # 行程天数（自定义帖可不填）
    flexibility_days: int = 3  # 时间灵活度（老字段，前后对称）
    flex_before_days: Optional[int] = None  # 最多提前几天出发（滑块）
    flex_after_days: Optional[int] = None   # 最多推后几天出发（滑块）
    seeking: Optional[Dict[str, Any]] = None  # {"people_min": 1, "people_max": 2, "gender": "不限"}（自定义帖可不填，默认找1-2人不限）

    # 出行偏好（必填）
    transport_mode: Optional[str] = "不限"  # 交通方式
    accommodation: Optional[str] = "不限"  # 住宿安排
    budget_level: Optional[str] = "经济"  # 消费水平（多选，逗号分隔）
    travel_pace: Optional[str] = "不限"  # 旅游节奏：特种兵/适中/慢悠悠/不限

    # 个人信息
    good_at_photo: Optional[str] = "不限"  # 拍照技能：不限/一般/擅长/大师
    user_male_count: int = 0  # 男生人数
    user_female_count: int = 1  # 女生人数

    preferences: Optional[Dict[str, Any]] = None  # 其他偏好


class VoiceAssistantRequest(BaseModel):
    """语音助手对话请求：传整段对话历史，后端无状态。"""
    messages: List[Dict[str, str]]  # [{"role":"user"|"assistant","content":str}, ...]


class CompanionMatchRequest(BaseModel):
    """匹配搜索请求"""
    route_json: Dict[str, Any]
    travel_date: str
    time_flexibility_days: int = 7  # 老字段：前后对称
    time_before_days: Optional[int] = None  # 搜索区间：最多提前几天
    time_after_days: Optional[int] = None   # 搜索区间：最多推后几天

    # 匹配模式：fuzzy=模糊(只看时间+地点,免费) / precise=精确(叠加偏好筛选)
    match_mode: str = "precise"

    # 用户偏好（用于匹配计算）
    transport_mode: Optional[str] = "不限"
    accommodation: Optional[str] = "不限"
    budget_level: Optional[str] = "经济"
    travel_pace: Optional[str] = "不限"
    good_at_photo: Optional[str] = "不限"
    user_male_count: int = 0  # 男生人数
    user_female_count: int = 1  # 女生人数

    # 找搭子筛选条件（可选）
    people_min: Optional[int] = None  # 找搭子最少人数
    people_max: Optional[int] = None  # 找搭子最多人数
    gender: Optional[str] = None  # 性别要求（"不限"/"男"/"女"）


# ==================== Auth 数据模型 ====================

class WxLoginRequest(BaseModel):
    """微信登录请求"""
    code: str  # wx.login() 返回的 code
    nickname: Optional[str] = None
    avatar_url: Optional[str] = None


class WebRegisterRequest(BaseModel):
    """网页注册请求"""
    username: str
    password: str
    nickname: Optional[str] = None


class WebLoginRequest(BaseModel):
    """网页登录请求"""
    username: str
    password: str


class UpdateProfileRequest(BaseModel):
    """更新资料请求 - 已修复：不需要token参数"""
    nickname: Optional[str] = None
    gender: Optional[str] = None
    avatar_url: Optional[str] = None
    # 旅行名片字段（可选）
    bio: Optional[str] = None
    budget_level: Optional[str] = None
    good_at_photo: Optional[str] = None
    accommodation_pref: Optional[str] = None
    travel_pace: Optional[str] = None
    driving: Optional[str] = None
    tags: Optional[str] = None
    mbti: Optional[str] = None
    zodiac: Optional[str] = None
    wechat_id: Optional[str] = None


# 名片选择字段的合法值（"" 表示清空）
PROFILE_FIELD_OPTIONS = {
    "budget_level": ["穷游", "经济", "舒适", "轻奢"],
    "good_at_photo": ["一般", "擅长", "大师"],
    "accommodation_pref": ["不限", "可拼房", "各住各的"],
    "travel_pace": ["特种兵", "适中", "慢悠悠", "不限"],
    "driving": ["不会开车", "会开但尽量不开", "愿意当司机"],
    "mbti": ["INTJ", "INTP", "ENTJ", "ENTP", "INFJ", "INFP", "ENFJ", "ENFP",
             "ISTJ", "ISFJ", "ESTJ", "ESFJ", "ISTP", "ISFP", "ESTP", "ESFP"],
    "zodiac": ["白羊座", "金牛座", "双子座", "巨蟹座", "狮子座", "处女座",
               "天秤座", "天蝎座", "射手座", "摩羯座", "水瓶座", "双鱼座"],
}


def _profile_card_dict(user: User) -> dict:
    """用户旅行名片字段（对外展示用）"""
    return {
        "bio": getattr(user, "bio", None),
        "budget_level": getattr(user, "budget_level", None),
        "good_at_photo": getattr(user, "good_at_photo", None),
        "accommodation_pref": getattr(user, "accommodation_pref", None),
        "travel_pace": getattr(user, "travel_pace", None),
        "driving": getattr(user, "driving", None),
        "mbti": getattr(user, "mbti", None),
        "zodiac": getattr(user, "zodiac", None),
        "tags": [t for t in (getattr(user, "tags", None) or "").split(",") if t],
    }


# ==================== API路由 ====================

@app.get("/")
async def root():
    return {
        "message": "找搭子小程序API",
        "version": "1.0.0",
        "endpoints": [
            "POST /api/auth/wx-login - 微信登录",
            "GET /api/auth/me - 获取当前用户",
            "POST /api/routes/generate - 生成路线",
            "POST /api/companions/publish - 发布找搭子",
            "POST /api/companions/match - 匹配搜索",
            "GET /api/companions/list - 获取所有发布",
            "GET /api/companions/my - 获取我的发布",
            "GET /api/companions/{id} - 获取行程详情",
        ]
    }


# ==================== 用户认证 ====================

@app.post("/api/auth/wx-login")
def wx_login(req: WxLoginRequest):
    """微信小程序登录（code换token）"""
    session = wx_code2session(req.code)
    if not session:
        raise HTTPException(status_code=400, detail="微信登录失败，code无效")

    db = next(get_db())
    try:
        result = login_or_register(
            db,
            openid=session["openid"],
            union_id=session.get("unionid"),
            nickname=req.nickname,
            avatar_url=req.avatar_url,
            login_type="miniprogram"
        )
        return {"success": True, **result}
    finally:
        db.close()


@app.get("/api/auth/me")
async def get_me(current_user: User = Depends(get_current_user_from_token)):
    """获取当前登录用户信息 - 已修复：从 Authorization header 获取 token"""
    return {
        "success": True,
        "user_id": current_user.id,
        "nickname": current_user.nickname,
        "avatar_url": current_user.avatar_url,
        "gender": current_user.gender,
        "wechat_id": getattr(current_user, "wechat_id", None),
        **_profile_card_dict(current_user)
    }


@app.post("/api/auth/register")
async def web_register(req: WebRegisterRequest):
    """网页版注册"""
    db = next(get_db())
    try:
        result = register_web(db, req.username, req.password, req.nickname)
        return {"success": True, **result}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    finally:
        db.close()


@app.post("/api/auth/login")
async def web_login(req: WebLoginRequest):
    """网页版登录"""
    db = next(get_db())
    try:
        result = login_web(db, req.username, req.password)
        return {"success": True, **result}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    finally:
        db.close()


@app.post("/api/auth/update-profile")
async def api_update_profile(req: UpdateProfileRequest, current_user: User = Depends(get_current_user_from_token)):
    """更新用户资料 - 已修复：从 Authorization header 获取 token"""
    db = next(get_db())
    try:
        # 🔒 安全修复：从鉴权中间件获取的 current_user 更新资料
        # current_user 来自已关闭的session，需在本session重新查询
        user = db.query(User).filter(User.id == current_user.id).first()
        if not user:
            raise HTTPException(status_code=401, detail="用户不存在")

        if req.nickname:
            user.nickname = req.nickname
        if req.gender:
            user.gender = req.gender
        if req.avatar_url:
            user.avatar_url = req.avatar_url

        # 旅行名片：bio 过内容安全检测
        if req.bio is not None:
            bio = req.bio.strip()
            if len(bio) > 200:
                raise HTTPException(status_code=400, detail="自我介绍最多200字")
            if bio:
                check = msg_sec_check(bio, user.openid, scene=1)
                if not check["pass"]:
                    raise HTTPException(status_code=400, detail="自我介绍包含违规内容，请修改")
            user.bio = bio or None

        # 名片选择字段：校验合法值（传 "" 清空）
        for field, options in PROFILE_FIELD_OPTIONS.items():
            value = getattr(req, field)
            if value is not None:
                if value and value not in options:
                    raise HTTPException(status_code=400, detail=f"{field} 取值无效")
                setattr(user, field, value or None)

        if req.tags is not None:
            tag_list = [t.strip() for t in req.tags.split(",") if t.strip()]
            if len(tag_list) > 10:
                raise HTTPException(status_code=400, detail="标签最多10个")
            user.tags = ",".join(tag_list) or None

        # 微信号（私密字段，传 "" 清空）
        if req.wechat_id is not None:
            wechat = req.wechat_id.strip()
            if len(wechat) > 100:
                raise HTTPException(status_code=400, detail="微信号过长")
            user.wechat_id = wechat or None

        db.commit()
        db.refresh(user)

        return {
            "success": True,
            "user_id": user.id,
            "nickname": user.nickname,
            "avatar_url": user.avatar_url,
            "gender": user.gender,
            "wechat_id": getattr(user, "wechat_id", None),
            **_profile_card_dict(user)
        }
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    finally:
        db.close()


@app.post("/api/routes/generate")
@harness.api_guard  # Harness 守卫：自动计时 + 验证返回格式
async def generate_route(request: RouteGenerateRequest):
    """
    生成路线JSON
    支持三种模式：
    1. recommend: 基于月份和天数推荐
    2. destination: 基于目的地列表生成
    3. manual: 手动输入路线（标准化格式）
    """
    try:
        if request.mode == "recommend":
            if not request.travel_month or not request.duration_days:
                raise HTTPException(400, "推荐模式需要提供travel_month和duration_days")

            result = route_service.recommend_route(
                month=request.travel_month,
                days=request.duration_days,
                destinations=request.destinations or [],
                region=request.region,
                countries=request.countries,
                tags=request.tags,
                start_city=request.start_city,
                force_gateway_departure=request.force_gateway_departure,
                force_order=request.force_order,
                same_day_max_hours=request.same_day_max_hours,
                transport_preference=request.transport_preference,
                options_display_mode=request.options_display_mode
            )

        elif request.mode == "destination":
            if not request.cities:
                raise HTTPException(400, "目的地模式需要提供cities列表")

            result = route_service.generate_from_cities(
                cities=request.cities,
                force_gateway_departure=request.force_gateway_departure,
                force_order=request.force_order,
                same_day_max_hours=request.same_day_max_hours,
                start_node=request.start_node,
                end_node=request.end_node,
                region=request.region,
                transport_preference=request.transport_preference,
                options_display_mode=request.options_display_mode
            )

        elif request.mode == "manual":
            if not request.manual_route:
                raise HTTPException(400, "手动模式需要提供manual_route")
            if not request.region:
                raise HTTPException(400, "手动模式需要提供region（Europe/North_America/Asia/Oceania）")
            if not request.countries or len(request.countries) == 0:
                raise HTTPException(400, "手动模式需要选择至少一个国家")

            result = route_service.format_manual_route(
                route=request.manual_route,
                region=request.region,
                countries=request.countries
            )

        else:
            raise HTTPException(400, f"不支持的模式: {request.mode}")

        # Harness 传感器：自动验证路线结构和业务约束
        if isinstance(result, dict):
            route_issues = harness.validate_route_json(result)
            if route_issues:
                print(f"⚠️ Harness 路线验证 [{request.mode}]: {'; '.join(route_issues)}")

        return {
            "success": True,
            "route": result
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, f"路线生成失败: {str(e)}")


# 图片上传配置
_UPLOAD_ALLOWED_EXT = {"jpg": "jpg", "jpeg": "jpg", "png": "png", "webp": "webp"}
_UPLOAD_ALLOWED_MIME = {
    "image/jpeg": "jpg", "image/png": "png", "image/webp": "webp",
}
_UPLOAD_MAX_BYTES = 5 * 1024 * 1024  # 单张 5MB


@app.post("/api/upload/image")
@harness.api_guard
async def upload_image(file: UploadFile = File(...),
                       current_user: User = Depends(get_current_user_from_token)):
    """上传图片（自定义路线图/手账等），返回可访问 URL。
    - 仅允许登录用户上传
    - 格式白名单：jpg/png/webp
    - 大小上限：5MB
    - 存到 backend/uploads/，经 /api/static/uploads 静态托管
    """
    import uuid

    # 校验 MIME 类型
    content_type = (file.content_type or "").lower()
    ext = _UPLOAD_ALLOWED_MIME.get(content_type)
    if not ext:
        # MIME 不可信时兜底看扩展名
        fname = (file.filename or "").lower()
        suffix = fname.rsplit(".", 1)[-1] if "." in fname else ""
        ext = _UPLOAD_ALLOWED_EXT.get(suffix)
    if not ext:
        raise HTTPException(400, "只支持 jpg/png/webp 格式的图片")

    # 读取并校验大小
    content = await file.read()
    if len(content) == 0:
        raise HTTPException(400, "图片内容为空")
    if len(content) > _UPLOAD_MAX_BYTES:
        raise HTTPException(400, "图片过大，单张请控制在 5MB 以内")

    # 生成唯一文件名并写盘
    filename = f"{current_user.id}_{uuid.uuid4().hex}.{ext}"
    dest = _uploads_dir / filename
    try:
        dest.write_bytes(content)
    except Exception as e:
        raise HTTPException(500, f"图片保存失败: {str(e)}")

    return {
        "success": True,
        "url": f"/api/static/uploads/{filename}",
        "filename": filename,
    }


def _clamp_flex(v, default):
    v = default if v is None else v
    return max(0, min(MAX_FLEX, int(v)))


@app.post("/api/companions/publish")
@harness.api_guard  # Harness 守卫：自动计时 + 验证返回格式 + 异常捕获
async def publish_companion(request: CompanionPublishRequest, current_user: User = Depends(get_current_user_from_token)):
    """发布找搭子信息 - 已修复：从 token 获取 user_id"""
    wechat = request.confirmed_wechat()
    # Harness 约束：发布前验证数据完整性
    # user_id 来自 token；私密微信号不进入校验/日志
    publish_data = {**request.model_dump(exclude={"contact_wechat"}), "user_id": str(current_user.id)}
    issues = harness.validate_companion_data(publish_data)
    if issues:
        print(f"⚠️ Harness 数据验证: {issues}")

    db = next(get_db())

    try:
        from models import Companion

        # 🔒 安全修复：从 token 解析的 current_user 获取真实 user_id，不信任请求体
        # 🚀 性能优化：提取城市列表到独立字段，用于快速搜索
        cities_list = []
        route_type = ''
        if request.route_json and isinstance(request.route_json, dict):
            cities_list = request.route_json.get('cities', []) or []
            route_type = request.route_json.get('route_type', '')
        # 🇨🇳 国内粒度归一化：勾的可能是「北京·朝阳区」或「故宫博物院」，
        #    这里把折算出的城市名（北京）一并写进 cities 字段，
        #    这样搜「北京」也能搜到只勾了故宫的帖子。展示仍用 route_json 里的原始地点名。
        norm_cities = normalize_cities(cities_list)
        search_names = list(cities_list) + [c for c in norm_cities if c not in cities_list]
        cities_str = ','.join(search_names) if search_names else ''
        from migrate_place_names import standardize
        cities_str = standardize(cities_str, '')     # 追加地名库标准名（福岡→福冈），匹配更稳

        # 自定义帖校验：必须有地点，且文字/图片至少填一个
        if route_type == 'custom':
            if not cities_list:
                raise HTTPException(400, "自定义帖需至少选择一个地点")
            custom_text = (request.route_json.get('custom_text') or '').strip()
            custom_images = request.route_json.get('custom_images') or []
            if not custom_text and not custom_images:
                raise HTTPException(400, "自定义帖需至少填写一句话或上传一张图")

        # 天数兜底：自定义帖可不填，缺省用城市数或 1
        duration_days = request.duration_days
        if not duration_days or duration_days < 1:
            duration_days = len(cities_list) if cities_list else 1

        # seeking 兜底：自定义帖可不填，缺省找 1-2 人不限
        seeking = request.seeking or {"people_min": 1, "people_max": 2, "gender": "不限"}

        # 创建发布记录
        companion = Companion(
            user_id=str(current_user.id),  # ✅ 从鉴权中间件获取，转字符串匹配列类型
            user_name=current_user.nickname or f"旅行者{current_user.id}",  # ✅ 从数据库获取
            route_json=json.dumps(request.route_json, ensure_ascii=False),
            cities=cities_str,  # ✅ 独立存储城市列表
            travel_date=datetime.strptime(request.travel_date, "%Y-%m-%d").date(),
            duration_days=duration_days,
            flexibility_days=request.flexibility_days,
            flex_before_days=_clamp_flex(request.flex_before_days, request.flexibility_days),
            flex_after_days=_clamp_flex(request.flex_after_days, request.flexibility_days),
            seeking=json.dumps(seeking, ensure_ascii=False),
            transport_mode=request.transport_mode,
            accommodation=request.accommodation,
            budget_level=request.budget_level,
            travel_pace=request.travel_pace,
            good_at_photo=request.good_at_photo,
            user_male_count=request.user_male_count,
            user_female_count=request.user_female_count,
            team_size=request.user_male_count + request.user_female_count + int(seeking.get("people_max") or 2),
            contact_wechat=wechat,
            contact_consent=True,
            preferences=json.dumps(request.preferences or {}, ensure_ascii=False)
        )

        db.add(companion)
        # Save the private default in the same transaction, only if still unset.
        db.query(User).filter(
            User.id == current_user.id,
            User.wechat_id.is_(None) | (User.wechat_id == ""),
        ).update({User.wechat_id: wechat}, synchronize_session=False)
        db.commit()
        db.refresh(companion)

        # 新搭子提醒：通知同期同城（或附近）的帖子主人。提醒失败不影响发帖，只记日志
        try:
            from services.buddy_alert import alert_matching_owners
            alert_matching_owners(db, companion)
        except Exception as e:
            print(f"⚠️ 新搭子提醒失败（帖子已发布成功）: {e}")

        return {
            "success": True,
            "companion_id": companion.id,
            "message": "发布成功"
        }

    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise HTTPException(500, "发布失败，请稍后重试") from None
    finally:
        db.close()


@app.post("/api/companions/match")
@harness.api_guard  # Harness 守卫
async def match_companions(request: CompanionMatchRequest,
                           current_user: Optional[User] = Depends(get_optional_user)):
    """匹配相似路线的搭子"""
    db = next(get_db())

    try:
        from models import Companion

        # 解析目标日期范围
        target_date = datetime.strptime(request.travel_date, "%Y-%m-%d").date()
        before = _clamp_flex(request.time_before_days, request.time_flexibility_days)
        after = _clamp_flex(request.time_after_days, request.time_flexibility_days)
        date_start = target_date - timedelta(days=before)
        date_end = target_date + timedelta(days=after)

        # 时间维度：我的出发区间和帖子的出发区间有重叠就算对得上。
        # SQL 先粗筛（帖子区间最多再外扩 MAX_FLEX 天），再逐条判断重叠
        q = db.query(Companion).filter(
            Companion.travel_date >= date_start - timedelta(days=MAX_FLEX),
            Companion.travel_date <= date_end + timedelta(days=MAX_FLEX)
        )
        if current_user is not None:
            q = q.filter(Companion.user_id != str(current_user.id))
            hidden = hidden_user_ids(db, current_user)
            if hidden:
                q = q.filter(Companion.user_id.notin_(hidden))
        companions = [c for c in q.all() if windows_overlap(c, date_start, date_end)]

        # 计算匹配度
        from services.place_service import match as place_match
        from services.card_cover import card_cover
        is_precise = (request.match_mode == "precise")  # 精确模式才叠加偏好筛选
        matches = []
        for companion in companions:
            companion_route = json.loads(companion.route_json)

            # 性别匹配过滤（基于男女人数）
            seeking = json.loads(companion.seeking)
            seeking_gender = seeking.get("gender", "不限")

            # ========== 组成 / 人数 / 性别：必填项，双向都要对上（模糊、精确两档都生效）==========
            my_size = (request.user_male_count or 0) + (request.user_female_count or 0)
            c_male = getattr(companion, "user_male_count", 0) or 0
            c_female = getattr(companion, "user_female_count", 0) or 0
            c_size = c_male + c_female
            # 1. 对方想找的性别 → 我们的组成要符合（不限 / 有男生 / 有女生 / 一男一女情侣）
            if not _gender_ok(seeking_gender, request.user_male_count or 0, request.user_female_count or 0):
                continue
            # 2. 我想找的性别 → 对方的组成要符合
            if not _gender_ok(request.gender or "不限", c_male, c_female):
                continue
            # 3. 人数：我们几个人要在对方想找的人数范围里；对方几个人要在我想找的人数范围里
            their_min, their_max = seeking.get("people_min") or 1, seeking.get("people_max") or 10
            # 队长改过人数（已经招到人了）：还差几个人，就最多再收几个
            info = team_info(companion)
            if info["team_status"] == "formed":
                continue                     # 已成团的不再推荐
            if info["team_status"] == "recruiting":
                their_max = min(their_max, info["missing_count"])
                their_min = min(their_min, their_max)
            if my_size and not (their_min <= my_size <= their_max):
                continue
            if request.people_min is not None or request.people_max is not None:
                my_min = request.people_min if request.people_min is not None else 1
                my_max = request.people_max if request.people_max is not None else 10
                if c_size and not (my_min <= c_size <= my_max):
                    continue

            # 计算路线相似度
            similarity = match_service.calculate_route_similarity(
                request.route_json,
                companion_route
            )

            # 🌍 城市名不完全一样时，按地名库对远近（福冈 vs 别府 算附近，福冈 vs 东京 算同国家）
            want_cities = (request.route_json or {}).get("cities") or []
            their_cities = [x for x in (companion.cities or "").split(",") if x] or companion_route.get("cities") or []
            place_score, place_reason = place_match(want_cities, their_cities)
            similarity = max(similarity, place_score)

            # ⭐ 关键：时间对上之外，城市至少要对上一个（同城/附近/同国家）
            if similarity == 0:
                continue

            # ========== 偏好硬性筛选（仅精确模式生效）==========
            companion_transport = getattr(companion, "transport_mode", "不限")
            companion_accom = getattr(companion, "accommodation", "不限")
            companion_budget = getattr(companion, "budget_level", "经济")
            companion_pace = getattr(companion, "travel_pace", "不限") or "不限"
            if is_precise:
                # 1. 交通方式筛选
                user_transport = request.transport_mode or "不限"

                # 定义交通方式兼容性
                def transport_compatible(t1, t2):
                    if t1 == "不限" or t2 == "不限":
                        return True
                    if t1 == "混合" or t2 == "混合":
                        return True
                    return t1 == t2

                if not transport_compatible(user_transport, companion_transport):
                    continue  # 交通方式不兼容，跳过

                # 2. 住宿安排筛选
                user_accom = request.accommodation or "不限"

                def accommodation_compatible(a1, a2):
                    if a1 == "不限" or a2 == "不限":
                        return True
                    if {a1, a2} == {"可拼房", "各住各的"}:
                        return False  # 利益冲突，无法凑一起
                    return a1 == a2

                if not accommodation_compatible(user_accom, companion_accom):
                    continue  # 住宿安排不兼容，跳过

                # 3. 消费水平筛选（必须有交集）；用户没填则视为"不限"不筛
                if request.budget_level:
                    user_budgets = set(request.budget_level.split(','))
                    companion_budgets = set(companion_budget.split(',')) if ',' in companion_budget else {companion_budget}
                    if not (user_budgets & companion_budgets):  # 无交集
                        continue  # 消费水平无交集，跳过

                # 4. 旅游节奏筛选（特种兵 vs 慢悠悠 为利益冲突，直接排除）
                user_pace = request.travel_pace or "不限"

                def pace_compatible(p1, p2):
                    if p1 == "不限" or p2 == "不限":
                        return True
                    if {p1, p2} == {"特种兵", "慢悠悠"}:
                        return False  # 一个赶景点一个躺平，凑不到一起
                    return True

                if not pace_compatible(user_pace, companion_pace):
                    continue  # 旅游节奏冲突，跳过

            # ========== 计算分数（仅用于排序）==========
            # 计算时间契合度
            time_score = match_service.calculate_time_score(
                target_date,
                companion.travel_date,
                max(before, after)
            )

            # 计算偏好匹配度（仅用于排序，不做筛选）
            preference_score = match_service.calculate_preference_match(
                {
                    "transport_mode": companion_transport,
                    "accommodation": companion_accom,
                    "budget_level": companion_budget,
                    "travel_pace": companion_pace,
                    "good_at_photo": getattr(companion, "good_at_photo", "不限")
                },
                {
                    "transport_mode": request.transport_mode or "不限",
                    "accommodation": request.accommodation or "不限",
                    "budget_level": request.budget_level or "经济",
                    "travel_pace": request.travel_pace or "不限",
                    "good_at_photo": request.good_at_photo or "不限"
                }
            )

            # 综合分数：路线40% + 时间20% + 偏好40%（仅用于排序）
            total_score = similarity * 0.4 + time_score * 0.2 + preference_score * 0.4

            # 所有硬性条件已通过，加入结果
            if True:  # 改为始终通过（硬性条件已在前面筛选）
                cover, cover_label = card_cover(companion_route, their_cities, want_cities)
                matches.append({
                    "companion_id": companion.id,
                    "match_reason": place_reason,
                    "cities": their_cities,
                    "cover": cover,
                    "cover_label": cover_label,
                    "like_count": getattr(companion, "like_count", 0) or 0,
                    "user_name": _get_display_name(db, companion.user_id, companion.user_name),
                    "route": companion_route,
                    "travel_date": companion.travel_date.strftime("%Y-%m-%d"),
                    "duration_days": companion.duration_days,
                    "seeking": json.loads(companion.seeking),
                    "preferences": json.loads(companion.preferences) if companion.preferences else {},
                    "transport_mode": getattr(companion, "transport_mode", "不限"),
                    "accommodation": getattr(companion, "accommodation", "不限"),
                    "budget_level": getattr(companion, "budget_level", "经济"),
                    "travel_pace": getattr(companion, "travel_pace", "不限"),
                    "good_at_photo": getattr(companion, "good_at_photo", "不限"),
                    "user_male_count": getattr(companion, "user_male_count", 0),
                    "user_female_count": getattr(companion, "user_female_count", 1),
                    "current_people": f"{getattr(companion, 'user_male_count', 0)}男{getattr(companion, 'user_female_count', 1)}女",
                    **team_info(companion),
                    **date_info(companion),
                    "match_score": round(total_score, 2),
                    "similarity_score": round(similarity, 2),
                    "time_score": round(time_score, 2),
                    "preference_score": round(preference_score, 2)
                })

        # 按匹配度排序
        matches.sort(key=lambda x: x["match_score"], reverse=True)

        return {
            "success": True,
            "count": len(matches),
            "matches": matches
        }

    except Exception as e:
        raise HTTPException(500, f"匹配失败: {str(e)}")


def _gender_ok(want: str, male: int, female: int) -> bool:
    """want=想找的性别；male/female=对方队伍的男女人数。
    找「女」= 对方全是女生；找「男」= 全是男生；找「情侣」= 正好一男一女；「不限」都行。"""
    if want == "男":
        return male > 0 and female == 0
    if want == "女":
        return female > 0 and male == 0
    if want == "情侣":
        return male == 1 and female == 1
    return True


def _team_sort_key(Companion):
    """列表排序：组队中(0) → 已成团(1) → 已结束/已出发(2)，与 team_service.team_info 规则一致。"""
    from sqlalchemy import case, func as sa_func
    cur = sa_func.coalesce(Companion.user_male_count, 0) + sa_func.coalesce(Companion.user_female_count, 0)
    return case(
        (Companion.travel_date < date.today(), 2),
        (Companion.team_status == "full", 1),
        ((Companion.team_size.isnot(None)) & (cur >= Companion.team_size), 1),
        else_=0,
    )


def _precise_ok(c, male=None, female=None, gender=None, people_min=None, people_max=None,
                transport=None, accommodation=None, budget=None, pace=None):
    """搜搭子的精准条件，规则和 /api/companions/match 一致；没填的条件不筛。
    组成/性别/人数双向对：对方想找的性别和人数要容得下我们，我想找的性别和人数要容得下对方。"""
    seek = json.loads(c.seeking or "{}")
    c_male, c_female = c.user_male_count or 0, c.user_female_count or 0
    if male is not None or female is not None:
        m, f = male or 0, female or 0
        if not _gender_ok(seek.get("gender", "不限"), m, f):
            return False
        their_min, their_max = seek.get("people_min") or 1, seek.get("people_max") or 10
        info = team_info(c)
        if info["team_status"] == "recruiting":
            their_max = min(their_max, info["missing_count"])
            their_min = min(their_min, their_max)
        if m + f and not (their_min <= m + f <= their_max):
            return False
    if not _gender_ok(gender or "不限", c_male, c_female):
        return False
    if (people_min is not None or people_max is not None) and c_male + c_female:
        if not ((people_min or 1) <= c_male + c_female <= (people_max or 10)):
            return False
    ct, ca, cp = c.transport_mode or "不限", c.accommodation or "不限", c.travel_pace or "不限"
    if transport and "不限" not in (transport, ct) and "混合" not in (transport, ct) and transport != ct:
        return False
    if accommodation and "不限" not in (accommodation, ca) and accommodation != ca:
        return False
    if budget and not (set(budget.split(",")) & set((c.budget_level or "经济").split(","))):
        return False
    if pace and {pace, cp} == {"特种兵", "慢悠悠"}:
        return False
    return True


@app.get("/api/companions/search")
def search_companions(keyword: str = "", limit: int = 20, offset: int = 0,
                            date_center: Optional[str] = None, date_range: int = 7,
                            date_before: Optional[int] = None, date_after: Optional[int] = None,
                            recruiting_only: bool = True,
                            male_count: Optional[int] = None, female_count: Optional[int] = None,
                            gender: Optional[str] = None, people_min: Optional[int] = None,
                            people_max: Optional[int] = None, transport_mode: Optional[str] = None,
                            accommodation: Optional[str] = None, budget_level: Optional[str] = None,
                            travel_pace: Optional[str] = None,
                            current_user: Optional[User] = Depends(get_optional_user)):
    """按目的地关键词搜索搭子 - 城市/国家均可命中，已剔除自己的发布。
    date_center + date_range：只要出发日期在 date_center 前后 date_range 天内的；
    recruiting_only（默认开）：只要还缺人的（未出发、未手动成团、人没满）。"""
    keyword = keyword.strip()
    if not keyword and not date_center:
        raise HTTPException(400, "请输入搜索关键词或选择出发日期")

    db = next(get_db())
    try:
        from models import Companion
        from sqlalchemy import or_

        # 🔍 城市 OR 国家：cities 字段存城市名，route_json 里含 countries 数组，
        #     两者任一命中即可——这样搜"日本""瑞士"等国家名也能搜到（老数据无需迁移）
        # 🇨🇳 国内粒度：搜「故宫博物院」时也一并按折算出的城市「北京」搜一遍，
        #     这样只勾了「北京·东城区」的帖子也能命中（老数据同样覆盖）。
        kws = [keyword]
        norm_kw = normalize_place(keyword)
        if norm_kw and norm_kw != keyword:
            kws.append(norm_kw)
        query = db.query(Companion)
        # 🌍 关键词能在全球地名库里对上时，按远近匹配（同城 > 附近/同一大区 > 同国家），不再只认字面包含
        from services.place_service import resolve as place_resolve, match as place_match
        place = place_resolve(keyword) if keyword else None
        if keyword and not place:
            conds = []
            for kw in kws:
                conds.append(Companion.cities.like(f"%{kw}%"))
                conds.append(Companion.route_json.like(f"%{kw}%"))
            query = query.filter(or_(*conds))
        if date_center:
            try:
                center = datetime.strptime(date_center, "%Y-%m-%d").date()
            except ValueError:
                raise HTTPException(400, "日期格式应为 YYYY-MM-DD")
            # 搜索区间 [出发日-提前, 出发日+推后] 与帖子出发区间有重叠即可
            win_start = center - timedelta(days=_clamp_flex(date_before, date_range))
            win_end = center + timedelta(days=_clamp_flex(date_after, date_range))
            query = query.filter(Companion.travel_date >= win_start - timedelta(days=MAX_FLEX),
                                 Companion.travel_date <= win_end + timedelta(days=MAX_FLEX))
        if recruiting_only:
            query = query.filter(_team_sort_key(Companion) == 0)
        # 🙋 剔除自己的发布（已登录时）
        if current_user is not None:
            query = query.filter(Companion.user_id != str(current_user.id))
            hidden = hidden_user_ids(db, current_user)
            if hidden:
                query = query.filter(Companion.user_id.notin_(hidden))
        query = query.order_by(_team_sort_key(Companion), Companion.created_at.desc())
        reasons = {}
        prefs = dict(male=male_count, female=female_count, gender=gender, people_min=people_min,
                     people_max=people_max, transport=transport_mode, accommodation=accommodation,
                     budget=budget_level, pace=travel_pace)
        if place:
            pool = [c for c in query.all() if (not date_center or windows_overlap(c, win_start, win_end))
                    and _precise_ok(c, **prefs)]
            scored = []
            for c in pool:
                score, reason = place_match([keyword], [x for x in (c.cities or "").split(",") if x])
                if not score and any(k in (c.cities or "") or k in (c.route_json or "") for k in kws):
                    score = 1.0          # 老帖字面包含关键词（如国家名写在 route_json 里）也算
                if score:
                    scored.append((score, c))
                    reasons[c.id] = reason
            scored.sort(key=lambda t: -t[0])  # 稳定排序：同分时保留组队中优先、新帖优先
            companions = [c for _, c in scored][offset:offset + limit]
        elif date_center:
            companions = [c for c in query.all() if windows_overlap(c, win_start, win_end)
                          and _precise_ok(c, **prefs)][offset:offset + limit]
        else:
            companions = query.limit(limit).offset(offset).all()

        result = []
        for c in companions:
            # 从 User 表获取最新昵称
            display_name = _get_display_name(db, c.user_id, c.user_name)
            result.append({
                "companion_id": c.id,
                "match_reason": reasons.get(c.id, ""),
                "like_count": getattr(c, "like_count", 0) or 0,
                "user_name": display_name,
                "route": json.loads(c.route_json),
                "travel_date": c.travel_date.strftime("%Y-%m-%d"),
                "duration_days": c.duration_days,
                "seeking": json.loads(c.seeking),
                "transport_mode": getattr(c, "transport_mode", "不限"),
                "accommodation": getattr(c, "accommodation", "不限"),
                "budget_level": getattr(c, "budget_level", "经济"),
                "travel_pace": getattr(c, "travel_pace", "不限"),
                "good_at_photo": getattr(c, "good_at_photo", "不限"),
                "user_male_count": getattr(c, "user_male_count", 0),
                "user_female_count": getattr(c, "user_female_count", 1),
                "current_people": f"{getattr(c, 'user_male_count', 0)}男{getattr(c, 'user_female_count', 1)}女",
                **team_info(c),
                **date_info(c),
                "created_at": c.created_at.strftime("%Y-%m-%d %H:%M")
            })

        return {
            "success": True,
            "keyword": keyword,
            "count": len(result),
            "data": result
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, f"搜索失败: {str(e)}")


@app.get("/api/companions/list")
def list_companions(limit: int = 20, offset: int = 0, sort: str = "latest",
                          current_user: Optional[User] = Depends(get_optional_user)):
    """获取所有发布列表（登录时剔除拉黑关系里的人）。
    sort=hot：热门路线，只看未出发的，按点赞、浏览从高到低。"""
    db = next(get_db())

    try:
        from models import Companion

        hidden = hidden_user_ids(db, current_user)
        query = db.query(Companion)
        if hidden:
            query = query.filter(Companion.user_id.notin_(hidden))
        if sort == "hot":
            from sqlalchemy import func as sa_func
            query = query.filter(Companion.travel_date >= date.today())
            order = (sa_func.coalesce(Companion.like_count, 0).desc(), sa_func.coalesce(Companion.view_count, 0).desc(),
                     Companion.created_at.desc())
        else:
            order = (_team_sort_key(Companion), Companion.created_at.desc())
        companions = query\
            .order_by(*order)\
            .limit(limit)\
            .offset(offset)\
            .all()

        result = []
        for c in companions:
            # 从 User 表获取最新昵称
            display_name = _get_display_name(db, c.user_id, c.user_name)
            result.append({
                "companion_id": c.id,
                "like_count": getattr(c, "like_count", 0) or 0,
                "user_name": display_name,
                "route": json.loads(c.route_json),
                "travel_date": c.travel_date.strftime("%Y-%m-%d"),
                "duration_days": c.duration_days,
                "seeking": json.loads(c.seeking),
                "transport_mode": getattr(c, "transport_mode", "不限"),
                "accommodation": getattr(c, "accommodation", "不限"),
                "budget_level": getattr(c, "budget_level", "经济"),
                "travel_pace": getattr(c, "travel_pace", "不限"),
                "good_at_photo": getattr(c, "good_at_photo", "不限"),
                "user_male_count": getattr(c, "user_male_count", 0),
                "user_female_count": getattr(c, "user_female_count", 1),
                "current_people": f"{getattr(c, 'user_male_count', 0)}男{getattr(c, 'user_female_count', 1)}女",
                **team_info(c),
                **date_info(c),
                "created_at": c.created_at.strftime("%Y-%m-%d %H:%M")
            })

        return {
            "success": True,
            "count": len(result),
            "data": result
        }

    except Exception as e:
        raise HTTPException(500, f"查询失败: {str(e)}")


@app.get("/api/companions/my")
async def get_my_companions(current_user: User = Depends(get_current_user_from_token), limit: int = 20, offset: int = 0):
    """获取当前用户发布的行程 - 已修复：从 token 获取 user_id"""
    db = next(get_db())

    try:
        from models import Companion

        # 🔒 安全修复：从鉴权中间件获取的 current_user 查询，不信任 query 参数
        # 使用 str() 确保类型匹配（user_id 是 String 列）
        companions = db.query(Companion)\
            .filter(Companion.user_id == str(current_user.id))\
            .order_by(Companion.created_at.desc())\
            .limit(limit)\
            .offset(offset)\
            .all()

        result = []
        for c in companions:
            # 从 User 表获取最新昵称
            display_name = _get_display_name(db, c.user_id, c.user_name)
            result.append({
                "companion_id": c.id,
                "view_count": getattr(c, "view_count", 0) or 0,
                "like_count": getattr(c, "like_count", 0) or 0,
                "user_name": display_name,
                "route": json.loads(c.route_json),
                "travel_date": c.travel_date.strftime("%Y-%m-%d"),
                "duration_days": c.duration_days,
                "seeking": json.loads(c.seeking),
                "transport_mode": getattr(c, "transport_mode", "不限"),
                "accommodation": getattr(c, "accommodation", "不限"),
                "budget_level": getattr(c, "budget_level", "经济"),
                "travel_pace": getattr(c, "travel_pace", "不限"),
                "good_at_photo": getattr(c, "good_at_photo", "不限"),
                "user_male_count": getattr(c, "user_male_count", 0),
                "user_female_count": getattr(c, "user_female_count", 1),
                "current_people": f"{getattr(c, 'user_male_count', 0)}男{getattr(c, 'user_female_count', 1)}女",
                **team_info(c),
                **date_info(c),
                "created_at": c.created_at.strftime("%Y-%m-%d %H:%M")
            })

        return {
            "success": True,
            "count": len(result),
            "data": result
        }

    except Exception as e:
        raise HTTPException(500, f"查询失败: {str(e)}")


@app.get("/api/companions/{companion_id}")
def get_companion_detail(companion_id: int, current_user: Optional[User] = Depends(get_optional_user)):
    """获取行程详情"""
    db = next(get_db())

    try:
        from models import Companion

        companion = db.query(Companion).filter(Companion.id == companion_id).first()
        if not companion:
            raise HTTPException(404, "行程不存在")
        if current_user is not None and str(current_user.id) != str(companion.user_id) \
                and is_blocked_between(db, current_user.id, companion.user_id):
            raise HTTPException(403, "你们之间存在拉黑关系，无法查看")

        # 从 User 表获取最新昵称
        display_name = _get_display_name(db, companion.user_id, companion.user_name)

        # 作者旅行名片（供详情页作者卡片渲染）
        author = None
        try:
            owner = db.query(User).filter(User.id == int(companion.user_id)).first()
            if owner:
                author = {
                    "user_id": owner.id,
                    "nickname": owner.nickname,
                    "avatar_url": owner.avatar_url,
                    **_profile_card_dict(owner)
                }
        except (ValueError, TypeError):
            pass

        from services.card_cover import card_cover
        _route = json.loads(companion.route_json)
        cover, cover_label = card_cover(_route, [x for x in (companion.cities or "").split(",") if x] or _route.get("cities") or [])
        return {
            "success": True,
            "data": {
                "companion_id": companion.id,
                "cover": cover,                 # 详情页头图 + 分享卡片图 + 海报背景
                "cover_label": cover_label,
                "user_id": companion.user_id,
                "user_name": display_name,
                "author": author,
                "is_mine": current_user is not None and str(current_user.id) == str(companion.user_id),
                "route": json.loads(companion.route_json),
                "travel_date": companion.travel_date.strftime("%Y-%m-%d"),
                "duration_days": companion.duration_days,
                "flexibility_days": companion.flexibility_days,
                "seeking": json.loads(companion.seeking),
                "transport_mode": getattr(companion, "transport_mode", "不限"),
                "accommodation": getattr(companion, "accommodation", "不限"),
                "budget_level": getattr(companion, "budget_level", "经济"),
                "travel_pace": getattr(companion, "travel_pace", "不限"),
                "good_at_photo": getattr(companion, "good_at_photo", "不限"),
                "user_male_count": getattr(companion, "user_male_count", 0),
                "user_female_count": getattr(companion, "user_female_count", 1),
                "current_people": f"{getattr(companion, 'user_male_count', 0)}男{getattr(companion, 'user_female_count', 1)}女",
                **team_info(companion),
                **date_info(companion),
                "preferences": json.loads(companion.preferences) if companion.preferences else {},
                # 浏览量只给发帖人自己看；别人只看到点赞数
                "view_count": (getattr(companion, "view_count", 0) or 0) if current_user is not None and str(current_user.id) == str(companion.user_id) else None,
                "like_count": getattr(companion, "like_count", 0) or 0,
                "liked_by_me": _liked_by_me(db, companion.id, current_user),
                "favorited_by_me": _favorited_by_me(db, companion.id, current_user),
                "created_at": companion.created_at.strftime("%Y-%m-%d %H:%M")
            }
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, f"查询失败: {str(e)}")


@app.delete("/api/companions/{companion_id}")
async def delete_companion(companion_id: int, current_user: User = Depends(get_current_user_from_token)):
    """删除自己发布的行程"""
    db = next(get_db())
    try:
        from models import Companion

        companion = db.query(Companion).filter(Companion.id == companion_id).first()
        if not companion:
            raise HTTPException(404, "行程不存在")
        if str(companion.user_id) != str(current_user.id):
            raise HTTPException(403, "只能删除自己发布的行程")

        # SQLite 会复用最大的已删 id：收藏改挂到负数键（-收藏id）上，
        # 否则下一条新帖拿到同一个 id，别人的收藏会错连到新帖。快照内容不受影响。
        from models import CompanionFavorite
        db.query(CompanionFavorite).filter(CompanionFavorite.companion_id == companion_id) \
            .update({CompanionFavorite.companion_id: -CompanionFavorite.id}, synchronize_session=False)
        db.delete(companion)
        db.commit()
        return {"success": True, "message": "已删除"}
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(500, f"删除失败: {str(e)}")
    finally:
        db.close()


# ==================== 用户主页 ====================

def _blocked_by_me(db, viewer, user_id):
    if viewer is None:
        return False
    from models import UserBlock
    return db.query(UserBlock).filter_by(blocker_id=viewer.id, blocked_id=user_id).first() is not None


@app.get("/api/users/{user_id}/profile")
async def get_user_profile(user_id: int, current_user: Optional[User] = Depends(get_optional_user)):
    """用户公开主页：昵称/头像/性别/旅行名片/发布数（无需登录）"""
    db = next(get_db())
    try:
        from models import Companion

        user = db.query(User).filter(User.id == user_id).first()
        if not user:
            raise HTTPException(404, "用户不存在")

        companion_count = db.query(Companion).filter(
            Companion.user_id == str(user.id)
        ).count()

        return {
            "success": True,
            "data": {
                "user_id": user.id,
                "nickname": user.nickname,
                "avatar_url": user.avatar_url,
                "gender": user.gender,
                "joined_at": user.created_at.strftime("%Y-%m") if user.created_at else None,
                "companion_count": companion_count,
                "blocked_by_me": _blocked_by_me(db, current_user, user.id),
                **_profile_card_dict(user)
            }
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, f"查询失败: {str(e)}")
    finally:
        db.close()


def _liked_by_me(db, companion_id, viewer):
    """当前用户是否已点赞该帖。"""
    if viewer is None:
        return False
    from models import CompanionLike
    return db.query(CompanionLike).filter(
        CompanionLike.companion_id == companion_id,
        CompanionLike.user_id == viewer.id,
    ).first() is not None


def _favorited_by_me(db, companion_id, viewer):
    if viewer is None:
        return False
    from models import CompanionFavorite
    return db.query(CompanionFavorite).filter_by(companion_id=companion_id, user_id=viewer.id).first() is not None


@app.post("/api/companions/{companion_id}/favorite")
def toggle_favorite(companion_id: int, current_user: User = Depends(get_current_user_from_token), db=Depends(get_db)):
    """收藏 / 取消收藏路线（不参与组队）。收藏时存路线快照。"""
    from models import Companion, CompanionFavorite
    fav = db.query(CompanionFavorite).filter_by(companion_id=companion_id, user_id=current_user.id).first()
    if fav:
        db.delete(fav)
        favorited = False
    else:
        companion = db.get(Companion, companion_id)
        if companion is None:
            raise HTTPException(404, "行程不存在")
        _notify_publisher(db, companion, f"{current_user.nickname or '有人'}收藏了你的路线", current_user.id)
        db.add(CompanionFavorite(user_id=current_user.id, companion_id=companion_id,
                                 route_json=companion.route_json, duration_days=companion.duration_days,
                                 author_name=_get_display_name(db, companion.user_id, companion.user_name)))
        favorited = True
    try:
        db.commit()
    except Exception:  # 并发重复点：唯一约束兜底
        db.rollback()
        favorited = _favorited_by_me(db, companion_id, current_user)
    return {"success": True, "favorited": favorited}


@app.get("/api/favorites")
def my_favorites(current_user: User = Depends(get_current_user_from_token), db=Depends(get_db)):
    """我收藏的路线。原帖还在就带最新状态，删了就用快照。"""
    from models import Companion, CompanionFavorite
    favs = db.query(CompanionFavorite).filter_by(user_id=current_user.id) \
        .order_by(CompanionFavorite.created_at.desc(), CompanionFavorite.id.desc()).all()
    return {"success": True, "data": [_favorite_item(db, f) for f in favs]}


@app.get("/api/favorites/{companion_id}")
def favorite_detail(companion_id: int, current_user: User = Depends(get_current_user_from_token), db=Depends(get_db)):
    """收藏路线详情页：原帖在就用最新内容，删了用快照（含每日行程 / 自写帖的正文和配图）。"""
    from models import CompanionFavorite
    f = db.query(CompanionFavorite).filter_by(user_id=current_user.id, companion_id=companion_id).first()
    if f is None:
        raise HTTPException(404, "没有收藏这条路线")
    return {"success": True, "data": _favorite_item(db, f)}


def _favorite_item(db, f):
    from models import Companion
    c = db.get(Companion, f.companion_id)
    item = {"companion_id": f.companion_id, "exists": c is not None,
            "route": json.loads(c.route_json if c else f.route_json),
            "duration_days": c.duration_days if c else f.duration_days,
            "user_name": _get_display_name(db, c.user_id, c.user_name) if c else f.author_name,
            "favorited_at": f.created_at.strftime("%Y-%m-%d") if f.created_at else ""}
    if c:
        item.update({"travel_date": c.travel_date.strftime("%Y-%m-%d"),
                     "like_count": c.like_count or 0, **team_info(c)})
    return item


@app.post("/api/companions/{companion_id}/view")
async def add_view(companion_id: int, current_user: Optional[User] = Depends(get_optional_user)):
    """浏览 +1（仅登录用户、同人去重；匿名不计数避免刷量）"""
    db = next(get_db())
    try:
        from models import Companion, CompanionView

        companion = db.query(Companion).filter(Companion.id == companion_id).first()
        if not companion:
            raise HTTPException(404, "行程不存在")

        if current_user is not None:
            seen = db.query(CompanionView).filter(
                CompanionView.companion_id == companion_id,
                CompanionView.user_id == current_user.id,
            ).first()
            if not seen:
                db.add(CompanionView(companion_id=companion_id, user_id=current_user.id))
                companion.view_count = (getattr(companion, "view_count", 0) or 0) + 1
                db.commit()
        is_owner = current_user is not None and str(current_user.id) == str(companion.user_id)
        return {"success": True, "view_count": (getattr(companion, "view_count", 0) or 0) if is_owner else None}
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(500, f"操作失败: {str(e)}")
    finally:
        db.close()


@app.post("/api/companions/{companion_id}/like")
async def toggle_like(companion_id: int, current_user: User = Depends(get_current_user_from_token)):
    """点赞 / 取消点赞（登录用户，唯一约束防刷）"""
    db = next(get_db())
    try:
        from models import Companion, CompanionLike

        companion = db.query(Companion).filter(Companion.id == companion_id).first()
        if not companion:
            raise HTTPException(404, "行程不存在")

        existing = db.query(CompanionLike).filter(
            CompanionLike.companion_id == companion_id,
            CompanionLike.user_id == current_user.id,
        ).first()
        if existing:
            db.delete(existing)
            companion.like_count = max(0, (getattr(companion, "like_count", 0) or 0) - 1)
            liked = False
        else:
            db.add(CompanionLike(companion_id=companion_id, user_id=current_user.id))
            companion.like_count = (getattr(companion, "like_count", 0) or 0) + 1
            liked = True
        db.commit()
        return {"success": True, "liked": liked, "like_count": companion.like_count}
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(500, f"操作失败: {str(e)}")
    finally:
        db.close()


@app.get("/api/destinations/popular")
async def get_popular_destinations(region: Optional[str] = None):
    """
    获取热门目的地城市列表
    ?region=欧洲 - 返回指定区域的城市
    无参数 - 返回所有区域
    """
    try:
        popular_data = route_service.get_popular_destinations(region)

        return {
            "success": True,
            **popular_data
        }
    except Exception as e:
        raise HTTPException(500, f"获取失败: {str(e)}")


@app.get("/api/destinations/search")
async def search_destinations(q: str = ""):
    """搜索目的地联想（国家+城市）"""
    try:
        suggestions = route_service.search_destinations(q)

        return {
            "success": True,
            # results 保留纯城市名数组，兼容旧版客户端
            "results": [s["name"] for s in suggestions if s["type"] == "city"],
            "suggestions": suggestions
        }
    except Exception as e:
        raise HTTPException(500, f"搜索失败: {str(e)}")


@app.get("/api/attractions/playbook")
async def get_attraction_playbook(name: str):
    """景点玩法 / 城市攻略详情（玩法页用）。

    富渲染所需的图片在这里挂：
    - 景点页（type=attraction）：hero 大图 + gallery 图集（按景点本名精确取图）
    - 城市页（type=city）：交通图 URL + 给 attractions 目录每项挂缩略图 + hero
    旧字段 sections/summary 原样保留，前端按 type 决定富渲染或回退。
    """
    from services.playbook_service import get_playbook_index
    from services.image_service import get_image_index
    playbook = get_playbook_index().get(name)
    if not playbook:
        raise HTTPException(404, "暂无该景点的玩法攻略")

    pb = dict(playbook)  # 浅拷贝，不改内存里的原始数据
    img = get_image_index()
    ptype = pb.get("type")

    if ptype == "city":
        # 城市页：交通图 + 景点目录缩略图 + hero（取第一个有图的景点作封面）
        tm = pb.get("transport_map")
        if tm:
            pb["transport_map_url"] = f"/api/static/maps/{tm}"
        # 一城两图：内部市内景点交通图（外部=transport_map 城市间图；内部=transport_map_inner 市内景点图）
        tmi = pb.get("transport_map_inner")
        if tmi:
            pb["transport_map_inner_url"] = f"/api/static/maps/{tmi}"
        hero = None
        attractions = []
        for a in pb.get("attractions", []):
            a = dict(a)
            # 优先用 image_alias（城市页景点名常带英文后缀/+号，与图库名对不上时显式映射）
            first = img.first_image(a.get("image_alias") or a["name"])
            if not first:
                # 无图景点不返回，避免城市页渲染灰块卡（铁律：不可以没有图）
                continue
            a["thumb"] = first["url"]
            if hero is None:
                hero = first["url"]
            attractions.append(a)
        if attractions:
            pb["attractions"] = attractions
        # hero 优先用城市同名首图，否则用第一个有图景点
        city_hero = img.first_image(pb.get("city", "")) or img.first_image(name) or img.first_image(pb.get("image_alias", ""))
        pb["hero"] = (city_hero["url"] if city_hero else hero)
    else:
        # 景点页：hero + gallery
        # 图库里的名字和攻略名对不上时（如攻略「羚羊谷」、图库「下午羚羊谷」），用 image_alias 取图
        pics = img.images_for(name, limit=6) or img.images_for(pb.get("image_alias", ""), limit=6)
        if pics:
            pb["hero"] = pics[0]["url"]
            pb["gallery"] = pics
        # 远郊景点专页可挂路线大图（如大洋路自驾路线图）
        rm = pb.get("route_map")
        if rm:
            pb["route_map_url"] = f"/api/static/maps/{rm}"

    return {"success": True, "playbook": pb}


@app.get("/api/attractions/search")
async def search_attractions(q: str, limit: int = 30):
    """攻略搜索：按 名称/别名/城市/国家 匹配，返回命中列表（带缩略图）。
    前端搜索框用：输入地名 → 命中卡片 → 点卡片跳详情页。"""
    from services.playbook_service import get_playbook_index
    from services.image_service import get_image_index
    results = get_playbook_index().search(q, limit=limit)
    img = get_image_index()
    for r in results:
        first = img.first_image(r["name"])
        r["thumb"] = first["url"] if first else None
    return {"success": True, "query": q, "count": len(results), "results": results}


@app.get("/api/places/suggest")
def places_suggest(q: str = "", limit: int = 8, country: str = ""):
    """地名输入补全（全球地名库，含小众城镇）；带 country 时只在该国里找。"""
    from services.place_service import suggest
    return {"success": True, "data": suggest(q, limit=min(max(limit, 1), 20), country=country or None)}


@app.get("/api/places/resolve")
def places_resolve(names: str = ""):
    """一串地名（逗号分隔）→ 地名库标准名 + 国家；对不上的 zh 为空，前端提示用户换个写法。"""
    from services.place_service import resolve, country_info
    out = []
    for n in [x.strip() for x in names.split(",") if x.strip()][:30]:
        r = resolve(n) or {}
        country = r.get("zh") if r.get("kind") == "country" else r.get("country")
        info = country_info(country) or {} if country else {}
        if info.get("cc") in ("SG", "MC", "VA"):      # 城市国家：既是国家也是城市
            r["kind"] = "place"
        out.append({"name": n, "kind": r.get("kind", ""), "zh": r.get("zh", ""),
                    "country": info.get("zh", ""), "cc": info.get("cc", ""), "region": info.get("region", "")})
    return {"success": True, "data": out}


@app.get("/api/places/countries")
def places_countries(q: str = ""):
    """发帖选国家：不传 q 给热门国家，传了按名字搜全部国家。"""
    from services.place_service import countries
    return {"success": True, "data": countries(q)}


@app.get("/api/places/hot")
def places_hot(country: str):
    """某国热门城市（攻略里有的在前，再按人口补）。"""
    from services.place_service import hot_cities
    return {"success": True, "data": hot_cities(country)}


@app.post("/api/voice/assistant")
# 用普通 def：里面调大模型、微信接口都是阻塞的，写成 async def 会卡住整个服务，一个人在等大模型时别人的请求全排队
def voice_assistant(request: VoiceAssistantRequest, current_user: Optional[User] = Depends(get_optional_user)):
    """语音对话式意图路由：
    小程序把整段对话历史发上来 → 内容安全审核最新用户句 → LLM 判意图+抽槽位+判是否追问 →
    按意图分发到已有业务接口；发布操作只解析参数返回"确认卡"，由前端二次确认后再真正 publish。

    返回:
        success, intent, reply(口语回话), need_more(是否在追问),
        slots(抽出的槽位), action(前端下一步该做什么), data(结果数据)
    """
    msgs = request.messages or []
    if not msgs:
        raise HTTPException(400, "messages 不能为空")

    # 1) 内容安全：审核最新一条用户消息（复用现成 msgSecCheck，未配 appid 时自动放行）
    last_user = next((m["content"] for m in reversed(msgs) if m.get("role") == "user"), "")
    # 微信要求传说话人真实 openid（假的会报错白等一趟），没登录就不审
    if last_user and current_user is not None and current_user.openid:
        try:
            ok = msg_sec_check(last_user, openid=current_user.openid, scene=2)
            if ok.get("pass") is False:
                return {
                    "success": True,
                    "intent": "blocked",
                    "reply": "你说的内容不太合适，换个说法吧~",
                    "need_more": False,
                    "slots": {},
                    "action": "none",
                    "data": None,
                }
        except Exception as e:
            print(f"⚠️ msg_sec_check 异常(放行): {e}")

    # 2) LLM 意图识别 + 槽位抽取 + 追问判断
    try:
        parsed = parse_intent(msgs)
    except Exception as e:
        print(f"⚠️ LLM parse_intent 失败: {e}")
        return {
            "success": True,
            "intent": "unknown",
            "reply": "我没太听清，能再说一遍吗？比如「找7月去日本的搭子」。",
            "need_more": True,
            "slots": {},
            "action": "retry",
            "data": None,
        }

    intent = parsed.get("intent", "unknown")
    slots = parsed.get("slots", {})
    reply = parsed.get("reply", "")
    need_more = parsed.get("need_more", False)

    base = {
        "success": True,
        "intent": intent,
        "reply": reply,
        "need_more": need_more,
        "slots": slots,
    }

    # 信息不全 → 直接把追问回话返回，前端继续录音补充（对话历史在前端累积）
    if need_more:
        base["action"] = "ask"
        base["data"] = None
        return base

    cities = slots.get("cities") or []
    travel_month = slots.get("travel_month")

    # 3) 按意图分发
    if intent == "find_companion":
        # 找搭子：按全球地名库对地点（同城 > 离得近 > 同国家），再按月份筛；全是代码规则，不靠大模型
        from services.place_service import match as place_match
        db = next(get_db())
        try:
            from models import Companion
            companions = (db.query(Companion).filter(Companion.travel_date >= date.today())
                          .order_by(Companion.travel_date).limit(500).all())
            if travel_month:
                companions = [c for c in companions if c.travel_date and c.travel_date.month == travel_month]
            my_m, my_f = slots.get("male_count"), slots.get("female_count")
            want_gender = slots.get("gender") or "不限"
            scored = []
            for c in companions:
                # 说了自己几男几女 / 想找什么性别：和发帖匹配一样双向筛（没说就不筛）
                seek = json.loads(c.seeking or "{}")
                if my_m is not None or my_f is not None:
                    m, f = my_m or 0, my_f or 0
                    if not _gender_ok(seek.get("gender", "不限"), m, f):
                        continue
                    if not ((seek.get("people_min") or 1) <= m + f <= (seek.get("people_max") or 10)):
                        continue
                if not _gender_ok(want_gender, c.user_male_count or 0, c.user_female_count or 0):
                    continue
                theirs = [x for x in (c.cities or "").split(",") if x]
                score, reason = place_match(cities, theirs) if cities else (0.5, "")
                if score > 0:
                    scored.append((score, reason, c))
            scored.sort(key=lambda t: (-t[0], t[2].travel_date))
            from services.card_cover import card_cover
            data = []
            for score, reason, c in scored[:30]:
                display_name = _get_display_name(db, c.user_id, c.user_name)
                route = json.loads(c.route_json)
                cs = [x for x in (c.cities or "").split(",") if x]
                cover, cover_label = card_cover(route, cs, cities)
                data.append({
                    "cover": cover,
                    "cover_label": cover_label,
                    "companion_id": c.id,
                    "user_name": display_name,
                    "route": json.loads(c.route_json),
                    "cities": [x for x in (c.cities or "").split(",") if x],
                    "travel_date": c.travel_date.strftime("%Y-%m-%d"),
                    "duration_days": c.duration_days,
                    "seeking": json.loads(c.seeking),
                    "current_people": f"{getattr(c, 'user_male_count', 0)}男{getattr(c, 'user_female_count', 1)}女",
                    "match_score": score,
                    "match_reason": reason,
                    **team_info(c),
                    **date_info(c),
                    "created_at": c.created_at.strftime("%Y-%m-%d %H:%M"),
                })
            base["action"] = "show_companions"
            base["data"] = {"count": len(data), "list": data,
                            "query": {"cities": cities, "travel_month": travel_month}}
            where = "、".join(cities) if cities else "各地"
            when = f"{travel_month}月" if travel_month else ""
            base["reply"] = (f"找到{len(data)}个{when}去{where}附近的搭子，上下滑着看～" if data
                             else f"暂时没有{when}去{where}的搭子，要不要就用这句话发个帖，让别人来找你？")
            if data and my_m is None and my_f is None and not slots.get("gender"):
                base["reply"] += "想筛得更准的话，再告诉我你们几男几女、想找男生还是女生。"
            return base
        finally:
            db.close()

    if intent == "search_guide":
        # 查攻略：调现有攻略搜索
        from services.playbook_service import get_playbook_index
        from services.image_service import get_image_index
        q = cities[0] if cities else ""
        results = get_playbook_index().search(q, limit=10)
        img = get_image_index()
        for r in results:
            first = img.first_image(r["name"])
            r["thumb"] = first["url"] if first else None
        base["action"] = "show_guides"
        base["data"] = {"query": q, "count": len(results), "results": results}
        if not results:
            base["reply"] = (reply + f" 暂时没有「{q}」的攻略哦。").strip()
        return base

    if intent == "make_guide":
        # 出攻略：经典路线优先，没有就用路线引擎现排；回话由数据拼出来，不用大模型写的内容
        from services.voice_route_service import make_guide
        r = make_guide(cities, travel_month, slots.get("duration_days"),
                       generate=lambda cs: route_service.generate_from_cities(cs, force_gateway_departure=False, force_order=True),
                       exclude=slots.get("exclude"), only=slots.get("only", False))
        base["reply"] = r["reply"]
        base["action"] = "show_route" if r["card"] else "ask"
        base["data"] = r["card"]
        return base

    if intent == "recommend":
        from services.voice_route_service import recommend
        r = recommend(cities, travel_month, slots.get("duration_days"))
        base["reply"] = r["reply"]
        base["action"] = "show_classic" if r["list"] else "ask"
        base["data"] = {"list": r["list"]}
        return base

    if intent == "publish_route":
        # 发布：只解析参数返回"确认卡"，绝不在此写库。用户点【确认发布】后前端再走 generate+publish。
        base["action"] = "confirm_publish"
        base["data"] = {
            "cities": cities,
            "travel_month": travel_month,
            "travel_date": slots.get("travel_date"),
            "male_count": slots.get("male_count"),
            "female_count": slots.get("female_count"),
            "people_min": slots.get("people_min"),
            "people_max": slots.get("people_max"),
            "gender": slots.get("gender"),
            "duration_days": slots.get("duration_days"),
            "seeking": slots.get("seeking"),
        }
        return base

    # unknown / 其它
    base["action"] = "none"
    base["data"] = None
    return base


@app.get("/api/destinations/structure")
async def get_destination_structure():
    """获取完整的目的地结构（区域→国家→城市）"""
    try:
        structure = route_service.get_destination_structure()

        return {
            "success": True,
            "structure": structure
        }
    except Exception as e:
        raise HTTPException(500, f"获取失败: {str(e)}")


@app.get("/api/destinations/countries")
async def get_countries(region: str):
    """获取指定区域下的所有国家"""
    try:
        countries = route_service.get_countries_by_region(region)

        return {
            "success": True,
            "region": region,
            "countries": countries
        }
    except Exception as e:
        raise HTTPException(500, f"获取失败: {str(e)}")


@app.get("/api/destinations/cities")
async def get_cities(region: str, country: str, limit: int = 16):
    """获取指定国家下的城市/目的地"""
    try:
        cities = route_service.get_cities_by_country(region, country, limit)

        return {
            "success": True,
            "region": region,
            "country": country,
            "cities": cities
        }
    except Exception as e:
        raise HTTPException(500, f"获取失败: {str(e)}")


# ==================== 联系方式额度（无支付/升级入口） ====================
from services.contact_service import contact_status, membership_status


@app.get("/api/membership/status")
def get_membership_status(current_user: User = Depends(get_current_user_from_token)):
    """兼容攻略权限的只读状态接口，不公开旧价格或购买入口。"""
    from services.permission_service import get_tier_status
    status = get_tier_status(str(current_user.id))
    return {
        "success": True,
        **{key: status[key] for key in ("tier", "tier_name", "expired_at", "features")},
    }


@app.get("/api/membership")
def get_membership(current_user: User = Depends(get_current_user_from_token)):
    db = next(get_db())
    try:
        return membership_status(db, current_user.id)
    finally:
        db.close()


def _notify_publisher(db, companion, text, actor_id):
    """推订阅消息给发帖人（自己操作自己的帖不推）；失败不影响主流程。"""
    if str(companion.user_id) == str(actor_id):
        return
    try:
        notify_service.notify(db, companion.user_id, text, companion.id)
    except Exception as e:
        print(f"⚠️ 通知失败(忽略): {e}")


def _deny_if_blocked(db, companion_id, viewer):
    from models import Companion
    c = db.get(Companion, companion_id)
    if c is not None and str(c.user_id) != str(viewer.id) and is_blocked_between(db, viewer.id, c.user_id):
        raise HTTPException(403, "你们之间存在拉黑关系，无法查看微信")


@app.get("/api/companions/{companion_id}/contact")
def get_contact(companion_id: int, current_user: User = Depends(get_current_user_from_token)):
    db = next(get_db())
    try:
        _deny_if_blocked(db, companion_id, current_user)
        return contact_status(db, companion_id, current_user.id)
    finally:
        db.close()


@app.post("/api/companions/{companion_id}/contact")
def unlock_contact(companion_id: int, current_user: User = Depends(get_current_user_from_token)):
    db = next(get_db())
    try:
        _deny_if_blocked(db, companion_id, current_user)
        from models import Companion, ContactUnlock
        c = db.get(Companion, companion_id)
        first_time = c is not None and str(c.user_id) != str(current_user.id) and db.query(ContactUnlock).filter_by(
            viewer_id=str(current_user.id), publisher_id=str(c.user_id)).first() is None
        result = contact_status(db, companion_id, current_user.id, unlock=True)
        if first_time and result.get('unlocked'):
            _notify_publisher(db, c, f"{current_user.nickname or '有人'}查看了你的微信", current_user.id)
        return result
    finally:
        db.close()


@app.patch("/api/companions/{companion_id}/contact")
@app.put("/api/companions/{companion_id}/contact")
def update_companion_contact(
    companion_id: int,
    request: CompanionContactRequest,
    current_user: User = Depends(get_current_user_from_token),
    db=Depends(get_db),
):
    """仅发帖者能为这一帖设置微信号并显式授权。"""
    from models import Companion

    companion = db.get(Companion, companion_id)
    if companion is None:
        raise HTTPException(404, "行程不存在")
    if companion.user_id != str(current_user.id):
        raise HTTPException(403, "只能修改自己发布的行程的联系方式")

    companion.contact_wechat = request.confirmed_wechat()
    companion.contact_consent = True
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(500, "保存联系方式失败，请稍后重试") from None
    return {"success": True}



class TeamUpdateRequest(BaseModel):
    male_count: int
    female_count: int
    team_size: int
    formed: bool = False  # 人没齐但队长决定成团


@app.put("/api/companions/{companion_id}/headcount")
def update_companion_team(
    companion_id: int,
    request: TeamUpdateRequest,
    current_user: User = Depends(get_current_user_from_token),
    db=Depends(get_db),
):
    """队长修改已有人数（男/女）、目标总人数、是否手动成团。不做申请/审批。"""
    from models import Companion

    companion = db.get(Companion, companion_id)
    if companion is None:
        raise HTTPException(404, "行程不存在")
    if companion.user_id != str(current_user.id):
        raise HTTPException(403, "只能修改自己发布的行程")
    update_team(companion, request.male_count, request.female_count, request.team_size, request.formed)
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(500, "保存失败，请稍后重试") from None
    return {"success": True, "data": team_info(companion)}


class CompanionEditRequest(BaseModel):
    """发帖人修改自己的行程：只传要改的字段。"""
    travel_date: Optional[str] = None
    duration_days: Optional[int] = None
    flex_before_days: Optional[int] = None
    flex_after_days: Optional[int] = None
    cities: Optional[List[str]] = None          # 只有「自己写路线」的帖子能改城市（生成的路线改城市要重新排行程）
    country: Optional[str] = None
    custom_title: Optional[str] = None
    custom_text: Optional[str] = None
    user_male_count: Optional[int] = None
    user_female_count: Optional[int] = None
    people_min: Optional[int] = None
    people_max: Optional[int] = None
    gender: Optional[str] = None
    transport_mode: Optional[str] = None
    accommodation: Optional[str] = None
    budget_level: Optional[str] = None
    travel_pace: Optional[str] = None
    good_at_photo: Optional[str] = None


@app.put("/api/companions/{companion_id}")
def edit_companion(
    companion_id: int,
    request: CompanionEditRequest,
    current_user: User = Depends(get_current_user_from_token),
    db=Depends(get_db),
):
    """发帖人修改行程的所有选项（日期、天数、城市、文字、组成、找几人、性别、偏好）。微信号走 /contact。"""
    from models import Companion

    c = db.get(Companion, companion_id)
    if c is None:
        raise HTTPException(404, "行程不存在")
    if c.user_id != str(current_user.id):
        raise HTTPException(403, "只能修改自己发布的行程")
    r = request
    route = json.loads(c.route_json or "{}")
    seeking = json.loads(c.seeking or "{}")

    if r.travel_date is not None:
        try:
            c.travel_date = datetime.strptime(r.travel_date, "%Y-%m-%d").date()
        except ValueError:
            raise HTTPException(400, "出发日期格式应为 YYYY-MM-DD")
    if r.duration_days is not None:
        if not 1 <= r.duration_days <= 90:
            raise HTTPException(400, "天数需在 1~90 之间")
        c.duration_days = r.duration_days
    if r.flex_before_days is not None:
        c.flex_before_days = _clamp_flex(r.flex_before_days, 3)
    if r.flex_after_days is not None:
        c.flex_after_days = _clamp_flex(r.flex_after_days, 3)

    if r.cities is not None or r.custom_title is not None or r.custom_text is not None:
        if route.get("route_type") != "custom" and r.cities is not None:
            raise HTTPException(400, "系统生成的路线不能直接改城市，请重新发布；可以改日期、人数等其他选项")
        if r.cities is not None:
            cities = [x for x in r.cities if isinstance(x, str) and x.strip()]
            if not cities:
                raise HTTPException(400, "至少要有一个城市或国家")
            route["cities"], route["city_count"] = cities, len(cities)
            if r.country:
                route["country"] = r.country
            norm = normalize_cities(cities)
            from migrate_place_names import standardize
            c.cities = standardize(",".join(list(cities) + [x for x in norm if x not in cities]), "")
        if r.custom_title is not None:
            if not r.custom_title.strip():
                raise HTTPException(400, "标题不能为空")
            route["custom_title"] = route["description"] = r.custom_title.strip()[:30]
        if r.custom_text is not None:
            route["custom_text"] = r.custom_text.strip()[:300]
        c.route_json = json.dumps(route, ensure_ascii=False)

    male = r.user_male_count if r.user_male_count is not None else (c.user_male_count or 0)
    female = r.user_female_count if r.user_female_count is not None else (c.user_female_count or 0)
    if male < 0 or female < 0 or male + female < 1 or male + female > 20:
        raise HTTPException(400, "你们的组成至少 1 人、最多 20 人")
    c.user_male_count, c.user_female_count = male, female
    if r.people_min is not None or r.people_max is not None:
        pmin = r.people_min if r.people_min is not None else seeking.get("people_min", 1)
        pmax = r.people_max if r.people_max is not None else seeking.get("people_max", 2)
        if not (1 <= pmin <= pmax <= 20):
            raise HTTPException(400, "想找几个人：最少 1 人，最多不超过 20 人，且最少不能大于最多")
        seeking["people_min"], seeking["people_max"] = pmin, pmax
        c.team_size = male + female + pmax            # 目标人数跟着改
    if r.gender is not None:
        if r.gender not in ("不限", "男", "女", "情侣"):
            raise HTTPException(400, "性别只能是 不限/男/女/情侣")
        seeking["gender"] = r.gender
    c.seeking = json.dumps(seeking, ensure_ascii=False)
    for f in ("transport_mode", "accommodation", "budget_level", "travel_pace", "good_at_photo"):
        v = getattr(r, f)
        if v is not None:
            setattr(c, f, v)
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(500, "保存失败，请稍后重试") from None
    return {"success": True}


# ==================== AA 记账本 ====================
from services import ledger_service as ls


class LedgerCreateRequest(BaseModel):
    name: str
    base_currency: Optional[str] = None  # 不用选：第一笔账的币种自动作为记账基准


class LedgerJoinRequest(BaseModel):
    invite_code: str


class ExpenseCreateRequest(BaseModel):
    title: str
    amount: str  # 字符串传金额，避免前端浮点误差
    currency: str
    payer_id: int
    participant_ids: List[int]
    rate: Optional[float] = None  # 手动汇率（自动汇率拿不到时用）


def _check_text(text_value: str, user: User):
    check = msg_sec_check(text_value, user.openid, scene=1)
    if not check["pass"]:
        raise HTTPException(400, "内容包含违规信息，请修改")


@app.get("/api/fx/currencies")
def fx_currencies():
    return {"success": True, "data": [{"code": c, "name": n, "keywords": ls.CURRENCY_KEYWORDS.get(c, "")}
                                      for c, n in ls.CURRENCIES]}


@app.get("/api/fx/rate")
def fx_rate(src: str, dst: str, db=Depends(get_db)):
    rate, at = ls.get_rate(db, ls.check_currency(src), ls.check_currency(dst))
    return {"success": True, "rate": rate,
            "updated_at": (at + timedelta(hours=8)).strftime("%m-%d %H:%M") if at else None}


@app.post("/api/ledgers")
def create_ledger(request: LedgerCreateRequest, current_user: User = Depends(get_current_user_from_token), db=Depends(get_db)):
    from models import Ledger, LedgerMember
    name = request.name.strip()
    if not name or len(name) > 50:
        raise HTTPException(400, "请填写账本名称（50字以内）")
    _check_text(name, current_user)
    ledger = Ledger(name=name, base_currency=ls.check_currency(request.base_currency) if request.base_currency else None,
                    owner_id=current_user.id, invite_code=ls.new_invite_code())
    db.add(ledger)
    db.flush()
    db.add(LedgerMember(ledger_id=ledger.id, user_id=current_user.id))
    db.commit()
    return {"success": True, "ledger_id": ledger.id, "invite_code": ledger.invite_code}


@app.get("/api/ledgers")
def my_ledgers(current_user: User = Depends(get_current_user_from_token), db=Depends(get_db)):
    from models import Ledger, LedgerMember, LedgerExpense
    ids = [m.ledger_id for m in db.query(LedgerMember).filter_by(user_id=current_user.id)]
    out = []
    for lg in db.query(Ledger).filter(Ledger.id.in_(ids)).order_by(Ledger.created_at.desc(), Ledger.id.desc()) if ids else []:
        bal = ls.balances(db, lg.id)
        total = sum(e.base_amount_minor for e in db.query(LedgerExpense).filter_by(ledger_id=lg.id))
        cur = lg.base_currency or "CNY"
        out.append({"id": lg.id, "name": lg.name, "base_currency": cur,
                    "member_count": len(bal), "total": ls.from_minor(total, cur),
                    "my_balance": ls.from_minor(bal.get(current_user.id, 0), cur)})
    return {"success": True, "data": out}


@app.post("/api/ledgers/join")
def join_ledger(request: LedgerJoinRequest, current_user: User = Depends(get_current_user_from_token), db=Depends(get_db)):
    from models import Ledger, LedgerMember
    ledger = db.query(Ledger).filter_by(invite_code=request.invite_code).first()
    if ledger is None:
        raise HTTPException(404, "邀请链接无效或账本已删除")
    if not db.query(LedgerMember).filter_by(ledger_id=ledger.id, user_id=current_user.id).first():
        if len(ls.member_ids(db, ledger.id)) >= 50:
            raise HTTPException(400, "账本人数已达上限 50 人")
        db.add(LedgerMember(ledger_id=ledger.id, user_id=current_user.id))
        try:
            db.commit()
        except Exception:  # 同一人并发点两次：唯一约束兜底，视为已加入
            db.rollback()
    return {"success": True, "ledger_id": ledger.id}


@app.get("/api/ledgers/{ledger_id}")
def ledger_detail(ledger_id: int, currency: Optional[str] = None,
                  current_user: User = Depends(get_current_user_from_token), db=Depends(get_db)):
    """currency：按哪个币种看结算（不传 = 记账基准币种）。"""
    ledger = ls.require_member(db, ledger_id, current_user.id)
    return {"success": True, "data": ls.ledger_view(db, ledger, current_user.id, currency)}


@app.post("/api/ledgers/{ledger_id}/expenses")
def add_ledger_expense(ledger_id: int, request: ExpenseCreateRequest,
                       current_user: User = Depends(get_current_user_from_token), db=Depends(get_db)):
    ledger = ls.require_member(db, ledger_id, current_user.id)
    _check_text(request.title.strip() or "-", current_user)
    exp = ls.add_expense(db, ledger, current_user.id, request.title, request.amount, request.currency,
                         request.payer_id, request.participant_ids, request.rate)
    return {"success": True, "expense_id": exp.id}


@app.delete("/api/ledgers/{ledger_id}/expenses/{expense_id}")
def delete_ledger_expense(ledger_id: int, expense_id: int,
                          current_user: User = Depends(get_current_user_from_token), db=Depends(get_db)):
    ledger = ls.require_member(db, ledger_id, current_user.id)
    ls.delete_expense(db, ledger, expense_id, current_user.id)
    return {"success": True}


# ==================== 举报 / 拉黑 ====================
from services import safety_service


class ReportRequest(BaseModel):
    target_type: str  # companion / user
    target_id: int
    reason: str
    detail: Optional[str] = None


@app.get("/api/reports/reasons")
def report_reasons():
    return {"success": True, "data": safety_service.REPORT_REASONS}


# ==================== 意见箱 / 留言板 ====================
class FeedbackRequest(BaseModel):
    kind: str = "place"          # place=想加的地方 / feature=功能建议 / other=其他
    place: Optional[str] = None
    content: Optional[str] = None


@app.get("/api/feedback")
def feedback_list(kind: Optional[str] = None, current_user: Optional[User] = Depends(get_optional_user), db=Depends(get_db)):
    """大家提的意见，+1 多的在前，已加上的排后面。不登录也能看。"""
    from services.feedback_service import list_feedback
    return {"success": True, "data": list_feedback(db, current_user.id if current_user else None, kind)}


@app.post("/api/feedback")
def feedback_create(request: FeedbackRequest, current_user: User = Depends(get_current_user_from_token), db=Depends(get_db)):
    """提意见（要登录，防刷）；同一个地方别人提过就直接 +1。"""
    from services.feedback_service import create
    text = " ".join(x for x in (request.place, request.content) if x)
    if text:
        _check_text(text, current_user)          # 留言板公开展示，先过微信内容安全
    f, is_new = create(db, current_user.id, request.kind, request.place, request.content)
    return {"success": True, "id": f.id, "new": is_new,
            "message": "收到啦，谢谢你的建议！" if is_new else f"已经有人提过「{f.place}」，帮你 +1 了"}


@app.post("/api/feedback/{feedback_id}/vote")
def feedback_vote(feedback_id: int, current_user: User = Depends(get_current_user_from_token), db=Depends(get_db)):
    """+1 / 取消 +1"""
    from services.feedback_service import vote
    return {"success": True, **vote(db, current_user.id, feedback_id)}


class FeedbackStatusRequest(BaseModel):
    status: str                  # open / done
    reply: Optional[str] = None


@app.put("/api/feedback/{feedback_id}")
def feedback_update(feedback_id: int, request: FeedbackStatusRequest,
                    current_user: User = Depends(get_current_user_from_token), db=Depends(get_db)):
    """运营标记「已加上」并回复。管理员 user_id 写在环境变量 ADMIN_USER_IDS（逗号分隔）。"""
    from models import Feedback
    admins = {x.strip() for x in os.environ.get("ADMIN_USER_IDS", "").split(",") if x.strip()}
    if str(current_user.id) not in admins:
        raise HTTPException(403, "只有管理员能处理意见")
    f = db.get(Feedback, feedback_id)
    if f is None:
        raise HTTPException(404, "这条意见不存在")
    if request.status not in ("open", "done"):
        raise HTTPException(400, "status 只能是 open / done")
    f.status = request.status
    if request.reply is not None:
        f.reply = request.reply.strip()[:200]
    db.commit()
    return {"success": True}


@app.post("/api/reports")
def create_report(request: ReportRequest, current_user: User = Depends(get_current_user_from_token), db=Depends(get_db)):
    safety_service.add_report(db, current_user.id, request.target_type, request.target_id, request.reason, request.detail)
    return {"success": True, "message": "已收到举报，我们会尽快处理"}


@app.post("/api/blocks/{user_id}")
def block_user(user_id: int, current_user: User = Depends(get_current_user_from_token), db=Depends(get_db)):
    if db.get(User, user_id) is None:
        raise HTTPException(404, "用户不存在")
    safety_service.block(db, current_user.id, user_id)
    return {"success": True, "blocked": True}


@app.delete("/api/blocks/{user_id}")
def unblock_user(user_id: int, current_user: User = Depends(get_current_user_from_token), db=Depends(get_db)):
    safety_service.unblock(db, current_user.id, user_id)
    return {"success": True, "blocked": False}


@app.get("/api/blocks")
def my_blocks(current_user: User = Depends(get_current_user_from_token), db=Depends(get_db)):
    from models import UserBlock
    rows = db.query(UserBlock).filter_by(blocker_id=current_user.id).order_by(UserBlock.id.desc()).all()
    users = {u.id: u for u in db.query(User).filter(User.id.in_([r.blocked_id for r in rows]))} if rows else {}
    return {"success": True, "data": [{"user_id": r.blocked_id,
                                       "nickname": users[r.blocked_id].nickname if r.blocked_id in users else f"旅行者{r.blocked_id}",
                                       "avatar_url": users[r.blocked_id].avatar_url if r.blocked_id in users else None}
                                      for r in rows]}


# ==================== 分享海报：小程序码 ====================
_qrcode_dir = _uploads_dir / "qrcodes"


@app.get("/api/companions/{companion_id}/qrcode")
def companion_qrcode(companion_id: int, db=Depends(get_db)):
    """行程详情页的小程序码（扫码直达该帖），按帖子缓存成文件。"""
    from fastapi.responses import FileResponse
    from models import Companion
    if db.get(Companion, companion_id) is None:
        raise HTTPException(404, "行程不存在")
    path = _qrcode_dir / f"{companion_id}.png"
    if not path.exists():
        try:
            png = get_wxacode_unlimited(str(companion_id), "pages/trip-detail/trip-detail")
        except Exception as e:
            print(f"⚠️ 小程序码生成失败: {e}")
            raise HTTPException(503, "小程序码暂时生成不了，请稍后再试") from None
        _qrcode_dir.mkdir(parents=True, exist_ok=True)
        path.write_bytes(png)
    return FileResponse(str(path), media_type="image/png")


# ==================== 订阅消息 ====================

@app.get("/api/notify/config")
def notify_config():
    tmpl = notify_service.template_id()
    return {"success": True, "enabled": bool(tmpl), "template_id": tmpl}


@app.post("/api/notify/subscribe")
def notify_subscribe(current_user: User = Depends(get_current_user_from_token), db=Depends(get_db)):
    """前端 wx.requestSubscribeMessage 用户点了「允许」后调用，记一条可发额度。"""
    if not notify_service.template_id():
        raise HTTPException(400, "通知功能未开启")
    return {"success": True, "credits": notify_service.add_credit(db, current_user.id)}


# ==================== 经典路线 ====================
from services import classic_service


@app.get("/api/classic-routes")
def classic_routes():
    """经典路线列表（名称、天数、城市、封面图）。"""
    return {"success": True, "data": classic_service.list_all()}


@app.get("/api/classic-routes/{rid}")
def classic_route_detail(rid: str):
    """经典路线完整攻略；「照这条路线去」时前端把 cities 带进发布页。"""
    d = classic_service.get(rid)
    if d is None:
        raise HTTPException(404, "没有这条路线")
    return {"success": True, "data": d}

if __name__ == "__main__":
    import uvicorn
    print("🚀 启动找搭子小程序后端...")
    print("📍 访问: http://localhost:8000")
    print("📚 API文档: http://localhost:8000/docs")
    print("🔧 Harness: http://localhost:8000/api/harness/health")
    uvicorn.run(app, host="0.0.0.0", port=8000)


# ==================== Harness 健康检查 ====================

@app.get("/api/harness/health")
async def harness_health():
    """Harness 系统健康检查（开发/调试用）"""
    return harness.get_health_report()


@app.get("/api/harness/metrics")
async def harness_metrics():
    """Harness 指标面板"""
    return {
        "harness_version": "1.0.0",
        "metrics": harness.get_metrics_summary(),
        "total_violations": len(harness._violations),
        "total_errors": len(harness._errors),
    }
