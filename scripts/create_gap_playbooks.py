#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""给经典路线里还点不开的地方新建 playbook：素材只取 scripts/raw 里对应源站（美旅通/欧萌客/日旅通/澳新通）的原帖，
提示词和铁律复用 rewrite_playbooks.py。已存在的文件不覆盖。
用法：python3 scripts/create_gap_playbooks.py
"""
import os, json
from concurrent.futures import ThreadPoolExecutor
import rewrite_playbooks as rp

rp.MODEL = "us.anthropic.claude-sonnet-5-5"


def _invoke(system, user, max_tokens=8192):
    """新模型返回里可能先有非文本块，只取文本块。"""
    body = {"anthropic_version": "bedrock-2023-05-31", "max_tokens": max_tokens,
            "system": system, "messages": [{"role": "user", "content": user}]}
    r = rp.bedrock.invoke_model(modelId=rp.MODEL, contentType="application/json",
                                accept="application/json", body=json.dumps(body))
    blocks = json.loads(r["body"].read())["content"]
    return "".join(b.get("text", "") for b in blocks if b.get("type") == "text").strip()


rp._invoke = _invoke
BASE, RAW = rp.BASE, rp.RAW

# (国家目录, 文件名, 类型, name, aliases（会在每日行程文字里匹配）, city, 源站, [原帖文件])
GAPS = [
 ("美国","黄石国家公园.json","attraction","黄石国家公园",["黄石：","Old Faithful","Grand Prismatic"],"西黄石","meilvtong",["黄石国家公园攻略_10.md","盐湖城到黄石公园_267.md"]),
 ("美国","大提顿国家公园.json","attraction","大提顿国家公园",["大提顿","Jenny Lake"],"杰克逊","meilvtong",["大提顿国家公园攻略_50.md","杰克逊小镇攻略_422.md"]),
 ("美国","羚羊谷.json","attraction","羚羊谷",["羚羊谷"],"佩吉","meilvtong",["羚羊谷攻略_29.md","拉斯维加斯到羚羊谷一日游_463.md"]),
 ("美国","马蹄湾.json","attraction","马蹄湾",["马蹄湾"],"佩吉","meilvtong",["马蹄湾攻略_28.md"]),
 ("美国","大峡谷国家公园.json","attraction","大峡谷国家公园",["大峡谷（南缘）","大峡谷南缘"],"大峡谷","meilvtong",["大峡谷旅游攻略_6.md","拉斯维加斯到大峡谷一日游_280.md"]),
 ("美国","锡安国家公园.json","attraction","锡安国家公园",["锡安"],"斯普林代尔","meilvtong",["锡安国家公园攻略_48.md"]),
 ("美国","布莱斯峡谷国家公园.json","attraction","布莱斯峡谷国家公园",["布莱斯峡谷"],"布莱斯峡谷城","meilvtong",["布莱斯峡谷国家公园攻略_49.md"]),
 ("美国","拱门国家公园.json","attraction","拱门国家公园",["拱门","Delicate Arch"],"摩押","meilvtong",["拱门国家公园攻略_8.md"]),
 ("美国","蒙特雷.json","attraction","蒙特雷",["蒙特雷"],"蒙特雷","meilvtong",["蒙特雷攻略_166.md"]),
 ("美国","17英里.json","attraction","17英里",["17英里"],"蒙特雷","meilvtong",["加州17英里攻略_162.md"]),
 ("美国","卡梅尔小镇.json","attraction","卡梅尔小镇",["卡梅尔"],"蒙特雷","meilvtong",["卡梅尔小镇攻略_417.md"]),
 ("美国","大苏尔.json","attraction","大苏尔",["大苏尔","Big Sur","Bixby Bridge"],"大苏尔","meilvtong",["Big Sur 攻略_457.md"]),
 ("美国","SLO小镇与Pismo Beach.json","attraction","SLO小镇与Pismo Beach",["圣路易斯奥比斯波","Pismo Beach"],"圣路易斯奥比斯波","meilvtong",["SLO小镇与 Pismo Beach_455.md"]),
 ("美国","丹麦小镇.json","attraction","丹麦小镇",["丹麦小镇","Solvang"],"洛杉矶","meilvtong",["丹麦小镇攻略_413.md"]),
 ("美国","圣巴巴拉.json","attraction","圣巴巴拉",["圣巴巴拉"],"洛杉矶","meilvtong",["圣巴巴拉小镇攻略_157.md"]),
 ("美国","奥林匹克国家公园.json","attraction","奥林匹克国家公园",["奥林匹克"],"西雅图","meilvtong",["奥林匹克国家公园攻略_69.md"]),
 ("美国","雷尼尔山国家公园.json","attraction","雷尼尔山国家公园",["雷尼尔山"],"西雅图","meilvtong",["雷尼尔山国家公园攻略_56.md"]),
 ("美国","北瀑布国家公园.json","attraction","北瀑布国家公园",["北瀑布"],"西雅图","meilvtong",["北瀑布国家公园攻略_144.md"]),
 ("美国","迪纳利国家公园.json","attraction","迪纳利国家公园",["迪纳利"],"安克雷奇","meilvtong",["迪纳利国家公园攻略_85.md"]),
 ("美国","基奈峡湾国家公园.json","attraction","基奈峡湾国家公园",["基奈峡湾","Exit Glacier"],"安克雷奇","meilvtong",["基奈峡湾国家公园攻略_84.md"]),
 ("美国","自由女神像.json","attraction","自由女神像",["自由女神"],"纽约","meilvtong",["自由女神像攻略_301.md"]),
 ("美国","大沼泽地国家公园.json","attraction","大沼泽地国家公园",["大沼泽地"],"迈阿密","meilvtong",["大沼泽地国家公园攻略_36.md"]),
 ("美国","肯尼迪航天中心.json","attraction","肯尼迪航天中心",["肯尼迪航天中心","航天中心"],"奥兰多","meilvtong",["肯尼迪航天中心攻略_43.md"]),
 ("新西兰","瓦纳卡城市攻略.json","city","瓦纳卡",["Wanaka"],"瓦纳卡","aoxintong",["瓦纳卡旅游攻略_69138.md"]),
 ("新西兰","基督城城市攻略.json","city","基督城",["Christchurch"],"基督城","aoxintong",["基督城旅游攻略_68525.md"]),
 ("新西兰","库克山.json","attraction","库克山",["库克山","胡克峡谷"],"库克山","aoxintong",["库克山旅游攻略_68967.md"]),
 ("新西兰","蒂卡波.json","attraction","蒂卡波",["蒂卡波","好牧羊人教堂"],"蒂卡波","aoxintong",["蒂卡波攻略_68500.md"]),
 ("新西兰","米尔福德峡湾.json","attraction","米尔福德峡湾",["米尔福德峡湾"],"皇后镇","aoxintong",["米尔福德峡湾攻略_68562.md"]),
 ("澳大利亚","大堡礁.json","attraction","大堡礁",["大堡礁"],"凯恩斯","aoxintong",["大堡礁旅游攻略_18053.md"]),
 ("澳大利亚","库兰达热带雨林.json","attraction","库兰达热带雨林",["库兰达"],"凯恩斯","aoxintong",["库兰达热带雨林_69225.md"]),
 ("日本","河口湖.json","attraction","河口湖",["河口湖"],"三岛","rilvtong",["河口湖一日游攻略_76.md","东京到河口湖_2029.md"]),
 ("日本","箱根.json","attraction","箱根",["箱根"],"三岛","rilvtong",["箱根一日游攻略_261.md","东京到箱根_685.md"]),
 ("日本","镰仓.json","attraction","镰仓",["镰仓"],"东京","rilvtong",["镰仓一日游攻略_250.md"]),
 ("日本","岚山.json","attraction","岚山",["岚山"],"京都","rilvtong",["岚山一日游攻略_119.md"]),
 ("意大利","庞贝古城.json","attraction","庞贝古城",["庞贝古城"],"那不勒斯","oumengke",["庞贝古城攻略_276.md"]),
 ("北欧","特罗姆瑟极光与雪橇.json","attraction","特罗姆瑟极光与雪橇",["狗拉雪橇","驯鹿营地","跟团追极光"],"特罗姆瑟","oumengke",["特罗姆瑟旅游攻略_250.md"]),
 ("希腊","米克诺斯.json","attraction","米克诺斯",["小威尼斯","风车阵"],"米克诺斯","oumengke",["米克诺斯岛攻略_157.md"]),
]

def one(g):
    country, fn, typ, name, aliases, city, site, raws = g
    path = os.path.join(BASE, country, fn)
    if os.path.exists(path):
        return f"SKIP 已存在 {country}/{fn}"
    mats = []
    for r in raws:
        p = os.path.join(RAW, site, r)
        if not os.path.exists(p):
            return f"NO_RAW {site}/{r}"
        mats.append(f"【{r[:-3]}】\n{open(p, encoding='utf-8').read()[:20000]}")
    mat = "\n\n---\n\n".join(mats)[:55000]
    if typ == "city":
        system = rp.SYS_CITY
        user = f"城市：{name} 国家：{country}\n参考：name={name}, aliases={aliases}\n\n【源站原始攻略素材】：\n{mat}\n\n输出对齐schema的JSON。"
    else:
        system = rp.SYS_ATTR
        user = f"景点：{name} 城市：{city} 国家：{country}\n参考：aliases={aliases}\n\n【源站原始攻略素材】：\n{mat}\n\n输出对齐schema的JSON。"
    d = rp.parse_json_retry(system, user, f"{country}/{fn}")
    if d is None:
        return f"PARSE_FAIL {country}/{fn}"
    # 名字、别名、类型以我们为准：别名决定能不能挂到每日行程上
    d.update({"name": name, "type": typ, "country": country, "city": city if typ != "city" else name})
    d["aliases"] = list(dict.fromkeys(aliases + [a for a in d.get("aliases", []) if a not in aliases]))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(d, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    return f"OK {country}/{fn} sections={len(d.get('sections', []))} acts={len(d.get('activities', []) or d.get('attractions', []))}"

if __name__ == "__main__":
    with ThreadPoolExecutor(max_workers=6) as ex:
        for r in ex.map(one, GAPS):
            print(r, flush=True)
