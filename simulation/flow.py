"""Maintenance workflow of one generator, drawn as SVG."""
from html import escape

FILL = {"Overdue": ("#fde8e4", "#c2410c"), "Due soon": ("#fdf1d3", "#b7791f"), "Normal": ("#e3f2ee", "#0f766e")}

def status(left):
    return "Overdue" if left < 0 else "Due soon" if left <= 14 else "Normal"

def svg(unit, packs, mh):
    o = []
    def box(x, y, w, lines, fill="#fff", line="#8aa0a8", diamond=False, bold=1.5):
        style = f'fill="{fill}" stroke="{line}" stroke-width="{bold}"'
        if diamond:
            o.append(f'<polygon {style} points="{x},{y} {x+w/2},{y+40} {x},{y+80} {x-w/2},{y+40}"/>')
        else:
            o.append(f'<rect {style} x="{x-w/2}" y="{y+10}" width="{w}" height="60" rx="8"/>')
        top = y + 44 - (len(lines) - 1) * 8
        for i, t in enumerate(lines):
            o.append(f'<text x="{x}" y="{top+i*16}" text-anchor="middle" font-weight="{600 if i == 0 else 400}">{escape(t)}</text>')
    def arrow(d, label="", x=0, y=0):
        o.append(f'<path d="{d}" fill="none" stroke="#5d737b" stroke-width="1.5" marker-end="url(#a)"/>')
        if label:
            o.append(f'<text x="{x}" y="{y}" font-weight="600">{label}</text>')
    box(220, 0, 320, [f"Start: {unit['id']}", unit["model"][:44]], "#17323a0d", "#17323a")
    arrow("M220 70V98")
    box(220, 90, 320, ["Read running hours and date", f"{unit['duty']} duty"])
    y, prev = 188, 160
    for i, p in enumerate(packs):
        arrow(f"M220 {prev}V{y}", "No" if i else "", 230, y - 8)
        fill, line = FILL[status(p["left"])]
        box(220, y, 330, [p["pack"] + " due?", f"overdue by {-p['left']} d" if p["left"] < 0 else f"{p['left']} days left ({p['by']})"], fill, line, True, 4 if i == 0 else 1.5)
        arrow(f"M385 {y+40}H465", "Yes", 405, y + 32)
        box(600, y, 270, ["Perform service", f"{len(p['tasks'])} tasks, {mh[p['pack']]:g} man-hours"])
        arrow(f"M735 {y+40}H785")
        box(920, y, 270, ["Record and reset", "date, hours, days late"], "#e3f2ee", "#0f766e")
        arrow(f"M1055 {y+40}H1085")
        prev, y = y + 80, y + 108
    arrow(f"M220 {prev}V{y}", "No", 230, y - 8)
    box(220, y - 10, 320, ["No service due", "keep running and monitoring"])
    o.append(f'<path d="M1085 228V{y+85}H20V130H52" fill="none" stroke="#5d737b" stroke-width="1.5" marker-end="url(#a)"/>')
    arrow(f"M60 {y+30}H20")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1100 {y+100}" width="100%" font-family="Segoe UI,Arial" font-size="13" fill="#17323a">'
            '<defs><marker id="a" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="8" markerHeight="8" orient="auto">'
            f'<path d="M0 0L8 4L0 8z" fill="#5d737b"/></marker></defs>{"".join(o)}</svg>')
