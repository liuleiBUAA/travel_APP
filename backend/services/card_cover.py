"""搭子卡片的背景图：用户搜的是哪个城市，就优先用那个城市的明信片封面（搜大阪不能放京都的金阁寺）。

顺序：发帖人自己传的图 > 城市明信片封面（城市封面/manifest.json，按机位挑的）> 城市攻略里第一个非主题乐园景点的图；
都没有就返回空（前端显示纯色底），绝不拿别处的图顶替。
"""
from services.image_service import get_image_index
from services.place_service import resolve
from services.playbook_service import get_playbook_index

THEME_PARKS = ("环球", "迪士尼", "乐园", "影城")


def _norm(city: str) -> str:
    r = resolve(city)
    return r["zh"] if r else city


def card_cover(route: dict, post_cities: list, wanted: list = None):
    """返回 (图片 url, 图注)。wanted：用户搜的城市（排在前面取图）。"""
    for u in (route or {}).get("custom_images") or []:
        return u, "发帖人上传"
    img = get_image_index()
    want = {_norm(w) for w in (wanted or [])}
    ordered = sorted(post_cities, key=lambda c: 0 if _norm(c) in want else 1)
    for city in ordered:
        cc = img.city_cover(_norm(city)) or img.city_cover(city)
        if cc:
            return cc["url"], f"{cc['spot']} · {_norm(city)}" if cc["spot"] else _norm(city)
    for city in ordered:
        first = img.first_image(city)
        if first:
            return first["url"], _norm(city)
        for att in (get_playbook_index().get_city(city) or {}).get("attractions", []):
            if any(k in att["name"] for k in THEME_PARKS):
                continue
            first = img.first_image(att.get("image_alias") or att["name"])
            if first:
                return first["url"], f"{att['name']} · {_norm(city)}"
    return "", ""
