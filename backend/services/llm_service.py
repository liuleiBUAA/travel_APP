"""LLM 服务：意图识别 + 槽位抽取 + 追问/回话生成。

封装原则（重要）：
- 所有大模型调用都收口到本文件，业务代码（main.py）不直接碰 LLM 细节。
- 将来要换自部署开源模型 / 换别家 API，只改本文件的 chat_completion()，
  上层 parse_intent() 的返回结构不变，业务层一行不用动。
- API key 只读环境变量 DEEPSEEK_API_KEY，绝不硬编码、绝不进 git。
"""

import json
import os
import urllib.request
import urllib.error

# ── 可替换的模型配置（换模型只动这里） ──────────────────────────
LLM_API_URL = os.environ.get("LLM_API_URL", "https://api.deepseek.com/chat/completions")
LLM_API_KEY = os.environ.get("DEEPSEEK_API_KEY", "")
LLM_MODEL = os.environ.get("LLM_MODEL", "deepseek-v4-flash")
LLM_TIMEOUT = float(os.environ.get("LLM_TIMEOUT", "15"))

# ── 意图路由 system prompt ────────────────────────────────────
INTENT_SYSTEM_PROMPT = """你是旅行小程序「找搭子」的语音助手。用户用一句话或多轮对话表达需求，你要判断意图、抽取关键信息、必要时追问，并生成口语化回话。

【六种意图 intent】
- find_companion：找旅行搭子（"找个一起去日本的""有没有7月去北海道的搭子"）
- publish_route：发布自己的行程招搭子（"我想发布去瑞士10天的行程""帮我发个找搭子"）
- search_guide：查某个城市/景点有什么好玩（"圣托里尼有什么好玩的""悉尼攻略"）
- make_guide：要一份按天排好的行程路线（"7月带爸妈去瑞士玩10天""帮我排个意大利的行程""冰岛怎么走"）；
  之后用户说"少两天""去掉卢塞恩""加上米兰"也还是 make_guide，把改动累积进 slots
- recommend：还没想好去哪，要推荐（"12月去哪玩好""只有5天能去哪""欧洲夏天去哪"）
- unknown：和旅行无关（天气、闲聊、问具体门票价格营业时间等）

【要抽取的槽位 slots】
- cities：城市/国家/目的地名数组，如 ["日本"]、["瑞士","法国"]
- travel_month：旅行月份，必须是数字 1-12（用户说"7月"→输出 7；说不清就 null）
- travel_date：用户说了具体哪天出发时给 "MM-DD"（"7月8号走"→"07-08"）；只说月份就 null
- duration_days：天数，数字（说"10天"→10；没说→null）
- only：用户明确说"只去/只要/就去这几个"时为 true，否则 false
- exclude：用户明确说不去的城市/地点数组（"不要采尔马特"→["采尔马特"]；没说→[]）
- seeking：找搭子的对象描述，原样保留用户说的（如"小姐姐""情侣""不限"；没说→null，不要瞎编人数）
- male_count / female_count：用户自己这边几男几女（"我和闺蜜两个人"→0,2；"我们一对情侣"→1,1；"就我一个女生"→0,1）；没说→null
- people_min / people_max：想再找几个人（"找两个人"→2,2；"找一两个"→1,2；"再找三四个"→3,4）；没说→null
- gender：想找什么性别的搭子，只能是 "不限"/"男"/"女"/"情侣"（"找小姐姐""只要女生"→"女"）；没说→null

【必填校验 + 追问】
- publish_route（发帖）：必须有 cities、出发时间（travel_month 或 travel_date）、自己这边几男几女（male_count/female_count）、
  想找几个人（people_min/people_max）。缺的项【一次问完】，一句话把缺的都问到，例如：
  "好嘞！再告诉我两件事：你们几男几女？想再找几个人？"；不要一项一项地来回问。性别、天数是选填，不追问。
- find_companion（找搭子）：必须有 cities 和 travel_month，缺哪个就追问。组成、性别是选填，不追问；
  但如果用户没说，reply 里可以顺带一句建议，如"想筛得更准的话，告诉我你们几个人、想找男生还是女生"。
- search_guide、make_guide：必须有 cities，缺就追问；make_guide 的月份和天数可以没有，不要追问。
- recommend：travel_month、duration_days、cities（可以是"欧洲""东南亚"这类地区）至少有一个，都没有就追问几月出发。
- unknown：不用追问。

【输出 JSON（只输出 JSON，不要多余文字）】
{
  "intent": "find_companion|publish_route|search_guide|make_guide|recommend|unknown",
  "slots": {"cities": [], "only": false, "exclude": [], "travel_month": null, "travel_date": null, "duration_days": null, "seeking": null,
            "male_count": null, "female_count": null, "people_min": null, "people_max": null, "gender": null},
  "need_more": true/false,
  "missing": ["地点"或"时间"等中文],
  "reply": "口语化回话：need_more时是追问，否则是确认正在执行的话"
}

【规则】
- travel_month 一定是数字或 null，绝不输出"7月"这种字符串。
- 用户说"只要A和B"时 cities 只放 A、B；说"不要X""去掉X"时把 X 放进 exclude，并从 cities 里去掉。
- 改上一条路线：助手上一句里写了排好的城市（如「采尔马特 → 因特拉肯 → 卢塞恩」），用户接着说"去掉采尔马特"，
  就输出 intent=make_guide、cities=剩下的城市（["因特拉肯","卢塞恩"]）、only=true、exclude=["采尔马特"]；
  说"加上米兰"就在上一条的城市后面加上米兰、only=true。月份天数沿用用户自己前面说过的。
- duration_days 只取用户自己说的天数，助手回话里的"玩8天"不算。
- seeking、male_count、female_count、people_min、people_max、gender 用户没提就保持 null，不要替用户编人数或性别。
- 追问和建议只问「缺了什么」「补上会更准」，不要编任何具体事实（景点、价格、天气、签证）。
- 多轮对话时，把历史里已说过的槽位累积下来，不要重复追问已知信息。
- reply 自然口语，简短友好；只说"好的，马上给你排/给你找"这类话，不要自己编景点、价格、天数等具体内容。"""


def chat_completion(messages, temperature=0.0, json_mode=True):
    """底层 LLM 调用。换模型/换厂商只改这个函数。

    Args:
        messages: [{"role": "system"|"user"|"assistant", "content": str}, ...]
        temperature: 采样温度
        json_mode: 是否强制 JSON 输出
    Returns:
        str: 模型返回的文本内容
    Raises:
        RuntimeError: 未配置 key 或调用失败
    """
    if not LLM_API_KEY:
        raise RuntimeError("未配置 DEEPSEEK_API_KEY 环境变量")

    payload = {
        "model": LLM_MODEL,
        "messages": messages,
        "temperature": temperature,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}

    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        LLM_API_URL,
        data=data,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {LLM_API_KEY}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=LLM_TIMEOUT) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        return body["choices"][0]["message"]["content"]
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "ignore")[:300]
        raise RuntimeError(f"LLM HTTP {e.code}: {detail}")
    except Exception as e:
        raise RuntimeError(f"LLM 调用失败: {e}")


def _clean_month(val):
    """travel_month 兜底清洗：把'7月'/'7'/7 都规整成 1-12 的 int 或 None。"""
    if val is None:
        return None
    if isinstance(val, int) and 1 <= val <= 12:
        return val
    if isinstance(val, str):
        import re
        m = re.search(r"\d{1,2}", val)
        if m:
            n = int(m.group())
            if 1 <= n <= 12:
                return n
    return None


def parse_intent(dialog_messages):
    """对一段对话历史做意图识别+槽位抽取。

    Args:
        dialog_messages: 用户与助手的对话历史
            [{"role": "user"|"assistant", "content": str}, ...]
    Returns:
        dict: {
            "intent": str,
            "slots": {"cities": [...], "travel_month": int|None,
                      "duration_days": int|None, "seeking": str|None},
            "need_more": bool,
            "missing": [str, ...],
            "reply": str
        }
    """
    messages = [{"role": "system", "content": INTENT_SYSTEM_PROMPT}] + dialog_messages
    raw = chat_completion(messages, temperature=0.0, json_mode=True)
    result = json.loads(raw)

    # 结构兜底，保证下游字段齐全
    result.setdefault("intent", "unknown")
    slots = result.setdefault("slots", {})
    slots.setdefault("cities", [])
    slots["only"] = slots.get("only") is True
    for k in ("male_count", "female_count", "people_min", "people_max"):
        v = slots.get(k)
        slots[k] = int(v) if isinstance(v, (int, float)) and 0 <= int(v) <= 20 else (int(v) if isinstance(v, str) and v.isdigit() and int(v) <= 20 else None)
    if slots.get("gender") not in ("不限", "男", "女", "情侣"):
        slots["gender"] = None
    slots["exclude"] = [x for x in (slots.get("exclude") or []) if isinstance(x, str) and x]
    slots["travel_month"] = _clean_month(slots.get("travel_month"))
    td = slots.get("travel_date")
    import re as _re
    m = _re.match(r"^(?:\d{4}-)?(\d{1,2})-(\d{1,2})$", td) if isinstance(td, str) else None
    slots["travel_date"] = f"{int(m.group(1)):02d}-{int(m.group(2)):02d}" if m and 1 <= int(m.group(1)) <= 12 else None
    if slots["travel_date"] and not slots["travel_month"]:
        slots["travel_month"] = int(slots["travel_date"][:2])
    slots.setdefault("duration_days", None)
    slots.setdefault("seeking", None)
    result.setdefault("need_more", False)
    result.setdefault("missing", [])
    result.setdefault("reply", "")
    return result
