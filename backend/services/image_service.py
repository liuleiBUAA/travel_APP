"""景点图片匹配：行程生成时按 activity 文本挂图。

图片来自 travel_guide/data/images/<国家>/manifest.json（Wikimedia 抓图，含许可证）。
启动时把所有 manifest 读进内存，生成行程时对每天的 activity 字符串做子串匹配。
"""

import json
from pathlib import Path
from typing import Dict, List

IMAGES_DIR = Path(__file__).parent.parent.parent / "travel_guide" / "data" / "images"
# 挂在 /api/ 下复用 nginx 的代理；返回相对路径，前端拼上域名
URL_PREFIX = "/api/static/attractions"


class ImageIndex:
    def __init__(self):
        # [(景点名, {name, url, credit}), ...] 长景点名在前，避免"圣马洛"抢了"圣马洛古城墙"
        self._entries: List[tuple] = []
        if not IMAGES_DIR.exists():
            print("⚠️  [ImageIndex] 图片目录不存在，行程不挂图")
            return
        for manifest_path in IMAGES_DIR.glob("*/manifest.json"):
            country = manifest_path.parent.name
            for m in json.load(open(manifest_path, encoding="utf-8")):
                if m.get("status") != "ok":
                    continue
                pics = [m] + m.get("extras", [])
                for p in pics:
                    self._entries.append((m["attraction"], {
                        "name": m["attraction"],
                        "url": f"{URL_PREFIX}/{country}/{p['local']}",
                        "credit": f"{p.get('license', '')} {p.get('artist', '')}".strip(),
                        # 同一张源图可能因别名存了两份（圣马洛/圣马洛古城墙），匹配时按它去重
                        "_src": p.get("commons_file", p["local"]),
                        # 所属目的地（manifest 的 city，与 *_destinations.json 的 key 一致），
                        # 用于按路线城市过滤，避免"老桥"（海德堡）挂到佛罗伦萨行程上
                        "_city": m.get("city", ""),
                        "_folder": country,
                    }))
        self._entries.sort(key=lambda e: -len(e[0]))
        # 城市封面（明信片机位，如 盖朗厄尔=七姐妹瀑布、斯塔万格=布道石）：搭子卡片背景用
        self._city_covers = {}
        cover_manifest = IMAGES_DIR / "城市封面" / "manifest.json"
        if cover_manifest.exists():
            for m in json.load(open(cover_manifest, encoding="utf-8")):
                if m.get("status") == "ok":
                    self._city_covers[m["city"]] = {"url": f"{URL_PREFIX}/城市封面/{m['local']}", "spot": m.get("spot", "")}
        print(f"✅ [ImageIndex] 已加载 {len(self._entries)} 张景点图片")

    def images_for(self, name: str, limit: int = 6) -> List[Dict]:
        """按景点本名精确取该景点的全部图片（玩法/城市详情页用，非 activity 文本匹配）。"""
        if not name:
            return []
        result, seen = [], set()
        for attraction, pic in self._entries:
            if attraction == name and pic["_src"] not in seen:
                seen.add(pic["_src"])
                result.append({k: v for k, v in pic.items() if k not in ("_src", "_city", "_folder")})
                if len(result) >= limit:
                    break
        return result

    def city_cover(self, city: str):
        """城市明信片封面 {url, spot}；没有返回 None。"""
        return self._city_covers.get(city)

    def first_image(self, name: str):
        """取该景点的首图（城市页景点目录缩略图用），无则返回 None。"""
        pics = self.images_for(name, limit=1)
        return pics[0] if pics else None

    def folders_of(self, cities: set) -> set:
        """这些目的地的图存在哪几个国家目录里（按国家兜底取图用）。"""
        return {pic["_folder"] for _, pic in self._entries if pic["_city"] in cities}

    def match(self, activity: str, limit: int = 3, seen: set = None, cities: set = None,
              folders: set = None) -> List[Dict]:
        """返回 activity 文本中出现的景点的图片，最多 limit 张。

        seen: 调用方传入并跨多次调用复用时，可实现跨天去重（同一张图整个行程只出现一次）。
        cities: 路线包含的目的地集合；传入时只挂这些目的地的图，
                避免重名景点跨目的地误挂（海德堡"老桥"挂到佛罗伦萨）。
        folders: 只在这些国家目录里找（按目的地找不到时的兜底，仍不跨国）。
        """
        if not activity:
            return []
        if seen is None:
            seen = set()
        result = []
        used_names = set()  # 一天内每个景点只出一张，剩余图位留给同天其他景点
        for attraction, pic in self._entries:
            if cities is not None and pic["_city"] not in cities:
                continue
            if folders is not None and pic["_folder"] not in folders:
                continue
            if attraction in activity and pic["_src"] not in seen and pic["name"] not in used_names:
                seen.add(pic["_src"])
                used_names.add(pic["name"])
                result.append({k: v for k, v in pic.items() if k not in ("_src", "_city", "_folder")})
                if len(result) >= limit:
                    break
        return result


_index = None


def get_image_index() -> ImageIndex:
    global _index
    if _index is None:
        _index = ImageIndex()
    return _index
