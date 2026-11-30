# -*- coding: utf-8 -*-
"""B 方案：把 7 个大城市的国内目的地从「景点级」收敛到「城区 + 地标白名单」。

背景：北京 109 / 重庆 108 / 四川 108 / 上海 104 / 浙江 89 / 天津 66 / 广东 64 个可勾选项，
勾选面板过杂。收敛规则：
  1. 保留「X（全城）」
  2. 每个真实行政区出一个可勾选项，命名统一为「城市·区名」（如 北京·东城区、深圳·福田区）
  3. 只保留 WHITE 白名单里的地标景点（全国知名 / 真会专门约人一起去 / 通常独占一天）
  4. 其余景点从 destinations JSON 和 guide.js 的分组表里删掉

行政区归属沿用 split_city_districts.py 里已逐条 web 核实过的表（含 6 处纠错），本脚本只做子集筛选，
不新增任何地名，因此无需重新核实。

产出（幂等，可重复跑）：
  - travel_guide/data/China/guides/{北京,上海,天津,重庆,广东,四川,浙江}_destinations.json
  - miniprogram/pages/guide/guide.js 里这 7 个省级 key 的 CITY_GROUPS 块
  - travel_guide/data/China/place_to_city.json   ← 地点 → 城市 归一化表（给匹配/搜索用）
"""
import json, os, io, re, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
GUIDES = os.path.join(ROOT, 'travel_guide', 'data', 'China', 'guides')
GUIDE_JS = os.path.join(ROOT, 'miniprogram', 'pages', 'guide', 'guide.js')
MAP_OUT = os.path.join(ROOT, 'travel_guide', 'data', 'China', 'place_to_city.json')

sys.path.insert(0, os.path.dirname(__file__))
from split_city_districts import MUNI, CITY  # 已核实的 城市 -> [(区名, [景点...])] 表

# ---- 地标白名单：只有出现在这里的景点才留在勾选面板上 ----
WHITE = {
    '北京': ['故宫博物院', '天安门广场', '天坛', '什刹海', '798艺术区', '颐和园', '圆明园',
             '北京环球影城', '明十三陵', '慕田峪长城', '古北水镇', '八达岭长城'],
    '上海': ['外滩', '豫园·城隍庙', '南京路步行街', '上海博物馆', '武康路·衡复风貌区', '静安寺',
             '上海迪士尼度假区', '东方明珠', '上海中心大厦观光厅', '朱家角古镇', '佘山国家森林公园'],
    '天津': ['五大道风貌区', '古文化街·天后宫', '天津之眼摩天轮', '意式风情区', '滨海图书馆',
             '国家海洋博物馆', '杨柳青古镇·石家大院', '盘山', '黄崖关长城', '独乐寺'],
    '重庆': ['洪崖洞', '解放碑', '李子坝轻轨穿楼', '长江索道', '磁器口古镇', '南山一棵树观景台',
             '天生三桥', '仙女山', '大足石刻', '金佛山', '白帝城·瞿塘峡', '巫山小三峡', '龚滩古镇'],
    '深圳': ['莲花山公园', '东门老街', '梧桐山主入口', '世界之窗', '深圳欢乐谷',
             '锦绣中华·民俗文化村', '蛇口海上世界', '大梅沙海滨公园', '东部华侨城',
             '大鹏所城', '较场尾'],
    '成都': ['春熙路·太古里', '宽窄巷子', '杜甫草堂', '金沙遗址博物馆', '人民公园·鹤鸣茶社',
             '武侯祠博物馆', '锦里古街', '成都大熊猫繁育研究基地', '东郊记忆', '西岭雪山',
             '黄龙溪古镇'],
    '杭州': ['杭州西湖', '河坊街', '南宋御街', '拱宸桥·桥西历史街区', '灵隐寺·飞来峰',
             '西溪国家湿地公园', '龙井村·九溪十八涧', '宋城', '良渚古城遗址公园',
             '天目山·禅源寺', '湘湖', '千岛湖'],
}

# ---- 省级分组里遗留的老条目 → 城市（这些名字属于上面 7 城，但登记在省级分组里）----
# 依据：淳安县（千岛湖）属杭州、都江堰市属成都、杭州西湖就在杭州市区。
ALIAS = {
    '都江堰·青城山': '成都',   # 省级分组里的老条目，都江堰市属成都
}

BLANK = {"full_title": "", "best_season": "", "recommended_days": 0, "itinerary": [], "tags": {}}


def entry(name):
    e = dict(BLANK)
    e['full_title'] = name
    return e


def load(prov):
    with io.open(os.path.join(GUIDES, prov + '_destinations.json'), encoding='utf-8') as f:
        return json.load(f)


def save(prov, data):
    with io.open(os.path.join(GUIDES, prov + '_destinations.json'), 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write(u'\n')


def check_white():
    """白名单里的每个景点都必须在已核实的区表里，否则视为造地名，直接报错退出。"""
    bad = []
    for city, names in WHITE.items():
        groups = MUNI.get(city) or CITY[city][1]
        pool = set()
        for _d, spots in groups:
            pool.update(spots)
        for n in names:
            if n not in pool:
                bad.append((city, n))
    if bad:
        raise SystemExit('白名单出现区表里没有的地名（疑似编造）：%s' % bad)


def district_of(city, spot):
    groups = MUNI.get(city) or CITY[city][1]
    for d, spots in groups:
        if spot in spots:
            return d
    return None


def build_groups(city, prefix_district):
    """返回 [(组标题, [可勾选项...])]。

    形态：每城 2 组 —— 「行政区」组（每区一项，项名 = 城市·区名）+ 「热门地标」组（白名单）。
    不按区拆成十几个小组：那样每组只剩 1~2 项，面板反而更啰嗦。
    组标题只用「行政区 / 热门地标」这种类型词，不自造片区标签（京北山区、城区经典这类一律禁止）。
    """
    groups = MUNI.get(city) or CITY[city][1]
    white = set(WHITE[city])
    districts = [u'%s·%s' % (city, d) for d, _s in groups]
    landmarks = []
    for _d, spots in groups:
        landmarks.extend([s for s in spots if s in white])
    if prefix_district:
        return [(u'%s·行政区' % city, districts), (u'%s·热门地标' % city, landmarks)]
    return [(u'行政区', districts), (u'热门地标', landmarks)]


# ---------- 主流程 ----------
check_white()

report = []
place_to_city = {}

# 直辖市：JSON 完全重建
MUNI_GROUPS = {}
for muni in MUNI:
    old = load(muni)
    groups = build_groups(muni, prefix_district=False)
    MUNI_GROUPS[muni] = groups
    new = {muni: old.get(muni, entry(muni))}
    for _t, items in groups:
        for it in items:
            new[it] = old.get(it, entry(it))
    save(muni, new)
    place_to_city[muni] = muni
    for _t, items in groups:
        for it in items:
            place_to_city[it] = muni
    report.append(u'%s: %d -> %d 个可勾选项（%d 区 + %d 地标 + 全城）'
                  % (muni, len(old), len(new), len(groups), len(WHITE[muni])))

# 深圳/成都/杭州：并入所在省，只删本城多余景点，不动省内其它条目
CITY_GROUPS_OUT = {}
for city, (prov, groups_raw) in CITY.items():
    d = load(prov)
    before = len(d)
    groups = build_groups(city, prefix_district=True)
    CITY_GROUPS_OUT.setdefault(prov, []).append((city, groups))
    keep = set([city])
    for _t, items in groups:
        keep.update(items)
    # 删掉本城所有非白名单景点
    drop = set()
    for _dist, spots in groups_raw:
        for s in spots:
            if s not in keep:
                drop.add(s)
    for s in drop:
        d.pop(s, None)
    for it in sorted(keep):
        if it not in d:
            d[it] = entry(it)
    save(prov, d)
    place_to_city[city] = city
    for it in keep:
        place_to_city[it] = city
    report.append(u'%s(并入%s): %s %d -> %d 项（本城删 %d 个景点）'
                  % (city, prov, prov, before, len(d), len(drop)))


# ---------- 改写 guide.js 的 CITY_GROUPS ----------
def js_arr(items):
    return u'[' + u', '.join(u"'%s'" % i for i in items) + u']'


def icon_of(title):
    return u'🎯' if u'热门地标' in title else u'📍'


def render_muni(city, groups):
    lines = [u"  '%s': [" % city,
             u"    { icon: '🏙', title: '%s（全城）', cities: ['%s'] }," % (city, city)]
    for title, items in groups:
        lines.append(u"    { icon: '%s', title: '%s', cities: %s }," % (icon_of(title), title, js_arr(items)))
    lines.append(u'  ],')
    return u'\n'.join(lines)


with io.open(GUIDE_JS, encoding='utf-8') as f:
    js = f.read()

for city, groups in MUNI_GROUPS.items():
    pat = re.compile(u"\n  '%s': \\[[\\s\\S]*?\n  \\],\n" % city)
    if not pat.search(js):
        raise SystemExit(u'guide.js 里找不到 %s 的 CITY_GROUPS 块' % city)
    js = pat.sub(u'\n' + render_muni(city, groups) + u'\n', js, count=1)

# 省内城市（深圳/成都/杭州）：保留该省原有的省级分组，替换掉「城市·区」那些组
for prov, city_groups in CITY_GROUPS_OUT.items():
    pat = re.compile(u"\n  '%s': \\[([\\s\\S]*?)\n  \\],\n" % prov)
    m = pat.search(js)
    if not m:
        raise SystemExit(u'guide.js 里找不到 %s 的 CITY_GROUPS 块' % prov)
    body = m.group(1)
    kept = [ln for ln in body.split(u'\n') if ln.strip() and
            not re.search(u"title: '(%s)·" % u'|'.join(c for c, _ in city_groups), ln)]
    # 省级分组里已有的名字，不在城区组里重复出现
    prov_names = set(re.findall(u"'([^']+)'", u'\n'.join(kept)))
    new_lines = list(kept)
    for city, groups in city_groups:
        if city not in prov_names:
            new_lines.append(u"    { icon: '🏙', title: '%s（全城）', cities: ['%s'] }," % (city, city))
        for title, items in groups:
            items = [i for i in items if i not in prov_names]
            if items:
                new_lines.append(u"    { icon: '%s', title: '%s', cities: %s }," % (icon_of(title), title, js_arr(items)))
    js = js[:m.start()] + u"\n  '%s': [\n%s\n  ],\n" % (prov, u'\n'.join(new_lines)) + js[m.end():]

with io.open(GUIDE_JS, 'w', encoding='utf-8') as f:
    f.write(js)

with io.open(MAP_OUT, 'w', encoding='utf-8') as f:
    for k, v in ALIAS.items():
        place_to_city.setdefault(k, v)
    json.dump(place_to_city, f, ensure_ascii=False, indent=2, sort_keys=True)
    f.write(u'\n')

report.append(u'place_to_city.json: %d 条 地点->城市 映射' % len(place_to_city))
print(u'\n'.join(report))
