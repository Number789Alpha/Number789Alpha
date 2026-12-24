#!/usr/bin/env python3
"""Render animated, font-embedded SVG profile cards into cards/.

Features:
- Subsets Instrument Serif and Hanken Grotesk with fontTools.subset (pyftsubset)
  and embeds them as base64 WOFF data URIs for <img> compatibility.
- Uses only <img>-safe SVG features: inline <style> CSS @keyframes and SMIL <animate>.
- Staggers animation delays top-to-bottom across the profile page.
- Disables all animations under @media (prefers-reduced-motion: reduce).
- Supports STATIC=1 environment variable to render the final frame for screenshots.
"""

from __future__ import annotations

import base64
import html
import io
import json
import os
import textwrap
from datetime import datetime
from pathlib import Path

from fontTools.subset import Subsetter, Options, load_font, save_font

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config" / "profile.json"
DATA_PATH = ROOT / "data" / "github_stats.json"
ASSETS_DIR = ROOT / "assets"
FONTS_DIR = ASSETS_DIR / "fonts"
CARDS_DIR = ROOT / "cards"

STATIC = os.environ.get("STATIC", "0") == "1"

# Cache loaded TTFont objects to keep generation fast
_FONT_PATHS = {
    "InstrumentSerif": FONTS_DIR / "InstrumentSerif-Regular.ttf",
    "InstrumentSerifItalic": FONTS_DIR / "InstrumentSerif-Italic.ttf",
    "HankenGrotesk": FONTS_DIR / "HankenGrotesk.ttf",
}


def esc(text: str) -> str:
    return html.escape(str(text), quote=True)


def subset_font_woff_b64(font_key: str, text: str) -> str:
    """Subset a TTF font to the exact characters in `text` and return base64 WOFF."""
    font_path = _FONT_PATHS[font_key]
    unique_chars = "".join(sorted(set(text + " 0123456789.,:-+/%()")))
    options = Options()
    options.flavor = "woff"
    options.layout_features = ["*"]
    options.name_IDs = ["*"]
    font = load_font(str(font_path), options)
    subsetter = Subsetter(options)
    subsetter.populate(text=unique_chars)
    subsetter.subset(font)
    buf = io.BytesIO()
    save_font(font, buf, options)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def load_avatar_b64() -> str | None:
    avatar_path = ASSETS_DIR / "avatar.jpg"
    if not avatar_path.exists():
        return None
    b64 = base64.b64encode(avatar_path.read_bytes()).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"


def build_font_css(serif_text: str, body_text: str, italic_text: str = "") -> str:
    serif_b64 = subset_font_woff_b64("InstrumentSerif", serif_text)
    body_b64 = subset_font_woff_b64("HankenGrotesk", body_text)
    css = [
        f"@font-face {{ font-family: 'Instrument Serif'; font-style: normal; font-weight: 400; src: url('data:font/woff;base64,{serif_b64}') format('woff'); }}",
        f"@font-face {{ font-family: 'Hanken Grotesk'; font-style: normal; font-weight: 100 900; src: url('data:font/woff;base64,{body_b64}') format('woff'); }}",
    ]
    if italic_text:
        italic_b64 = subset_font_woff_b64("InstrumentSerifItalic", italic_text)
        css.append(
            f"@font-face {{ font-family: 'Instrument Serif'; font-style: italic; font-weight: 400; src: url('data:font/woff;base64,{italic_b64}') format('woff'); }}"
        )
    return "\n    ".join(css)


def base_anim_css() -> str:
    if STATIC:
        return """
    .fade-up, .fade-in, .bar-grow, .line-draw { opacity: 1; transform: none; }
    """
    return """
    @keyframes fadeUp {
      from { opacity: 0; transform: translateY(10px); }
      to { opacity: 1; transform: translateY(0); }
    }
    @keyframes fadeIn {
      from { opacity: 0; }
      to { opacity: 1; }
    }
    @keyframes drawLine {
      from { stroke-dashoffset: 1000; }
      to { stroke-dashoffset: 0; }
    }
    @keyframes pulseDot {
      0%, 100% { opacity: 1; }
      50% { opacity: 0.45; }
    }
    .fade-up {
      opacity: 0;
      animation: fadeUp 0.55s cubic-bezier(0.22, 1, 0.36, 1) forwards;
    }
    .fade-in {
      opacity: 0;
      animation: fadeIn 0.5s ease-out forwards;
    }
    .line-draw {
      stroke-dasharray: 1000;
      stroke-dashoffset: 1000;
      animation: drawLine 0.9s cubic-bezier(0.22, 1, 0.36, 1) forwards;
    }
    .pulse {
      animation: pulseDot 2.4s ease-in-out infinite;
    }
    @media (prefers-reduced-motion: reduce) {
      .fade-up, .fade-in, .line-draw, .pulse {
        animation: none !important;
        opacity: 1 !important;
        transform: none !important;
        stroke-dashoffset: 0 !important;
      }
    }
    """


def anim_attr(delay: float, cls: str = "fade-up") -> str:
    if STATIC:
        return f'class="{cls}"'
    return f'class="{cls}" style="animation-delay: {delay:.2f}s;"'


def wrap_svg(width: int, height: int, font_css: str, body: str, extra_css: str = "") -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img">
  <defs>
    <linearGradient id="bgGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#0B0F19"/>
      <stop offset="100%" stop-color="#151B2B"/>
    </linearGradient>
    <linearGradient id="accentGrad" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#EF4444"/>
      <stop offset="100%" stop-color="#F87171"/>
    </linearGradient>
    <linearGradient id="accentVert" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#EF4444"/>
      <stop offset="100%" stop-color="#991B1B"/>
    </linearGradient>
  </defs>
  <style>
    {font_css}
    {base_anim_css()}
    {extra_css}
    .serif {{ font-family: 'Instrument Serif', Georgia, serif; }}
    .sans {{ font-family: 'Hanken Grotesk', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; }}
  </style>
  {body}
</svg>
"""


def render_hero(cfg: dict) -> str:
    w, h = 900, 250
    name = cfg["name"]
    username = cfg["username"]
    tagline = "Final-Year B.Tech Student (Data Science) · Bennett University · Turning raw data into intelligence."
    pills = ["Data Science", "Data Analytics", "Data Engineering", "Software Development"]
    badge_text = f"@{username}"

    serif_chars = name
    italic_chars = badge_text
    body_chars = tagline + "".join(pills) + "PORTFOLIO PROFILE"
    font_css = build_font_css(serif_chars, body_chars, italic_chars)

    avatar_uri = load_avatar_b64()
    portrait_svg = ""
    text_x = 44
    if avatar_uri:
        text_x = 204
        ring_anim = (
            ""
            if STATIC
            else '<animateTransform attributeName="transform" type="rotate" from="0 108 125" to="360 108 125" dur="28s" repeatCount="indefinite"/>'
        )
        portrait_svg = f"""
  <g {anim_attr(0.05, "fade-in")}>
    <clipPath id="avatarClip"><circle cx="108" cy="125" r="56"/></clipPath>
    <circle cx="108" cy="125" r="64" fill="none" stroke="#252F47" stroke-width="1.2"/>
    <circle cx="108" cy="125" r="64" fill="none" stroke="#EF4444" stroke-width="1.8" stroke-dasharray="90 220" stroke-linecap="round">
      {ring_anim}
    </circle>
    <image href="{avatar_uri}" x="52" y="69" width="112" height="112" clip-path="url(#avatarClip)" preserveAspectRatio="xMidYMid slice"/>
    <circle cx="108" cy="125" r="56" fill="none" stroke="#EF4444" stroke-opacity="0.45" stroke-width="1.5"/>
  </g>"""

    pill_svg = []
    px = text_x
    for idx, label in enumerate(pills):
        pw = len(label) * 7.6 + 24
        delay = 0.28 + idx * 0.06
        pill_svg.append(
            f'<g {anim_attr(delay)}>'
            f'<rect x="{px:.1f}" y="172" width="{pw:.1f}" height="28" rx="14" fill="#1C2438" stroke="#2A3654" stroke-width="1"/>'
            f'<text x="{px + pw / 2:.1f}" y="190" text-anchor="middle" class="sans" font-size="11.5" font-weight="500" fill="#E2E8F0">{esc(label)}</text>'
            f"</g>"
        )
        px += pw + 10

    # Subtle background grid dots
    dots = []
    for gx in range(660, 880, 22):
        for gy in range(28, 225, 22):
            dots.append(f'<circle cx="{gx}" cy="{gy}" r="1" fill="#252F47"/>')

    body = f"""
  <rect x="0.5" y="0.5" width="{w-1}" height="{h-1}" rx="16" fill="url(#bgGrad)" stroke="#252F47"/>
  {"".join(dots)}
  <path d="M 24 18 L 24 12 L 42 12 M 876 232 L 876 238 L 858 238" fill="none" stroke="#EF4444" stroke-width="1.8" stroke-linecap="round"/>
  <line x1="{text_x}" y1="42" x2="{text_x + 44}" y2="42" stroke="#EF4444" stroke-width="2" class="line-draw" style="animation-delay:0.05s;"/>
  {portrait_svg}
  <g {anim_attr(0.08)}>
    <text x="{text_x + 56}" y="46" class="sans" font-size="11" font-weight="600" letter-spacing="2.2" fill="#EF4444">PORTFOLIO PROFILE</text>
  </g>
  <g {anim_attr(0.14)}>
    <text x="{text_x}" y="102" class="serif" font-size="50" fill="#FFFFFF">{esc(name)}</text>
    <text x="{text_x + 286}" y="102" class="serif" font-style="italic" font-size="24" fill="#EF4444">{esc(badge_text)}</text>
  </g>
  <g {anim_attr(0.22)}>
    <text x="{text_x}" y="140" class="sans" font-size="15" font-weight="400" fill="#A0A8B8">{esc(tagline)}</text>
  </g>
  {"".join(pill_svg)}
"""
    return wrap_svg(w, h, font_css, body)


def render_tile(index: str, title: str, subtitle: str, icon_path: str, delay: float) -> str:
    w, h = 290, 134
    font_css = build_font_css(title, index + subtitle + "↗")
    arrow_anim = (
        ""
        if STATIC
        else f'<animateTransform attributeName="transform" type="translate" values="0 0; 2 -2; 0 0" dur="3s" begin="{delay + 0.5:.2f}s" repeatCount="indefinite"/>'
    )
    body = f"""
  <rect x="0.5" y="0.5" width="{w-1}" height="{h-1}" rx="14" fill="url(#bgGrad)" stroke="#252F47"/>
  <line x1="20" y1="1" x2="110" y2="1" stroke="#EF4444" stroke-width="2.5" class="line-draw" style="animation-delay:{delay:.2f}s;"/>
  <g {anim_attr(delay)}>
    <text x="22" y="34" class="sans" font-size="11" font-weight="600" letter-spacing="1.8" fill="#EF4444">{esc(index)}</text>
    <g transform="translate(242, 20)" fill="none" stroke="#A0A8B8" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
      {icon_path}
    </g>
    <text x="22" y="78" class="serif" font-size="30" fill="#FFFFFF">{esc(title)}</text>
    <text x="22" y="106" class="sans" font-size="13" font-weight="500" fill="#A0A8B8">{esc(subtitle)}</text>
    <text x="256" y="108" class="sans" font-size="16" font-weight="600" fill="#EF4444">↗{arrow_anim}</text>
  </g>
"""
    return wrap_svg(w, h, font_css, body)


def render_contributions_chart(stats: dict) -> str:
    w, h = 900, 300
    c = stats["contributions"]
    monthly = c.get("monthly", [])[-12:]
    if not monthly:
        monthly = [{"label": m, "count": 0} for m in ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"]]

    max_val = max((m["count"] for m in monthly), default=1) or 1
    kpis = [
        ("CURRENT STREAK", f"{c['current_streak']}d"),
        ("LONGEST STREAK", f"{c['longest_streak']}d"),
        ("ACTIVE DAYS", f"{c['active_days']}"),
        ("BUSIEST DAY", f"{c['busiest_day']['count']} · {c['busiest_day']['label']}"),
    ]
    title = "Monthly Contributions"
    subtitle = f"{c['total']} contributions across the last 12 months"
    all_body = subtitle + "".join(k + v for k, v in kpis) + "".join(m["label"] + str(m["count"]) for m in monthly)
    font_css = build_font_css(title, all_body)

    kpi_svg = []
    kx = 28
    for idx, (label, val) in enumerate(kpis):
        kw = 196 if idx < 3 else 224
        kpi_svg.append(
            f'<g {anim_attr(0.95 + idx * 0.06)}>'
            f'<rect x="{kx}" y="72" width="{kw}" height="56" rx="10" fill="#0B0F19" stroke="#252F47"/>'
            f'<text x="{kx + 14}" y="92" class="sans" font-size="10" font-weight="600" letter-spacing="1.4" fill="#A0A8B8">{esc(label)}</text>'
            f'<text x="{kx + 14}" y="116" class="sans" font-size="18" font-weight="700" fill="#EF4444">{esc(val)}</text>'
            f"</g>"
        )
        kx += kw + 12

    chart_top = 152
    chart_bottom = 258
    chart_h = chart_bottom - chart_top
    bar_w = 42
    gap = (844 - len(monthly) * bar_w) / max(len(monthly) - 1, 1)

    bars_svg = [f'<line x1="28" y1="{chart_bottom}" x2="872" y2="{chart_bottom}" stroke="#252F47" stroke-width="1"/>']
    for idx, m in enumerate(monthly):
        bx = 28 + idx * (bar_w + gap)
        count = m["count"]
        bh = max(4, round((count / max_val) * chart_h)) if count > 0 else 3
        by = chart_bottom - bh
        fill = "url(#accentVert)" if count > 0 else "#1C2438"
        delay = 1.05 + idx * 0.04

        if STATIC:
            anim_rect = f'<rect x="{bx:.1f}" y="{by}" width="{bar_w}" height="{bh}" rx="6" fill="{fill}"/>'
        else:
            anim_rect = (
                f'<rect x="{bx:.1f}" y="{chart_bottom}" width="{bar_w}" height="0" rx="6" fill="{fill}">'
                f'<animate attributeName="y" from="{chart_bottom}" to="{by}" dur="0.55s" begin="{delay:.2f}s" fill="freeze"/>'
                f'<animate attributeName="height" from="0" to="{bh}" dur="0.55s" begin="{delay:.2f}s" fill="freeze"/>'
                f"</rect>"
            )

        val_txt = (
            f'<text x="{bx + bar_w / 2:.1f}" y="{by - 6}" text-anchor="middle" font-size="11" font-weight="600" fill="#FFFFFF" class="sans fade-in" style="animation-delay: {delay + 0.15:.2f}s;">{count}</text>'
            if count > 0 and not STATIC
            else (
                f'<text x="{bx + bar_w / 2:.1f}" y="{by - 6}" text-anchor="middle" class="sans" font-size="11" font-weight="600" fill="#FFFFFF">{count}</text>'
                if count > 0
                else ""
            )
        )
        lbl_txt = f'<text x="{bx + bar_w / 2:.1f}" y="278" text-anchor="middle" class="sans" font-size="11" fill="#A0A8B8">{esc(m["label"])}</text>'
        bars_svg.append(anim_rect + val_txt + lbl_txt)

    body = f"""
  <rect x="0.5" y="0.5" width="{w-1}" height="{h-1}" rx="16" fill="url(#bgGrad)" stroke="#252F47"/>
  <g {anim_attr(0.90)}>
    <text x="28" y="42" class="serif" font-size="30" fill="#FFFFFF">{esc(title)}</text>
    <text x="872" y="40" text-anchor="end" class="sans" font-size="12.5" fill="#A0A8B8">{esc(subtitle)}</text>
  </g>
  {"".join(kpi_svg)}
  {"".join(bars_svg)}
"""
    return wrap_svg(w, h, font_css, body)


def render_project_card(proj: dict, repo_data: dict | None, idx: int) -> str:
    w, h = 440, 248
    delay = 1.50 + idx * 0.10
    title = proj["title"]
    subtitle = proj["subtitle"]
    category = proj["category"]
    desc_lines = textwrap.wrap(proj["description"], width=56)[:2]
    highlights = proj["highlights"][:3]
    tech = proj["tech"][:5]
    stars = repo_data.get("stars", 0) if repo_data else 0
    status = proj.get("status", "Verified")

    all_body = (
        subtitle
        + category
        + "".join(desc_lines)
        + "".join(highlights)
        + "".join(tech)
        + f"★ {stars} {status} ↗"
    )
    font_css = build_font_css(title, all_body)

    status_color = "#22C55E" if status == "Live" else "#EF4444"
    desc_svg = "".join(
        f'<text x="24" y="{108 + i * 18}" class="sans" font-size="12.5" fill="#A0A8B8">{esc(line)}</text>'
        for i, line in enumerate(desc_lines)
    )
    hl_svg = "".join(
        f'<circle cx="28" cy="{152 + i * 17}" r="2" fill="#EF4444"/>'
        f'<text x="38" y="{156 + i * 17}" class="sans" font-size="11.5" fill="#CBD5E1">{esc(hl)}</text>'
        for i, hl in enumerate(highlights)
    )

    tech_svg = []
    tx = 24
    for t in tech:
        tw = len(t) * 6.8 + 18
        if tx + tw > 416:
            break
        tech_svg.append(
            f'<rect x="{tx:.1f}" y="206" width="{tw:.1f}" height="22" rx="6" fill="#0B0F19" stroke="#252F47"/>'
            f'<text x="{tx + tw / 2:.1f}" y="221" text-anchor="middle" class="sans" font-size="10.5" font-weight="500" fill="#E2E8F0">{esc(t)}</text>'
        )
        tx += tw + 7

    body = f"""
  <rect x="0.5" y="0.5" width="{w-1}" height="{h-1}" rx="14" fill="url(#bgGrad)" stroke="#252F47"/>
  <line x1="24" y1="1" x2="124" y2="1" stroke="#EF4444" stroke-width="2" class="line-draw" style="animation-delay:{delay:.2f}s;"/>
  <g {anim_attr(delay)}>
    <text x="24" y="28" class="sans" font-size="10.5" font-weight="600" letter-spacing="1.2" fill="#EF4444">{esc(category.upper())}</text>
    <circle cx="348" cy="24" r="3.5" fill="{status_color}" class="pulse"/>
    <text x="357" y="28" class="sans" font-size="11" font-weight="600" fill="{status_color}">{esc(status)}</text>
    <text x="416" y="28" text-anchor="end" class="sans" font-size="11" font-weight="600" fill="#A0A8B8">★ {stars}</text>
    <text x="24" y="64" class="serif" font-size="28" fill="#FFFFFF">{esc(title)}</text>
    <text x="24" y="84" class="sans" font-size="12.5" font-weight="600" fill="#E2E8F0">{esc(subtitle)}</text>
    {desc_svg}
    {hl_svg}
    {"".join(tech_svg)}
  </g>
"""
    return wrap_svg(w, h, font_css, body)


def render_contribution_graph(stats: dict) -> str:
    w, h = 900, 212
    days = stats["contributions"].get("days", [])
    total = stats["contributions"].get("total", 0)
    title = "Contribution Graph"
    subtitle = f"{total} contributions in the last 12 months"

    # Pad leading days so column 0 starts on Sunday (weekday 6 in Python where Mon=0..Sun=6 -> (wd+1)%7)
    grid_days: list[dict | None] = []
    if days:
        first_dt = datetime.strptime(days[0]["date"], "%Y-%m-%d").date()
        lead = (first_dt.weekday() + 1) % 7
        grid_days.extend([None] * lead)
        grid_days.extend(days)
    weeks = [grid_days[i : i + 7] for i in range(0, len(grid_days), 7)][-53:]

    level_colors = {
        0: ("#151B2B", "#1E273D"),
        1: ("#4C1419", "#631B22"),
        2: ("#8C1D24", "#A6232B"),
        3: ("#C82832", "#DC2626"),
        4: ("#EF4444", "#F87171"),
    }

    cell = 12
    step = 15.6
    start_x = 42
    start_y = 74

    month_labels = []
    seen_months = set()
    cells_svg = []

    for w_idx, week in enumerate(weeks):
        x = start_x + w_idx * step
        delay = 2.15 + w_idx * 0.012
        for d_idx, day in enumerate(week):
            if day is None:
                continue
            y = start_y + d_idx * step
            fill, stroke = level_colors.get(day["level"], level_colors[0])
            cells_svg.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell}" height="{cell}" rx="2.5" fill="{fill}" stroke="{stroke}" stroke-width="0.6" {anim_attr(delay, "fade-in")}/>'
            )
            ym = day["date"][:7]
            if d_idx == 0 and ym not in seen_months:
                seen_months.add(ym)
                mlabel = datetime.strptime(day["date"], "%Y-%m-%d").strftime("%b")
                month_labels.append(
                    f'<text x="{x:.1f}" y="62" class="sans" font-size="10.5" fill="#A0A8B8">{mlabel}</text>'
                )

    day_labels = [(1, "Mon"), (3, "Wed"), (5, "Fri")]
    day_lbl_svg = "".join(
        f'<text x="16" y="{start_y + row * step + 10:.1f}" class="sans" font-size="10" fill="#6B7489">{lbl}</text>'
        for row, lbl in day_labels
    )

    legend_svg = ['<text x="748" y="192" class="sans" font-size="10.5" fill="#6B7489">Less</text>']
    for lvl in range(5):
        lx = 778 + lvl * 16
        fill, stroke = level_colors[lvl]
        legend_svg.append(
            f'<rect x="{lx}" y="182" width="11" height="11" rx="2.5" fill="{fill}" stroke="{stroke}" stroke-width="0.6"/>'
        )
    legend_svg.append('<text x="862" y="192" class="sans" font-size="10.5" fill="#6B7489">More</text>')

    font_css = build_font_css(title, subtitle + "JanFebMarAprMayJunJulAugSepOctNovDecMonWedFriLessMore")
    body = f"""
  <rect x="0.5" y="0.5" width="{w-1}" height="{h-1}" rx="16" fill="url(#bgGrad)" stroke="#252F47"/>
  <g {anim_attr(2.10)}>
    <text x="28" y="38" class="serif" font-size="28" fill="#FFFFFF">{esc(title)}</text>
    <text x="872" y="36" text-anchor="end" class="sans" font-size="12.5" fill="#A0A8B8">{esc(subtitle)}</text>
  </g>
  {"".join(month_labels)}
  {day_lbl_svg}
  {"".join(cells_svg)}
  {"".join(legend_svg)}
"""
    return wrap_svg(w, h, font_css, body)


def render_stats_card(stats: dict) -> str:
    w, h = 900, 196
    p = stats["profile"]
    langs = stats.get("languages", [])[:4]
    title = "GitHub Statistics & Languages"
    kpis = [
        ("PUBLIC REPOS", str(p["public_repos"])),
        ("TOTAL STARS", str(p["total_stars"])),
        ("FOLLOWERS", str(p["followers"])),
        ("TOTAL FORKS", str(p["total_forks"])),
    ]
    all_body = "".join(k + v for k, v in kpis) + "".join(f"{l['name']} {l['pct']}%" for l in langs)
    font_css = build_font_css(title, all_body)

    kpi_svg = []
    kx = 28
    for idx, (label, val) in enumerate(kpis):
        kpi_svg.append(
            f'<g {anim_attr(2.75 + idx * 0.05)}>'
            f'<rect x="{kx}" y="58" width="202" height="54" rx="10" fill="#0B0F19" stroke="#252F47"/>'
            f'<text x="{kx + 14}" y="78" class="sans" font-size="10" font-weight="600" letter-spacing="1.4" fill="#A0A8B8">{esc(label)}</text>'
            f'<text x="{kx + 14}" y="101" class="sans" font-size="19" font-weight="700" fill="#FFFFFF">{esc(val)}</text>'
            f"</g>"
        )
        kx += 214

    lang_colors = ["#EF4444", "#38BDF8", "#A78BFA", "#34D399"]
    bar_x = 28
    total_bar_w = 844
    bar_svg = []
    legend_svg = []
    lx = 28
    for idx, lang in enumerate(langs):
        seg_w = max(8.0, (lang["pct"] / 100.0) * total_bar_w)
        col = lang_colors[idx % len(lang_colors)]
        bar_svg.append(
            f'<rect x="{bar_x:.1f}" y="132" width="{seg_w:.1f}" height="10" rx="3" fill="{col}" {anim_attr(2.95 + idx * 0.05, "fade-in")}/>'
        )
        bar_x += seg_w + 2
        legend_svg.append(
            f'<g {anim_attr(3.0 + idx * 0.05, "fade-in")}>'
            f'<circle cx="{lx + 5}" cy="166" r="4.5" fill="{col}"/>'
            f'<text x="{lx + 16}" y="170" class="sans" font-size="12" fill="#E2E8F0">{esc(lang["name"])} <tspan fill="#A0A8B8">({lang["pct"]}%)</tspan></text>'
            f"</g>"
        )
        lx += 205

    body = f"""
  <rect x="0.5" y="0.5" width="{w-1}" height="{h-1}" rx="16" fill="url(#bgGrad)" stroke="#252F47"/>
  <g {anim_attr(2.70)}>
    <text x="28" y="38" class="serif" font-size="28" fill="#FFFFFF">{esc(title)}</text>
  </g>
  {"".join(kpi_svg)}
  {"".join(bar_svg)}
  {"".join(legend_svg)}
"""
    return wrap_svg(w, h, font_css, body)


def main() -> int:
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    stats = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    CARDS_DIR.mkdir(parents=True, exist_ok=True)

    outputs: dict[str, str] = {}
    outputs["hero.svg"] = render_hero(cfg)

    # Three linked tiles
    outputs["tile-portfolio.svg"] = render_tile(
        "01",
        "Portfolio",
        cfg["portfolio"]["status"],
        '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
        0.45,
    )
    outputs["tile-linkedin.svg"] = render_tile(
        "02",
        "LinkedIn",
        "Professional Profile",
        '<rect x="3" y="3" width="18" height="18" rx="4"/><path d="M8 11v5M8 8v.01M12 16v-5c0-1.5 2.5-1.5 2.5 0v5"/>',
        0.60,
    )
    outputs["tile-resume.svg"] = render_tile(
        "03",
        "Resume",
        "Curriculum Vitae (PDF)",
        '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="8" y1="13" x2="16" y2="13"/><line x1="8" y1="17" x2="13" y2="17"/>',
        0.75,
    )

    outputs["contributions-chart.svg"] = render_contributions_chart(stats)

    repos_map = stats.get("repos", {})
    for idx, proj in enumerate(cfg["featured_projects"]):
        outputs[f"project-{proj['slug']}.svg"] = render_project_card(
            proj, repos_map.get(proj["repo"]), idx
        )

    outputs["contribution-graph.svg"] = render_contribution_graph(stats)
    outputs["stats.svg"] = render_stats_card(stats)

    for filename, svg_content in outputs.items():
        (CARDS_DIR / filename).write_text(svg_content, encoding="utf-8")

    mode = "STATIC=1" if STATIC else "animated"
    print(f"Generated {len(outputs)} SVG cards in cards/ ({mode} mode).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
