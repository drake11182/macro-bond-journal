"""실물 매크로 지표 (성장·물가·고용·대외·심리).

- 한국: 한국은행 ECOS '100대 통계지표' (최신값). config.yaml 의 macro_kr 키워드로 고릅니다.
- 미국: FRED (API 키 불필요)
수집에 실패한 지표는 표에 '수집 실패'로 남기고 일기 생성은 계속합니다.
"""
from __future__ import annotations

import datetime as dt
import os

import requests

from common import config, now_kst
from market import _fred


def korea() -> list[dict]:
    key = os.environ.get("ECOS_API_KEY", "sample")
    n = 10 if key == "sample" else 101
    try:
        url = f"https://ecos.bok.or.kr/api/KeyStatisticList/{key}/json/kr/1/{n}"
        rows = requests.get(url, timeout=30).json()["KeyStatisticList"]["row"]
    except Exception as e:
        print(f"[macro] 한국 지표 수집 실패: {type(e).__name__}")   # URL에 키가 있어 내용은 찍지 않음
        return []
    out = []
    for word in config().get("macro_kr", []):
        for r in rows:
            name = r.get("KEYSTAT_NAME", "")
            if word in name and all(o["name"] != name for o in out):
                out.append({"name": name, "value": r.get("DATA_VALUE", ""),
                            "unit": r.get("UNIT_NAME", ""), "period": r.get("CYCLE", "")})
    return out


def _transform(series: dict[str, float], how: str) -> list[tuple[str, float]]:
    keys = sorted(series)
    out = []
    for i, d in enumerate(keys):
        if how == "yoy":
            base = f"{int(d[:4]) - 1}{d[4:]}"
            if base in series:
                out.append((d, (series[d] / series[base] - 1) * 100))
        elif how == "diff":
            if i:
                out.append((d, series[d] - series[keys[i - 1]]))
        else:
            out.append((d, series[d]))
    return out


def us() -> list[dict]:
    start = now_kst().date() - dt.timedelta(days=800)
    out = []
    for m in config().get("macro_us", []):
        row = {"name": m["name"], "value": "수집 실패", "prev": "-", "period": "-"}
        try:
            vals = _transform(_fred(m["id"], start), m.get("how", "level"))
            if vals:
                fmt = lambda v: f"{v:,.1f}{m.get('unit', '')}"
                row.update(value=fmt(vals[-1][1]), period=vals[-1][0][:7])
                if len(vals) > 1:
                    row["prev"] = fmt(vals[-2][1])
        except Exception as e:
            print(f"[macro] {m['name']} 수집 실패: {e}")
        out.append(row)
    return out


def tables(kr: list[dict], us_rows: list[dict]) -> str:
    md = ["### 한국 실물경제", "| 지표 | 최신값 | 단위 | 기준 |", "|---|---:|:---:|:---:|"]
    md += [f"| {r['name']} | {r['value']} | {r['unit']} | {r['period']} |" for r in kr] or ["| 수집 실패 | - | - | - |"]
    md += ["", "### 미국 실물경제", "| 지표 | 최신값 | 직전 | 기준월 |", "|---|---:|---:|:---:|"]
    md += [f"| {r['name']} | {r['value']} | {r['prev']} | {r['period']} |" for r in us_rows]
    return "\n".join(md)


def snapshot_text(kr: list[dict], us_rows: list[dict]) -> str:
    out = [f"한국 {r['name']}: {r['value']}{r['unit']} ({r['period']})" for r in kr]
    out += [f"미국 {r['name']}: {r['value']} (직전 {r['prev']}, {r['period']})" for r in us_rows
            if r["value"] != "수집 실패"]
    return "\n".join(out)
