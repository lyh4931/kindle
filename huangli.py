#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Kindle Voyage 万年历生成端原型：中式黄历 + 时间 + 联网天气

输出 1072x1448 纯黑白 PNG（Voyage / Paperwhite 300ppi 竖屏），供 Kindle
休眠屏保直接替换使用。仅依赖 Pillow，其余为标准库。

运行（本机 Python 3.11 已带 Pillow 12）:
    py -3.11 huangli.py --selftest
    py -3.11 huangli.py --offline
    py -3.11 huangli.py --city 上海 --lat 31.2304 --lon 121.4737
    py -3.11 huangli.py --offline --date 2027-02-06 --time 09:00
    py -3.11 huangli.py --offline --serve 8765
    py -3.11 huangli.py --offline --date 2026-11-30 --lunar-first-day day  # 初一显示「初一」
    py -3.11 huangli.py --offline --footer "某某题"                        # 需要时自定义月历附注

生产部署建议:
    设备端与 1900-2100 农历/节气算法请复用
    https://github.com/fanzhh/kindle-calendar-weather (MIT)
    本文件的价值是「1072x1448 中式黄历版面」与「宜忌/干支/冲煞」模块，
    可通过 --calendar-json 注入权威历法数据，避免重复实现。
"""

from __future__ import annotations

import argparse
import calendar
import datetime as dt
import http.server
import json
import os
import sys
import urllib.parse
import urllib.request

from PIL import Image, ImageDraw, ImageFont

W, H = 1072, 1448
BLACK = (0, 0, 0)
WHITE = (255, 255, 255)

_WIN_FONTS = {
    "song": r"C:\Windows\Fonts\simsun.ttc",
    "kai": r"C:\Windows\Fonts\simkai.ttf",
    "hei": r"C:\Windows\Fonts\simhei.ttf",
    "deng": r"C:\Windows\Fonts\Deng.ttf",
}
_LINUX_FONTS = {
    "song": "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
    "kai": "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
    "hei": "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "deng": "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
}
FONTS = _WIN_FONTS if os.name == "nt" else _LINUX_FONTS
FONT_FALLBACKS = list(_WIN_FONTS.values()) + list(_LINUX_FONTS.values())
_FCACHE: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def F(kind: str, size: int) -> ImageFont.FreeTypeFont:
    key = (kind, size)
    if key not in _FCACHE:
        path = FONTS[kind]
        if not os.path.exists(path):
            path = next((p for p in FONT_FALLBACKS if os.path.exists(p)), path)
        idx = 2 if ("Noto" in path and path.endswith(".ttc")) else 0
        _FCACHE[key] = ImageFont.truetype(path, size, index=idx)
    return _FCACHE[key]


GAN = "甲乙丙丁戊己庚辛壬癸"
ZHI = "子丑寅卯辰巳午未申酉戌亥"
SX = "鼠牛虎兔龙蛇马羊猴鸡狗猪"
GZ = [GAN[i % 10] + ZHI[i % 12] for i in range(60)]
WEEK = "一二三四五六日"
CN_NUM = "零一二三四五六七八九"
CN_MONTH = ["正", "二", "三", "四", "五", "六", "七", "八", "九", "十", "冬", "腊"]

# 1900-2049 农历大小月/闰月数据表。覆盖 150 年，足够设备生命周期使用。
# 每年一个 20 位编码：高 12 位为大小月，bit16 为闰月天数，低 4 位为闰月月份。
LUNAR_INFO = [
    0x04bd8, 0x04ae0, 0x0a570, 0x054d5, 0x0d260, 0x0d950, 0x16554, 0x056a0, 0x09ad0, 0x055d2,
    0x04ae0, 0x0a5b6, 0x0a4d0, 0x0d250, 0x1d255, 0x0b540, 0x0d6a0, 0x0ada2, 0x095b0, 0x14977,
    0x04970, 0x0a4b0, 0x0b4b5, 0x06a50, 0x06d40, 0x1ab54, 0x02b60, 0x09570, 0x052f2, 0x04970,
    0x06566, 0x0d4a0, 0x0ea50, 0x06e95, 0x05ad0, 0x02b60, 0x186e3, 0x092e0, 0x1c8d7, 0x0c950,
    0x0d4a0, 0x1d8a6, 0x0b550, 0x056a0, 0x1a5b4, 0x025d0, 0x092d0, 0x0d2b2, 0x0a950, 0x0b557,
    0x06ca0, 0x0b550, 0x15355, 0x04da0, 0x0a5d0, 0x14573, 0x052d0, 0x0a9a8, 0x0e950, 0x06aa0,
    0x0aea6, 0x0ab50, 0x04b60, 0x0aae4, 0x0a570, 0x05260, 0x0f263, 0x0d950, 0x05b57, 0x056a0,
    0x096d0, 0x04dd5, 0x04ad0, 0x0a4d0, 0x0d4d4, 0x0d250, 0x0d558, 0x0b540, 0x0b6a0, 0x195a6,
    0x095b0, 0x049b0, 0x0a974, 0x0a4b0, 0x0b27a, 0x06a50, 0x06d40, 0x0af46, 0x0ab60, 0x09570,
    0x04af5, 0x04970, 0x064b0, 0x074a3, 0x0ea50, 0x06b58, 0x05ac0, 0x0ab60, 0x096d5, 0x092e0,
    0x0c960, 0x0d954, 0x0d4a0, 0x0da50, 0x07552, 0x056a0, 0x0abb7, 0x025d0, 0x092d0, 0x0cab5,
    0x0a950, 0x0b4a0, 0x0baa4, 0x0ad50, 0x055d9, 0x04ba0, 0x0a5b0, 0x15176, 0x052b0, 0x0a930,
    0x07954, 0x06aa0, 0x0ad50, 0x05b52, 0x04b60, 0x0a6e6, 0x0a4e0, 0x0d260, 0x0ea65, 0x0d530,
    0x05aa0, 0x076a3, 0x096d0, 0x04bd7, 0x04ad0, 0x0a4d0, 0x1d0b6, 0x0d250, 0x0d520, 0x0dd45,
    0x0b5a0, 0x056d0, 0x055b2, 0x049b0, 0x0a577, 0x0a4b0, 0x0aa50, 0x1b255, 0x06d20, 0x0ada0,
]

# 24 节气相对 1900-01-06 02:05 UTC 的分钟偏移（经典近似算法，误差约 +/-1 日）
S_TERM_INFO = [
    0, 21208, 42467, 63836, 85337, 107014, 128867, 150921,
    173149, 195551, 218072, 240693, 263343, 285989, 308563, 331033,
    353350, 375494, 397447, 419210, 440795, 462224, 483532, 504758,
]
TERM_NAMES = [
    "小寒", "大寒", "立春", "雨水", "惊蛰", "春分", "清明", "谷雨",
    "立夏", "小满", "芒种", "夏至", "小暑", "大暑", "立秋", "处暑",
    "白露", "秋分", "寒露", "霜降", "立冬", "小雪", "大雪", "冬至",
]

# 建除十二神宜忌（民俗简化版，非权威通书数据）
JIANCHU = ["建", "除", "满", "平", "定", "执", "破", "危", "成", "收", "开", "闭"]
YIJI = {
    "建": ("出行 上任 见贵 求财 祭祀", "动土 开仓 掘井 乘船"),
    "除": ("除服 疗病 出行 拆卸 扫舍", "求官 赴任 嫁娶 开市"),
    "满": ("祭祀 祈福 开市 交易 进人口", "服药 栽种 安葬 掘井"),
    "平": ("修饰垣墙 平治道涂 嫁娶 安床", "掘井 开渠 种植 争讼"),
    "定": ("祭祀 祈福 订盟 纳采 嫁娶", "诉讼 出行 交涉 就医"),
    "执": ("捕捉 结网 造屋 收敛 祭祀", "开市 交易 移徙 出行"),
    "破": ("破屋坏垣 求医治病", "嫁娶 开市 动土 诸吉事"),
    "危": ("安床 祭祀 祈福 纳畜", "登高 行船 涉险 乘车"),
    "成": ("开市 交易 入学 嫁娶 动土", "诉讼 争执 拆卸"),
    "收": ("纳财 进人口 栽种 捕捉", "出行 安葬 开市 放水"),
    "开": ("祭祀 祈福 入学 开市 动土", "安葬 放水 乘船"),
    "闭": ("筑堤 埋穴 修补 收敛", "开市 出行 手术 诸吉事"),
}

NAYIN = [
    "海中金", "炉中火", "大林木", "路旁土", "剑锋金", "山头火", "涧下水", "城头土", "白蜡金", "杨柳木",
    "泉中水", "屋上土", "霹雳火", "松柏木", "长流水", "沙中金", "山下火", "平地木", "壁上土", "金箔金",
    "覆灯火", "天河水", "大驿土", "钗钏金", "桑柘木", "大溪水", "沙中土", "天上火", "石榴木", "大海水",
]

PENGZU_GAN = [
    "甲不开仓财物耗散", "乙不栽植千株不长", "丙不修灶必见灾殃", "丁不剃头头必生疮",
    "戊不受田田主不祥", "己不破券二比并亡", "庚不经络织机虚张", "辛不合酱主人不尝",
    "壬不汲水更难提防", "癸不词讼理弱敌强",
]
PENGZU_ZHI = [
    "子不问卜自惹祸殃", "丑不冠带主不还乡", "寅不祭祀神鬼不尝", "卯不穿井水泉不香",
    "辰不哭泣必主重丧", "巳不远行财物伏藏", "午不苫盖屋主更张", "未不服药毒气入肠",
    "申不安床鬼祟入房", "酉不会客醉坐颠狂", "戌不吃犬作怪上床", "亥不嫁娶不利新郎",
]

SHICHEN = [
    ("子", 23, 1), ("丑", 1, 3), ("寅", 3, 5), ("卯", 5, 7), ("辰", 7, 9), ("巳", 9, 11),
    ("午", 11, 13), ("未", 13, 15), ("申", 15, 17), ("酉", 17, 19), ("戌", 19, 21), ("亥", 21, 23),
]

WMO = {
    0: "晴", 1: "晴间多云", 2: "多云", 3: "阴", 45: "雾", 48: "冻雾",
    51: "小毛毛雨", 53: "毛毛雨", 55: "密毛毛雨", 61: "小雨", 63: "中雨", 65: "大雨",
    66: "冻雨", 67: "强冻雨", 71: "小雪", 73: "中雪", 75: "大雪", 77: "米雪",
    80: "阵雨", 81: "强阵雨", 82: "暴雨", 85: "阵雪", 86: "强阵雪",
    95: "雷雨", 96: "雷雨伴冰雹", 99: "强雷雨伴冰雹",
}
SHA = {0: "南", 4: "南", 8: "南", 2: "北", 6: "北", 10: "北",
       1: "东", 5: "东", 9: "东", 3: "西", 7: "西", 11: "西"}

SAMPLE_WEATHER = {
    "current": {"temperature_2m": 14.0, "apparent_temperature": 13.0,
                "relative_humidity_2m": 68, "weather_code": 2, "wind_speed_10m": 12.0},
    "daily": {
        "time": ["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03"],
        "weather_code": [2, 61, 3, 0],
        "temperature_2m_max": [16.0, 15.0, 13.0, 11.0],
        "temperature_2m_min": [9.0, 8.0, 6.0, 3.0],
        "precipitation_probability_max": [20, 60, 30, 10],
    },
}


# ---------- 历法 ----------

def lunar_info(y: int) -> int:
    if not 1900 <= y <= 2049:
        raise ValueError(f"农历数据表仅覆盖 1900-2049，收到 {y}；请用 --calendar-json 注入数据")
    return LUNAR_INFO[y - 1900]


def leap_month(y: int) -> int:
    return lunar_info(y) & 0xF


def leap_days(y: int) -> int:
    if leap_month(y):
        return 30 if (lunar_info(y) & 0x10000) else 29
    return 0


def month_days(y: int, m: int) -> int:
    return 30 if (lunar_info(y) & (0x10000 >> m)) else 29


def lunar_year_days(y: int) -> int:
    total = 348
    info = lunar_info(y)
    mask = 0x8000
    while mask > 0x8:
        if info & mask:
            total += 1
        mask >>= 1
    return total + leap_days(y)


def lunar_date(d: dt.date) -> tuple[int, int, int, bool]:
    """返回 (农历年, 月, 日, 是否闰月)。基准：1900-01-31 = 庚子年正月初一。"""
    offset = (d - dt.date(1900, 1, 31)).days
    if offset < 0:
        raise ValueError("日期早于 1900-01-31")
    y = 1900
    while y <= 2049:
        dy = lunar_year_days(y)
        if offset < dy:
            break
        offset -= dy
        y += 1
    leap = leap_month(y)
    is_leap = False
    m = 1
    temp = 0
    while m < 13 and offset >= 0:
        if leap > 0 and m == leap + 1 and not is_leap:
            m -= 1
            is_leap = True
            temp = leap_days(y)
        else:
            temp = month_days(y, m)
        if is_leap and m == leap + 1:
            is_leap = False
        offset -= temp
        m += 1
    if offset < 0:
        offset += temp
        m -= 1
    return y, m, offset + 1, is_leap


def cn_day(n: int) -> str:
    if n == 10:
        return "初十"
    if n == 20:
        return "二十"
    if n == 30:
        return "三十"
    tens = (n - 1) // 10
    if tens == 0:
        return "初" + CN_NUM[n % 10]
    if tens == 1:
        return "十" + CN_NUM[n % 10]
    return "廿" + CN_NUM[n % 10]


def ganzhi_year(y: int) -> str:
    return GZ[(y - 1984) % 60]


def ganzhi_day(d: dt.date) -> str:
    """以 2026-11-30 = 戊申（序号 44）为锚点推算任意日期日干支。"""
    return GZ[(44 + (d - dt.date(2026, 11, 30)).days) % 60]


def solar_term_day(y: int, n: int) -> int:
    base = dt.datetime(1900, 1, 6, 2, 5)
    ms = 31556925974.7 * (y - 1900) + S_TERM_INFO[n] * 60000
    return (base + dt.timedelta(milliseconds=ms)).day


def jie_month_index(d: dt.date) -> int:
    """节气月序：0=寅月 ... 11=丑月。每月以「节」为界。"""
    n = 2 * (d.month - 1)
    boundary = solar_term_day(d.year, n)
    base = (d.month - 2) % 12 if d.day >= boundary else (d.month - 3) % 12
    return base


def ganzhi_month(d: dt.date) -> str:
    yg = (d.year - 1984) % 10
    yin_gan = (2 * yg + 2) % 10
    idx = jie_month_index(d)
    return GAN[(yin_gan + idx) % 10] + ZHI[(2 + idx) % 12]


def next_term(d: dt.date) -> tuple[str, int, int]:
    for m in range(d.month, 13):
        for n in (2 * (m - 1), 2 * (m - 1) + 1):
            if n >= 24:
                continue
            day = solar_term_day(d.year, n)
            if m > d.month or day > d.day:
                return TERM_NAMES[n], m, day
    return TERM_NAMES[0], 1, solar_term_day(d.year + 1, 0)


def shichen(hour: int) -> tuple[str, int, int]:
    for name, start, end in SHICHEN:
        if (hour >= start or hour < end) if start > end else (start <= hour < end):
            return name, start, end
    return "子", 23, 1


def huangli(d: dt.date) -> dict:
    gy, gm, gd, is_leap = lunar_date(d)
    day_gz = ganzhi_day(d)
    gz_idx = GZ.index(day_gz)
    day_zhi = gz_idx % 12
    day_gan = gz_idx % 10
    month_zhi = (2 + jie_month_index(d)) % 12
    jc = JIANCHU[(day_zhi - month_zhi) % 12]
    yi, ji = YIJI[jc]
    chong = (day_zhi + 6) % 12
    return {
        "lunar_text": ("闰" if is_leap else "") + CN_MONTH[gm - 1] + "月" + cn_day(gd),
        "ganzhi_year": ganzhi_year(d.year),
        "ganzhi_month": ganzhi_month(d),
        "ganzhi_day": day_gz,
        "shengxiao": SX[(d.year - 1984) % 12],
        "nayin": NAYIN[gz_idx // 2],
        "jianchu": jc,
        "yi": yi.split(),
        "ji": ji.split(),
        "chong": ZHI[chong] + "（" + SX[chong] + "）",
        "sha": SHA[day_zhi],
        "pengzu_gan": PENGZU_GAN[day_gan],
        "pengzu_zhi": PENGZU_ZHI[day_zhi],
    }


def selftest() -> None:
    """用香港天文台 2026 年公历农历对照表校验历法核心。"""
    cases = [
        (dt.date(2026, 2, 17), "正月初一"),
        (dt.date(2026, 11, 9), "十月初一"),
        (dt.date(2026, 11, 30), "十月廿二"),
        (dt.date(2025, 1, 29), "正月初一"),
    ]
    ok = True
    for d, expect in cases:
        _, m, day, leap = lunar_date(d)
        got = ("闰" if leap else "") + CN_MONTH[m - 1] + "月" + cn_day(day)
        mark = "OK  " if got == expect else "FAIL"
        ok &= got == expect
        print(f"  [{mark}] {d}  农历 {got}  (期望 {expect})")
    checks = [
        ("2026 年干支", ganzhi_year(2026), "丙午"),
        ("2026-11-30 日干支", ganzhi_day(dt.date(2026, 11, 30)), "戊申"),
        ("2026-11-30 月干支", ganzhi_month(dt.date(2026, 11, 30)), "己亥"),
        ("2026-11-30 纳音", huangli(dt.date(2026, 11, 30))["nayin"], "大驿土"),
        ("2026-11-30 冲", huangli(dt.date(2026, 11, 30))["chong"], "寅（虎）"),
        ("2026-11-30 煞", huangli(dt.date(2026, 11, 30))["sha"], "南"),
    ]
    for label, got, expect in checks:
        mark = "OK  " if got == expect else "FAIL"
        ok &= got == expect
        print(f"  [{mark}] {label}: {got}  (期望 {expect})")
    print(f"  [INFO] 节气近似值: 2026 立冬 11/{solar_term_day(2026, 20)}, "
          f"小雪 11/{solar_term_day(2026, 21)}, 大雪 12/{solar_term_day(2026, 22)}")
    print("  [INFO] 香港天文台实测: 立冬 11/7、小雪 11/22；近似算法允许 +/-1 日")
    print("SELFTEST " + ("PASS" if ok else "FAIL"))
    if not ok:
        sys.exit(1)


# ---------- 天气 ----------

def fetch_weather(lat: float, lon: float) -> dict:
    params = {
        "latitude": lat, "longitude": lon,
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "timezone": "Asia/Shanghai", "forecast_days": "4",
    }
    url = "https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=12) as resp:
        return json.loads(resp.read().decode("utf-8"))


def weather_view(w: dict, d: dt.date) -> dict:
    cur = w["current"]
    daily = w["daily"]
    idx = 0
    for i, t in enumerate(daily["time"]):
        if t == d.isoformat():
            idx = i
            break
    hi = daily["temperature_2m_max"][idx]
    lo = daily["temperature_2m_min"][idx]
    temp = cur["temperature_2m"]
    hi = max(hi, temp)
    lo = min(lo, temp)
    forecast = []
    for i in range(idx + 1, min(idx + 4, len(daily["time"]))):
        wd = dt.date.fromisoformat(daily["time"][i])
        forecast.append({
            "label": "周" + WEEK[wd.weekday()],
            "desc": WMO.get(daily["weather_code"][i], "未知"),
            "hi": round(daily["temperature_2m_max"][i]),
            "lo": round(daily["temperature_2m_min"][i]),
            "pop": daily["precipitation_probability_max"][i],
        })
    return {
        "temp": round(temp), "feel": round(cur["apparent_temperature"]),
        "desc": WMO.get(cur["weather_code"], "未知"),
        "humidity": round(cur["relative_humidity_2m"]),
        "wind": round(cur["wind_speed_10m"]),
        "hi": round(hi), "lo": round(lo),
        "pop": daily["precipitation_probability_max"][idx],
        "forecast": forecast,
    }


# ---------- 绘图 ----------

def text(draw, x, y, s, font, fill=BLACK):
    draw.text((x, y), s, font=font, fill=fill)


def center(draw, cx, y, s, font, fill=BLACK):
    box = draw.textbbox((0, 0), s, font=font)
    draw.text((cx - (box[2] - box[0]) / 2, y), s, font=font, fill=fill)


def right(draw, rx, y, s, font, fill=BLACK):
    box = draw.textbbox((0, 0), s, font=font)
    draw.text((rx - (box[2] - box[0]), y), s, font=font, fill=fill)


def rule(draw, y, width=2, x1=64, x2=1008):
    draw.rectangle((x1, y, x2, y + width), fill=BLACK)


def badge(draw, box, label, size=38):
    draw.rectangle(box, fill=BLACK)
    cx = (box[0] + box[2]) / 2
    font = F("kai", size)
    box_t = draw.textbbox((0, 0), label, font=font)
    tw = box_t[2] - box_t[0]
    th = box_t[3] - box_t[1]
    draw.text((cx - tw / 2, (box[1] + box[3]) / 2 - th / 2 - box_t[1]), label, font=font, fill=WHITE)


def two_per_line(items, per=2):
    return ["　".join(items[i:i + per]) for i in range(0, len(items), per)]


def render(data: dict, path: str) -> None:
    img = Image.new("RGB", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    d.rectangle((24, 24, 1048, 1424), outline=BLACK, width=3)
    d.rectangle((34, 34, 1038, 1414), outline=BLACK, width=1)

    d_t = data["date"]
    hl = data["huangli"]
    wv = data["weather"]
    hh, mm = data["time"]

    # 页眉
    center(d, 536, 50, "黄　历", F("kai", 50))
    text(d, 64, 66, data["ganzhi_year"] + "年 · 肖" + hl["shengxiao"], F("song", 26))
    right(d, 1008, 66, "公元 " + str(d_t.year) + " 年", F("song", 26))
    rule(d, 126)

    # 主日期
    text(d, 60, 132, str(d_t.day).zfill(2), F("deng", 186))
    right(d, 1008, 150, str(d_t.year) + " 年 " + str(d_t.month) + " 月", F("song", 44))
    right(d, 1008, 215, "星期" + WEEK[d_t.weekday()], F("kai", 40))
    right(d, 1008, 275, hl["ganzhi_day"] + "日 · " + hl["nayin"], F("song", 30))
    rule(d, 342)

    # 农历与节气
    text(d, 64, 356, "农历 " + hl["lunar_text"], F("kai", 42))
    right(d, 1008, 364, hl["ganzhi_year"] + "年 " + hl["ganzhi_month"] + "月 " + hl["ganzhi_day"] + "日", F("song", 30))
    nt = data["next_term"]
    text(d, 64, 418, "节气　下一节 " + nt[0] + "　" + str(nt[1]) + "月" + str(nt[2]) + "日", F("song", 28))
    rule(d, 466)

    # 宜 / 忌
    badge(d, (64, 482, 152, 540), "宜")
    badge(d, (552, 482, 640, 540), "忌")
    for i, line in enumerate(two_per_line(hl["yi"])):
        text(d, 176, 486 + i * 42, line, F("kai", 34))
    for i, line in enumerate(two_per_line(hl["ji"])):
        text(d, 664, 486 + i * 42, line, F("kai", 34))
    text(d, 64, 620, "值神　" + hl["jianchu"] + "日", F("song", 28))
    text(d, 552, 620, "冲　" + hl["chong"] + " · 煞" + hl["sha"], F("song", 28))
    rule(d, 662)

    # 彭祖百忌
    text(d, 64, 676, "彭祖百忌", F("kai", 28))
    text(d, 210, 676, hl["pengzu_gan"] + "　" + hl["pengzu_zhi"], F("song", 26))
    rule(d, 722)

    # 时间与时辰
    sc, s0, s1 = shichen(hh)
    text(d, 64, 736, f"{hh:02d}:{mm:02d}", F("deng", 74))
    text(d, 340, 748, sc + "时 · " + f"{s0:02d}:00–{s1:02d}:00", F("kai", 38))
    text(d, 340, 798, "更新于 " + f"{hh:02d}:{mm:02d}" + "　下次刷新 " + data["next_update"], F("song", 24))
    rule(d, 826)

    # 天气
    text(d, 64, 838, str(wv["temp"]) + "°", F("deng", 72))
    text(d, 226, 848, wv["desc"], F("kai", 46))
    right(d, 1008, 856, data["city"] + " · 体感 " + str(wv["feel"]) + "°", F("song", 28))
    text(d, 64, 918,
         f"今日 {wv['hi']}° / {wv['lo']}°　　湿度 {wv['humidity']}%　　风 {wv['wind']} km/h　　降水 {wv['pop']}%",
         F("song", 26))
    col_x = [64, 392, 720]
    for i, fc in enumerate(wv["forecast"][:3]):
        x = col_x[i]
        text(d, x, 962, fc["label"] + "　" + fc["desc"], F("kai", 28))
        text(d, x, 998, f"{fc['hi']}° / {fc['lo']}°　降水 {fc['pop']}%", F("song", 24))
    rule(d, 1036)

    # 当月月历：阳历数字 + 下方农历小字（初一日显示月名，闰月加「闰」）
    text(d, 64, 1046, str(d_t.month) + " 月", F("kai", 28))
    if data.get("footer"):
        right(d, 1008, 1050, data["footer"], F("song", 22))
    col_w = 944 / 7
    for i, wd in enumerate("日一二三四五六"):
        center(d, 64 + col_w * (i + 0.5), 1086, wd, F("song", 24))
    first = (calendar.monthrange(d_t.year, d_t.month)[0] + 1) % 7
    days = calendar.monthrange(d_t.year, d_t.month)[1]
    rows = (first + days + 6) // 7
    # 5 行时用宽松行距，6 行的月份自动压缩字号与行距，保证不越出内框
    row_h = min(58.0, 290.0 / rows)
    fs_solar = max(22, int(row_h * 0.46))
    fs_lunar = max(15, int(row_h * 0.32))
    f_solar, f_lunar = F("song", fs_solar), F("song", fs_lunar)
    f_solar_hl = F("hei", fs_solar)
    lunar_y_off = fs_solar + 1
    first_day_mode = data.get("lunar_first_day", "month")
    cell_top = 1110
    for n in range(1, days + 1):
        pos = first + n - 1
        cx = 64 + col_w * (pos % 7 + 0.5)
        cy = cell_top + (pos // 7) * row_h
        _, lm, ld, is_leap = lunar_date(dt.date(d_t.year, d_t.month, n))
        if ld == 1 and first_day_mode == "month":
            # 中式台历惯例：初一标注农历月名，便于看出月份切换（闰月加「闰」）
            label = ("闰" if is_leap else "") + CN_MONTH[lm - 1] + "月"
        else:
            label = cn_day(ld)
        if n == d_t.day:
            d.rectangle((cx - col_w / 2 + 6, cy - 8,
                         cx + col_w / 2 - 6, cy + row_h - 6), fill=BLACK)
            center(d, cx, cy - 4, str(n), f_solar_hl, WHITE)
            center(d, cx, cy + lunar_y_off, label, f_lunar, WHITE)
        else:
            center(d, cx, cy - 4, str(n), f_solar)
            center(d, cx, cy + lunar_y_off, label, f_lunar)

    img.save(path, "PNG", optimize=True)
    return path


def build_data(d: dt.date, hh: int, mm: int, weather: dict, city: str,
               override: dict | None = None, footer: str | None = None,
               lunar_first_day: str = "month") -> dict:
    hl = huangli(d)
    if override:
        hl.update(override)
    return {
        "date": d, "time": (hh, mm), "city": city,
        "ganzhi_year": ganzhi_year(d.year),
        "huangli": hl,
        "next_term": next_term(d),
        "weather": weather_view(weather, d),
        "next_update": "00:00",
        "footer": footer or "",
        "lunar_first_day": lunar_first_day,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Kindle Voyage 中式黄历万年历生成端")
    ap.add_argument("--offline", action="store_true", help="使用内置样例天气（断网演示）")
    ap.add_argument("--date", help="指定日期 YYYY-MM-DD，默认今天")
    ap.add_argument("--time", help="指定时间 HH:MM，默认当前")
    ap.add_argument("--city", default="上海")
    ap.add_argument("--lat", type=float, default=31.2304)
    ap.add_argument("--lon", type=float, default=121.4737)
    ap.add_argument("--days", type=int, default=1,
                    help="批量生成从 --date 起 N 天图片到 output/calendar/YYYY-MM-DD.png")
    ap.add_argument("--out", help="输出 PNG 路径")
    ap.add_argument("--footer", default="", help="月历右上角附注，默认留空；需要时自行指定文字")
    ap.add_argument("--lunar-first-day", choices=["month", "day"], default="month",
                    help="月历里农历初一显示方式：month=显示月名（默认，中式台历惯例），day=显示「初一」")
    ap.add_argument("--calendar-json", help="注入权威历法数据的 JSON 文件，覆盖内置算法结果")
    ap.add_argument("--serve", type=int, help="顺带启动静态 HTTP 服务端口，供 Kindle 拉取")
    ap.add_argument("--selftest", action="store_true", help="校验农历/干支锚点后退出")
    args = ap.parse_args()

    if args.selftest:
        print("历法自检（对照香港天文台 2026 年公历农历对照表）:")
        selftest()
        return

    d = dt.date.fromisoformat(args.date) if args.date else dt.date.today()
    now = dt.datetime.now()
    if args.time:
        hh, mm = (int(x) for x in args.time.split(":"))
    else:
        hh, mm = now.hour, now.minute

    used_sample = args.offline
    if args.offline:
        weather = json.loads(json.dumps(SAMPLE_WEATHER))
    else:
        try:
            weather = fetch_weather(args.lat, args.lon)
        except Exception as exc:
            print(f"[WARN] 天气获取失败，回落样例数据: {exc}", file=sys.stderr)
            weather = json.loads(json.dumps(SAMPLE_WEATHER))
            used_sample = True
    if used_sample:
        print("[INFO] 当前为离线样例天气；正式使用时不加 --offline 即联网获取上海实时天气", file=sys.stderr)
    weather["daily"]["time"] = [(d + dt.timedelta(days=i)).isoformat() for i in range(4)]

    override = None
    if args.calendar_json:
        with open(args.calendar_json, "r", encoding="utf-8") as fh:
            override = json.load(fh)

    outdir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")
    os.makedirs(outdir, exist_ok=True)
    footer = args.footer

    if args.days > 1:
        caldir = os.path.join(outdir, "calendar")
        os.makedirs(caldir, exist_ok=True)
        for i in range(args.days):
            dd = d + dt.timedelta(days=i)
            w = json.loads(json.dumps(weather))
            w["daily"]["time"] = [(dd + dt.timedelta(days=k)).isoformat() for k in range(4)]
            render(build_data(dd, 0, 0, w, args.city, override, footer, args.lunar_first_day),
                   os.path.join(caldir, dd.isoformat() + ".png"))
        print(f"批量生成 {args.days} 张 -> {caldir}")
        print("设备端按 YYYY-MM-DD.png 选图 + RTC 零点唤醒即可自动翻页")

    data = build_data(d, hh, mm, weather, args.city, override, footer, args.lunar_first_day)
    out = args.out or os.path.join(outdir, f"huangli-{d:%Y%m%d}-{hh:02d}{mm:02d}.png")
    render(data, out)
    print("已生成:", out)
    # latest.png 是 Kindle 拉图用的固定路径；仅在默认输出时同步，测试图不污染它
    if not args.out:
        latest = os.path.join(outdir, "latest.png")
        render(data, latest)
        print("固定图:", latest)
    print("黄历:", data["huangli"]["lunar_text"], data["huangli"]["ganzhi_year"] + "年",
          data["huangli"]["ganzhi_month"] + "月", data["huangli"]["ganzhi_day"] + "日",
          "| 宜", " ".join(data["huangli"]["yi"][:4]), "| 忌", " ".join(data["huangli"]["ji"][:4]))

    if args.serve:
        os.chdir(outdir)
        # 仅供局域网内 Kindle 拉取，请勿映射到公网端口
        srv = http.server.ThreadingHTTPServer(("0.0.0.0", args.serve), http.server.SimpleHTTPRequestHandler)
        print(f"HTTP 服务: http://<本机局域网IP>:{args.serve}/latest.png")
        srv.serve_forever()


if __name__ == "__main__":
    main()
