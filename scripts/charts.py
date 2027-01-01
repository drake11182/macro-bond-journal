"""지표 추이 차트 → charts/YYYY-MM-DD-{market,macro}.png

각 칸: 추세선 + 기간 평균(점선) + 최신값이 기간 안에서 어느 위치인지(백분위).
수집에 실패했거나 데이터가 부족한 지표는 건너뜁니다.

python scripts/charts.py    # 저장된 data/market.csv 만으로 시장 차트 미리보기
"""
from __future__ import annotations

import datetime as dt
import math
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import requests
from matplotlib import font_manager

import market
from common import ROOT, now_kst
from macro import _transform

CHARTS = ROOT / "charts"
BLUE, ORANGE, INK, MUTED, GRID, SURFACE = "#2a78d6", "#eb6834", "#0b0b0b", "#52514e", "#e4e3df", "#fcfcfb"

for name in ("NanumGothic", "Noto Sans CJK KR", "Noto Sans CJK JP", "Malgun Gothic"):
    if any(f.name == name for f in font_manager.fontManager.ttflist):
        plt.rcParams["font.family"] = name
        break
plt.rcParams["axes.unicode_minus"] = False


def _points(series: dict[str, float], since: dt.date):
    pts = sorted((dt.date.fromisoformat(d), v) for d, v in series.items())
    return [p for p in pts if p[0] >= since]


def _draw(ax, title: str, lines: list[tuple[str, dict]], since: dt.date, fmt: str) -> None:
    ax.set_facecolor(SURFACE)
    notes = []
    for i, (label, series) in enumerate(lines):
        pts = _points(series, since)
        x, y = [p[0] for p in pts], [p[1] for p in pts]
        color = (BLUE, ORANGE)[i]
        ax.plot(x, y, color=color, lw=2, label=label)
        ax.plot(x[-1], y[-1], "o", ms=6, color=color, mec=SURFACE, mew=1.5)
        rank = sum(v <= y[-1] for v in y) / len(y) * 100
        notes.append(f"{label + ' ' if label else ''}{fmt.format(y[-1])} (하위 {rank:.0f}% 위치)")
        if len(lines) == 1:
            ax.axhline(sum(y) / len(y), color=MUTED, lw=1, ls="--")
    first = min(_points(s, since)[0][0] for _, s in lines)
    ax.set_title(f"{title}  ·  {first:%y.%m}부터\n" + "   ".join(notes), loc="left", fontsize=10, color=INK)
    ax.grid(axis="y", color=GRID, lw=0.8)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.tick_params(labelsize=8, colors=MUTED, length=0)
    loc = mdates.AutoDateLocator(maxticks=6)
    ax.xaxis.set_major_locator(loc)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%m/%d" if (pts[-1][0] - first).days < 200 else "%y.%m"))
    if len(lines) > 1:
        ax.legend(frameon=False, fontsize=8)


def _figure(panels, since: dt.date, path, heading: str) -> bool:
    ok = []
    for title, lines, fmt in panels:
        lines = [(l, s) for l, s in lines if len(_points(s, since)) >= 3]
        if lines:
            ok.append((title, lines, fmt))
    if not ok:
        return False
    rows = math.ceil(len(ok) / 2)
    fig, axes = plt.subplots(rows, 2, figsize=(11, 2.9 * rows + 0.6), squeeze=False,
                             facecolor=SURFACE, layout="constrained")
    for ax, (title, lines, fmt) in zip(axes.flat, ok):
        _draw(ax, title, lines, since, fmt)
    for ax in list(axes.flat)[len(ok):]:
        ax.set_visible(False)
    fig.suptitle(f"{heading}  (점선 = 기간 평균)", fontsize=12, color=INK)
    path.parent.mkdir(exist_ok=True)
    fig.savefig(path, dpi=110, facecolor=SURFACE)
    plt.close(fig)
    return True


def market_chart(data, today: dt.date, path) -> bool:
    s = lambda k: data.get(k, {})
    spread = {d: v * 100 for d, v in market.spread_series(data, "ktb10y", "ktb3y").items()}
    panels = [
        ("국고채 금리 (%)", [("3Y", s("ktb3y")), ("10Y", s("ktb10y"))], "{:.2f}"),
        ("국고 10Y-3Y (bp)", [("", spread)], "{:.1f}"),
        ("미국채 금리 (%)", [("2Y", s("ust2y")), ("10Y", s("ust10y"))], "{:.2f}"),
        ("원/달러", [("", s("usdkrw"))], "{:,.0f}"),
        ("KOSPI", [("", s("kospi"))], "{:,.0f}"),
        ("S&P 500", [("", s("spx"))], "{:,.0f}"),
        ("달러인덱스", [("", s("dxy"))], "{:.1f}"),
        ("WTI (달러)", [("", s("wti"))], "{:.1f}"),
    ]
    return _figure(panels, today - dt.timedelta(days=730), path, "시장 지표 추이 (최대 2년)")


def _ecos_monthly(stat: str, items: str, today: dt.date) -> dict[str, float]:
    key = os.environ.get("ECOS_API_KEY", "sample")
    n = 10 if key == "sample" else 1000
    try:
        url = (f"https://ecos.bok.or.kr/api/StatisticSearch/{key}/json/kr/1/{n}/{stat}/M/"
               f"{today.year - 7}01/{today:%Y%m}/{items}")
        rows = requests.get(url, timeout=30).json()["StatisticSearch"]["row"]
        return {f"{r['TIME'][:4]}-{r['TIME'][4:]}-01": float(r["DATA_VALUE"]) for r in rows}
    except Exception as e:
        print(f"[charts] ECOS {stat} 수집 실패: {type(e).__name__}")   # URL에 키가 있어 내용은 찍지 않음
        return {}


def macro_chart(today: dt.date, path) -> bool:
    start = today.replace(year=today.year - 7, day=1)

    def us(sid, how="level"):
        try:
            return dict(_transform(market._fred(sid, start), how))
        except Exception as e:
            print(f"[charts] FRED {sid} 수집 실패: {e}")
            return {}

    def kr(stat, items, how="level"):
        return dict(_transform(_ecos_monthly(stat, items, today), how))

    panels = [
        ("한국 소비자물가 (전년비 %)", [("", kr("901Y009", "0", "yoy"))], "{:.1f}"),
        ("미국 CPI (전년비 %)", [("헤드라인", us("CPIAUCSL", "yoy")), ("근원", us("CPILFESL", "yoy"))], "{:.1f}"),
        ("한국 수출 (전년비 %)", [("", kr("901Y118", "T002", "yoy"))], "{:.1f}"),
        ("미국 산업생산 (전년비 %)", [("", us("INDPRO", "yoy"))], "{:.1f}"),
        ("한국 실업률 (계절조정 %)", [("", kr("901Y027", "I61BC/I28A"))], "{:.1f}"),
        ("미국 실업률 (%)", [("", us("UNRATE"))], "{:.1f}"),
        ("미국 비농업고용 증감 (천명)", [("", us("PAYEMS", "diff"))], "{:,.0f}"),
        ("미국 소매판매 (전년비 %)", [("", us("RSAFS", "yoy"))], "{:.1f}"),
    ]
    return _figure(panels, today.replace(year=today.year - 5, day=1), path, "실물 지표 추이 (최대 5년)")


def build(today: dt.date) -> list[str]:
    """차트를 만들고, 일기에 넣을 마크다운을 돌려준다. 실패해도 일기는 계속 만든다."""
    md = []
    for kind, label in (("market", "시장 지표 추이"), ("macro", "실물 지표 추이")):
        path = CHARTS / f"{today.isoformat()}-{kind}.png"
        try:
            if kind == "market":
                data = market.load()
                for k, v in market.fetch(days=750).items():
                    data.setdefault(k, {}).update(v)
                made = market_chart(data, today, path)
            else:
                made = macro_chart(today, path)
        except Exception as e:
            print(f"[charts] {label} 생성 실패: {e}")
            made = False
        if made:
            md += [f"![{label}](../../../charts/{path.name})", ""]
    return md


if __name__ == "__main__":
    today = now_kst().date()
    market_chart(market.load(), today, CHARTS / "preview-market.png")
