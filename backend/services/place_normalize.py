# -*- coding: utf-8 -*-
"""地点名归一化：把国内的「城区 / 地标」统一折算到城市级，用于匹配与搜索。

为什么需要：国内发帖是勾地点，可选项有三档粒度 ——
  「北京」（全城）/「北京·朝阳区」（城区）/「故宫博物院」（地标）。
匹配时必须都算作「北京」，否则一个人勾朝阳区、另一个勾故宫，会被判成零重合。
城区/地标只作帖子展示细节，不参与匹配门槛。

映射表由 scripts/collapse_city_districts.py 生成：travel_guide/data/China/place_to_city.json
表里没有的名字（海外城市、其它省的地点）原样返回，不做任何猜测。
"""
import json
import os
from typing import Dict, Iterable, List, Optional

_MAP_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    'travel_guide', 'data', 'China', 'place_to_city.json'
)

_MAP: Optional[Dict[str, str]] = None


def _load() -> Dict[str, str]:
    global _MAP
    if _MAP is None:
        try:
            with open(_MAP_PATH, encoding='utf-8') as f:
                _MAP = json.load(f)
        except (OSError, ValueError):
            _MAP = {}
    return _MAP or {}


def normalize_place(name: str) -> str:
    """单个地点 → 城市名；不在表里的原样返回。"""
    if not name:
        return name
    m = _load()
    if name in m:
        return m[name]
    # 「城市·区名」形态的兜底：表里没登记也能切出城市（如日后新增城区未跑脚本）
    if '·' in name:
        head = name.split('·')[0]
        if head in m:
            return m[head]
    return name


def normalize_cities(cities: Iterable[str]) -> List[str]:
    """地点列表 → 城市列表，去重保序（勾了同城 3 个点只算 1 个城市）。"""
    out: List[str] = []
    for c in cities or []:
        v = normalize_place(c)
        if v and v not in out:
            out.append(v)
    return out
