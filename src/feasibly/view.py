"""Draw a plan as one self-contained HTML page: no scripts to load, light and dark, printable."""

from __future__ import annotations

import math
from html import escape as h

from .engine import _open, _read_plan
from .spec import day_of, nice, parse_time, show_time

LIGHT = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
DARK = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"]

CSS = """
:root{color-scheme:light;--bg:#fff;--ink:#191919;--soft:#666;--line:#e4e4e4;--tint:#f6f6f6;--rest:#9a9a9a;%s}
@media (prefers-color-scheme:dark){:root{color-scheme:dark;--bg:#191919;--ink:#efefef;--soft:#9c9c9c;--line:#333;--tint:#222;--rest:#777;%s}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:1100px;margin:0 auto;padding:32px 20px 56px}h1{font-size:24px;line-height:1.25;margin:0 0 4px}
h2{font-size:15px;margin:28px 0 8px}p{margin:0 0 6px;color:var(--soft);max-width:70ch}.wrap{overflow-x:auto}
table{border-collapse:separate;border-spacing:0;font-size:14px;font-variant-numeric:tabular-nums}
th{font-weight:500;color:var(--soft);text-align:left;padding:6px 10px;white-space:nowrap}
td{padding:4px 10px;border-top:1px solid var(--line);white-space:nowrap;vertical-align:top}
.grid td{padding:3px;min-width:84px}.grid td:first-child{padding:8px 12px 8px 0;font-weight:500}
.chip{display:block;border-left:4px solid var(--c);background:color-mix(in srgb,var(--c) 14%%,var(--bg));border-radius:4px;padding:3px 8px;margin:1px 0;font-size:13px}
.chip small{color:var(--soft);display:block;font-size:12px}.num{text-align:right}
.cols{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:20px}
.card{border-top:3px solid var(--c);padding-top:8px}.card b{display:block}.card ul{margin:6px 0 0;padding:0;list-style:none}
.card li{padding:3px 0;border-top:1px solid var(--line)}.key{display:inline-block;width:10px;height:10px;border-radius:3px;background:var(--c);margin-right:6px}
svg{display:block;max-width:100%%;height:auto}svg text{fill:var(--ink);font:12px system-ui,sans-serif}svg .soft{fill:var(--soft)}
svg .halo{paint-order:stroke;stroke:var(--bg);stroke-width:4px;stroke-linejoin:round}
.bar{height:10px;border-radius:0 4px 4px 0;background:var(--s1)}.track{background:var(--tint);width:260px}
.bad{color:var(--ink);border-left:4px solid #d03b3b;padding-left:10px;margin:12px 0}
""" % (";".join(f"--s{i + 1}:{c}" for i, c in enumerate(LIGHT)), ";".join(f"--s{i + 1}:{c}" for i, c in enumerate(DARK)))


def _c(i: int) -> str:
    # Nine or more of anything shares a neutral colour; the text label still tells them apart.
    return f"--c:var(--s{i + 1})" if i < 8 else "--c:var(--rest)"


def _roster(p, plan) -> str:
    days = sorted({day_of(s.start) for s in p.shifts})
    kinds = list(dict.fromkeys(s.t for s in p.shifts))
    repeat = any(s.date for s in p.shifts)
    got = plan["assignments"]
    out = ['<div class="wrap"><table class="grid"><tr><th></th>']
    out += [f"<th>{d:%a}<br>{d:%b} {d.day}</th>" for d in days] + ['<th class="num">Hours</th></tr>']
    for q in p.people:
        mine = [s for s in p.shifts if q.id in got.get(s.id, [])]
        out.append(f"<tr><td>{h(q.id)}</td>")
        for d in days:
            cell = "".join(
                f'<span class="chip" style="{_c(kinds.index(s.t)) if repeat else _c(0)}">{h(s.t)}<small>'
                f"{show_time(s.start, 'date')[11:]} to {show_time(s.end, 'date')[11:]}</small></span>"
                for s in mine if day_of(s.start) == d)
            out.append(f"<td>{cell}</td>")
        out.append(f'<td class="num">{nice(sum(s.mins for s in mine) / 60)}</td></tr>')
    return "".join(out) + "</table></div>"


def _labels(names, homes, legs, width: float):
    """Put each stop's name beside its marker, on whichever side runs into the least."""
    taken = [(a - 10, b - 10, a + 10, b + 10) for _, a, b in names] + [(a - 7, b - 7, a + 7, b + 7) for a, b in homes]
    out = []

    def crosses(leg, box):
        (x1, y1), (x2, y2) = leg
        return any(box[0] < x1 + (x2 - x1) * t / 24 < box[2] and box[1] < y1 + (y2 - y1) * t / 24 < box[3] for t in range(25))

    for text, a, b in names:
        w = 6.6 * len(text)
        best = None
        for x, y, anchor, left in ((a + 13, b + 4, "start", a + 13), (a - 13, b + 4, "end", a - 13 - w),
                                   (a, b - 14, "middle", a - w / 2), (a, b + 22, "middle", a - w / 2)):
            box = (left, y - 11, left + w, y + 3)
            cost = 10 * sum(box[0] < t[2] and t[0] < box[2] and box[1] < t[3] and t[1] < box[3] for t in taken)
            cost += 2 * sum(crosses(leg, box) for leg in legs) + 20 * (box[0] < 0 or box[2] > width)
            if best is None or cost < best[0]:
                best = (cost, (text, x, y, anchor), box)
        taken.append(best[2])
        out.append(best[1])
    return out


def _route(p, plan) -> str:
    out = []
    rows = [(p.vid[v], r) for v, r in plan["routes"].items() if v in p.vid]
    days = {x["start"][:10] for _, r in rows for x in r} | {show_time(p.V[k].start, p.style)[:10] for k, r in rows if r}
    days = days if p.style == "date" else set()
    when = lambda x: x["start"][5:].replace("T", " ") if len(days) > 1 else x["start"][-5:]  # noqa: E731
    coords = p.estimated is not None
    if coords and (p.S or p.V):
        pts = [s.at for s in p.S] + [v.home for v in p.V]
        la, lo = [q["lat"] for q in pts], [q["lng"] for q in pts]
        kx = math.cos(math.radians(sum(la) / len(la)))
        w, hi = max((max(lo) - min(lo)) * kx, 1e-6), max(max(la) - min(la), 1e-6)
        size = min(820 / w, 460 / hi)
        W, H = w * size + 140, hi * size + 60
        xy = lambda q: ((q["lng"] - min(lo)) * kx * size + 50, (max(la) - q["lat"]) * size + 30)  # noqa: E731
        legs: list = []
        out.append(f'<svg viewBox="0 0 {W:.0f} {H:.0f}" width="{W:.0f}" role="img" aria-label="Map of the routes">')
        for k, r in rows:
            v = p.V[k]
            seq = [v.home] + [p.S[p.sid[x["stop"]]].at for x in r if x["stop"] in p.sid] + ([v.home] if v.back and r else [])
            pts = [xy(q) for q in seq]
            legs += list(zip(pts, pts[1:]))
            line = " ".join(f"{a:.1f},{b:.1f}" for a, b in pts)
            if r:
                out.append(f'<polyline points="{line}" fill="none" style="{_c(k)}" stroke="var(--c)" stroke-width="2" '
                           f'stroke-linejoin="round"><title>{h(v.id)}</title></polyline>')
        dots = [(n, k, x, *xy(p.S[p.sid[x["stop"]]].at)) for k, r in rows for n, x in enumerate(r, 1) if x["stop"] in p.sid]
        homes = [xy(v.home) for v in {id(v.home): v for v in p.V}.values()]
        spots = _labels([(x["stop"], a, b) for _, _, x, a, b in dots], homes, legs, W) if len(dots) <= 30 else []
        for n, k, x, a, b in dots:
            out.append(f'<g style="{_c(k)}"><title>{h(x["stop"])}, {when(x)}</title>'
                       f'<circle cx="{a:.1f}" cy="{b:.1f}" r="9" fill="var(--bg)" stroke="var(--c)" stroke-width="2"/>'
                       f'<text x="{a:.1f}" y="{b + 4:.1f}" text-anchor="middle">{n}</text></g>')
        for text, a, b, anchor in spots:
            out.append(f'<text class="halo" x="{a:.1f}" y="{b:.1f}" text-anchor="{anchor}">{h(text)}</text>')
        for v in {id(v.home): v for v in p.V}.values():
            a, b = xy(v.home)
            out.append(f'<rect x="{a - 6:.1f}" y="{b - 6:.1f}" width="12" height="12" rx="2" fill="var(--ink)">'
                       f"<title>depot</title></rect>")
        out.append("</svg>")
    out.append('<h2>Stops</h2><div class="cols">')
    for k, r in rows:
        items = "".join(f"<li>{when(x)} &nbsp;{h(x['stop'])}</li>" for x in r) or "<li>Not used</li>"
        out.append(f'<div class="card" style="{_c(k)}"><b>{h(p.V[k].id)}</b><ul>{items}</ul></div>')
    out.append("</div>")
    if plan["skipped"]:
        out.append(f"<h2>Skipped</h2><p>{h(', '.join(plan['skipped']))}</p>")
    return "".join(out)


def _schedule(p, plan) -> str:
    rows = [(p.T[p.tid[t]], parse_time(r["start"])[1], r) for t, r in plan["tasks"].items() if t in p.tid]
    if not rows:
        return ""
    end = max(s + t.mins for t, s, _ in rows)
    span, left, W = max(1, end - p.t0), 170, 1000
    x = lambda m: left + (m - p.t0) / span * (W - left - 20)  # noqa: E731
    step = next((s for s in (5, 10, 15, 30, 60, 120, 240, 480, 1440, 2880, 10080) if span / s <= 12), span)
    H = 26 * len(rows) + 34
    lanes = [r.id for r in p.R]
    out = [f'<div class="wrap"><svg viewBox="0 0 {W} {H}" width="{W}" role="img" aria-label="Timeline of the tasks">']
    tick = p.t0 - p.t0 % step
    while tick <= end:
        if tick >= p.t0:
            lab = show_time(tick, p.style)
            lab = lab if p.style == "clock" else lab[5:10] if step >= 1440 else lab[11:]
            out.append(f'<line x1="{x(tick):.1f}" x2="{x(tick):.1f}" y1="22" y2="{H}" stroke="var(--line)"/>'
                       f'<text class="soft" x="{x(tick):.1f}" y="14" text-anchor="middle">{lab}</text>')
        tick += step
    for n, (t, s, r) in enumerate(sorted(rows, key=lambda q: (q[1], q[0].i))):
        y, wide = 28 + 26 * n, max(2.0, t.mins / span * (W - left - 20))
        on = r.get("on") or []
        color = _c(lanes.index(on[-1])) if on and on[-1] in lanes else "--c:var(--rest)"
        name = t.id if len(t.id) < 24 else t.id[:22] + "\u2026"
        label = ", ".join(on)
        spot = (x(s) + wide + 6, "start") if x(s) + wide + 8 * len(label) < W else (x(s) - 6, "end")
        out.append(f'<text x="0" y="{y + 14}">{h(name)}</text><rect x="{x(s):.1f}" y="{y}" width="{wide:.1f}" height="18" '
                   f'rx="4" style="{color}" fill="var(--c)"><title>{h(t.id)}: {show_time(s, p.style)} to '
                   f'{show_time(s + t.mins, p.style)}{" on " + h(label) if label else ""}</title></rect>'
                   f'<text class="soft" x="{spot[0]:.1f}" y="{y + 14}" text-anchor="{spot[1]}">{h(label)}</text>')
    return "".join(out) + "</svg></div>"


def _assign(p, plan) -> str:
    out = ['<div class="cols">']
    for g in p.G:
        names = [i for i, x in plan["assignments"].items() if x == g.id]
        cap = ", ".join(nice(v) + ("" if d == "size" else f" {d}") for d, v in g.cap.items())
        items = "".join(f"<li>{h(n)}</li>" for n in names) or "<li>Empty</li>"
        out.append(f'<div class="card" style="{_c(0)}"><b>{h(g.id)}</b><p>{len(names)} in'
                   + (f", holds {h(cap)}" if cap else "") + f"</p><ul>{items}</ul></div>")
    out.append("</div>")
    if (plan["left_out"] or []):
        out.append(f"<h2>Left out</h2><p>{h(', '.join(plan['left_out']))}</p>")
    return "".join(out)


def _select(p, plan) -> str:
    picked = set(plan["picked"])
    out = []
    if p.limits:
        out.append("<h2>Budgets</h2><table>")
        for d, cap in p.limits.items():
            z = sum(o.uses.get(d, 0) for o in p.opts if o.id in picked)
            pct = min(100, 100 * z / cap) if cap else 0
            out.append(f'<tr><td>{h(d)}</td><td><div class="track"><div class="bar" style="width:{pct:.0f}%"></div></div></td>'
                       f'<td class="num">{nice(round(z, 6))} of {nice(cap)}</td></tr>')
        out.append("</table>")
    for title, keep in (("Picked", True), ("Not picked", False)):
        rows = [o for o in p.opts if (o.id in picked) == keep]
        if rows:
            out.append(f'<h2>{title}</h2><div class="wrap"><table><tr><th>Option</th><th class="num">Value</th>'
                       + "".join(f'<th class="num">{h(d)}</th>' for d in p.limits) + "</tr>")
            out += [f'<tr><td>{h(o.id)}</td><td class="num">{nice(o.value)}</td>'
                    + "".join(f'<td class="num">{nice(o.uses.get(d, 0))}</td>' for d in p.limits) + "</tr>" for o in rows]
            out.append("</table></div>")
    return "".join(out)


DRAW = {"roster": _roster, "route": _route, "schedule": _schedule, "assign": _assign, "select": _select}


def page(problem: dict, plan: dict) -> str:
    """HTML for a plan. A plan that breaks rules is still drawn, with the violations listed on top."""
    kind, p = _open(problem)
    clean = _read_plan(kind, plan, "/plan")
    bad, facts = kind.check(p, clean)
    title = problem.get("name") or f"{kind.NAME.capitalize()} plan"
    top = "Every rule holds." if not bad else ""
    if bad:
        top = '<div class="bad"><b>Breaks ' + ("1 rule" if len(bad) == 1 else f"{len(bad)} rules") + "</b><br>" + "<br>".join(
            h(b["text"]) for b in bad[:20]) + "</div>"
    notes = "".join(f"<p>{h(n)}</p>" for n in facts["notes"])
    return (f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            f"<title>{h(title)}</title><style>{CSS}</style><main><h1>{h(title)}</h1>"
            + (top if bad else f"<p>{top}</p>") + f"{notes}{DRAW[kind.NAME](p, clean)}</main></html>")
