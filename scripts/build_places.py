#!/usr/bin/env python3
"""生成全球地名库 travel_guide/data/geo/places.json（离线跑一次，运行时只读 JSON）。

来源：GeoNames cities1000（全球人口≥1000 的城镇，CC-BY 4.0）+ countryInfo；
只收有中文名的地方，繁体/日文汉字统一转简体（福岡→福冈），去掉「市/町/村」也算别名；
再并入我们攻略里的目的地名（如「北海道」「托斯卡纳」），坐标取 city_coordinates，国家取最近的 GeoNames 城镇。

用法：先下载 https://download.geonames.org/export/dump/cities1000.zip 和 countryInfo.txt 到 /tmp/geo，
     pip install opencc-python-reimplemented babel 后运行 python3 scripts/build_places.py
"""
import glob, json, math, os, re
from babel import Locale
from opencc import OpenCC

SRC = "/tmp/geo"
ROOT = os.path.join(os.path.dirname(__file__), "..", "travel_guide", "data")
OUT = os.path.join(ROOT, "geo", "places.json")
CJK = re.compile(r"[一-鿿]")
KANA = re.compile(r"[぀-ヿ]")
_t2s = OpenCC("t2s").convert
# 日本新字体 OpenCC 不转（横浜→横滨、広島→广岛）
JP = str.maketrans("浜沢広斎桜駅県鉄辺関栄徳恵児舗", "滨泽广斋樱驿县铁边关荣德惠儿铺")
t2s = lambda x: _t2s(x).translate(JP)
zh_terr = Locale("zh").territories


def aliases_of(names):
    out = []
    for n in names:
        for v in (n, t2s(n)):
            out.append(v)
            stripped = re.sub(r"(广域市|特别市|广域|市|町|村|镇|区|县)$", "", v)
            if len(stripped) >= 2:
                out.append(stripped)
    return list(dict.fromkeys(a for a in out if a))


countries = {}
for line in open(f"{SRC}/countryInfo.txt", encoding="utf-8"):
    if line.startswith("#"):
        continue
    f = line.rstrip("\n").split("\t")
    countries[f[0]] = {"cc": f[0], "zh": zh_terr.get(f[0], f[4]), "en": f[4], "continent": f[8]}

places = []
for line in open(f"{SRC}/cities1000.txt", encoding="utf-8"):
    f = line.rstrip("\n").split("\t")
    # 只要中文名：带日文假名的（プラプラデーン郡）不要，空格去掉（「头 顿」）
    zh = [a.replace(" ", "") for a in f[3].split(",") if CJK.search(a) and not KANA.search(a)]
    if not zh:
        continue
    al = aliases_of(zh)
    # 主名：简体、去掉「市」等后缀后最短的那个（「福岡市」→「福冈」）
    simp = [re.sub(r"(广域市|特别市|广域|市|町|村)$", "", t2s(z)) for z in zh]
    main = sorted((s for s in simp if len(s) >= 2), key=len)[0] if any(len(s) >= 2 for s in simp) else t2s(zh[0])
    places.append({"id": int(f[0]), "zh": main, "en": f[1], "cc": f[8], "lat": round(float(f[4]), 4),
                   "lng": round(float(f[5]), 4), "pop": int(f[14] or 0), "aliases": al})


def nearest_cc(lat, lng):
    best, cc = 1e9, ""
    for p in places:
        d = (p["lat"] - lat) ** 2 + ((p["lng"] - lng) * math.cos(math.radians(lat))) ** 2
        if d < best:
            best, cc = d, p["cc"]
    return cc if best < 1.0 else ""      # 约 100 公里内才认


# 并入攻略目的地名（有坐标的），id 用负数，避免和 GeoNames 冲突
ours = {}
for f in glob.glob(f"{ROOT}/*/city_coordinates.json"):
    for name, ll in json.load(open(f, encoding="utf-8")).items():
        # 路线名（「新西兰南岛中线」「美东城市环线」）不是地名，不收
        if CJK.search(name) and isinstance(ll, list) and len(ll) == 2 and not re.search(r"线|环|经典|自驾|\+", name):
            ours.setdefault(name, ll)
by_alias = {}
for p in places:
    for a in p["aliases"]:
        by_alias.setdefault(a, []).append(p)
for i, (name, (lat, lng)) in enumerate(sorted(ours.items())):
    # 攻略里的同名地方优先（「皇后镇」是新西兰那个，不是巴黎郊区），主名也用攻略里的叫法
    near = [p for p in by_alias.get(name, []) if (p["lat"] - lat) ** 2 + (p["lng"] - lng) ** 2 < 1.0]
    if near:
        near[0]["ours"], near[0]["zh"] = True, name
        continue
    cc = nearest_cc(lat, lng)
    if cc:
        places.append({"id": -(i + 1), "zh": name, "en": "", "cc": cc, "lat": lat, "lng": lng,
                       "pop": 0, "aliases": [name], "ours": True})

# 手工补的热门地区/小镇（GeoNames 里是行政区或太小没收）：geo/extra_places.json
extra = os.path.join(ROOT, "geo", "extra_places.json")
for j, e in enumerate(json.load(open(extra, encoding="utf-8")) if os.path.exists(extra) else []):
    places.append({"id": -(100000 + j), "zh": e["zh"], "en": e.get("en", ""), "cc": e["cc"], "lat": e["lat"],
                   "lng": e["lng"], "pop": 0, "aliases": [e["zh"]] + e.get("aliases", []), "ours": True, "extra": True,
                   "region": e.get("region", False)})

os.makedirs(os.path.dirname(OUT), exist_ok=True)
json.dump({"source": "GeoNames cities1000 (CC-BY 4.0) + 攻略目的地", "countries": countries, "places": places},
          open(OUT, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
print(f"countries={len(countries)} places={len(places)} size={os.path.getsize(OUT)//1024}KB")
