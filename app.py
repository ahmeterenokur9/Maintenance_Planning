import datetime as dt, io, multiprocessing
import openpyxl
from nicegui import app, ui
import sim, flow

units = sim.fleet()
TECHS, BACKLOG = 3, []
EV = RTF = None
TODAY = min(max((dt.date.today() - sim.START).days, 0), sim.DAYS - 1)
MONTHS = sorted({d.strftime("%Y-%m") for d in sim.DATE})
MI = {m: i for i, m in enumerate(MONTHS)}
M = [MI[d.strftime("%Y-%m")] for d in sim.DATE]
TEAL, RED, INK = "#0f766e", "#c2410c", "#17323a"

def simulate():
    global EV, RTF
    BACKLOG.clear()
    RTF = sim.run([dict(u) for u in units], False, TECHS)
    EV = sim.run(units, True, TECHS, backlog=BACKLOG)

def series(events, kind=None, value=lambda e: 1):
    out = [0.0] * len(MONTHS)
    for e in events:
        if kind in (None, e["type"]):
            out[M[e["day"]]] += value(e)
    return out

def cum(x):
    t, out = 0, []
    for v in x:
        t += v; out.append(t)
    return out

def availability(events):
    down = series(events, value=lambda e: e["down"])
    days = [M.count(i) for i in range(len(MONTHS))]
    return [round(100 * (1 - d / (len(units) * 24 * n)), 3) for d, n in zip(down, days)]

def build():
    global CHARTS
    simulate()
    hours = [0.0] * len(MONTHS)
    for u in units:
        prev = 2000.0
        for day, h in enumerate(u["H"]):
            hours[M[day]] += h - prev; prev = h

    # title, chart type, [(name, colour, monthly values)], stacked
    CHARTS = [
        ("Maintenance man-hours per month", "bar", [("Preventive", TEAL, series(EV, "PM", lambda e: e["mh"])),
            ("Corrective", RED, series(EV, "Failure", lambda e: e["mh"]))], True),
        ("Cumulative failures: with and without PM", "line", [("With PM", TEAL, cum(series(EV, "Failure"))),
            ("Run-to-failure", RED, cum(series(RTF, "Failure")))], False),
        ("Availability incl. planned stops (%)", "line", [("With PM", TEAL, availability(EV)),
            ("Run-to-failure", RED, availability(RTF))], False),
        ("Cumulative unplanned downtime (hours)", "line", [("With PM", TEAL, cum(series(EV, "Failure", lambda e: e["down"]))),
            ("Run-to-failure", RED, cum(series(RTF, "Failure", lambda e: e["down"])))], False),
        ("Fleet running hours per month", "bar", [("Running hours", INK, [round(h) for h in hours])], False),
        ("Open work at month end (man-hours)", "bar", [("With PM", TEAL,
            [BACKLOG[max(i for i, v in enumerate(M) if v == m)] for m in range(len(MONTHS))])], False),
    ]

build()

def export():
    wb = openpyxl.Workbook(); wb.remove(wb.active)
    for name, events in (("Events with PM", EV), ("Events run-to-failure", RTF)):
        ws = wb.create_sheet(name)
        ws.append(["Date", "Period", "Unit", "Type", "Package / component", "Man-hours", "Downtime h", "Days late"])
        for e in events:
            d = sim.DATE[e["day"]]
            late = e["delay"]
            if e["day"] > TODAY and e["type"] == "PM":
                d, late = sim.DATE[e["day"] - late], None
            ws.append([d, "past" if e["day"] <= TODAY else "forecast", e["unit"], e["type"], e["what"], e["mh"], e["down"], late])
    ws = wb.create_sheet("Monthly")
    cols = [(f"{t} - {n}", v) for t, _, s, _ in CHARTS for n, _, v in s]
    ws.append(["Month"] + [c for c, _ in cols])
    for i, m in enumerate(MONTHS):
        ws.append([m] + [v[i] for _, v in cols])
    ws = wb.create_sheet("Fleet")
    ws.append(["Unit", "Engine", "Duty", "Avg hours per day", "Asset ID", "Serial", "In service since", "Location", "Department", "Technician"])
    for u in units:
        ws.append([u["id"], u["model"], u["duty"], round(u["avg"], 2), u["asset"], u["serial"], u["start"], u["place"], u["dept"], u["person"]])
    buf = io.BytesIO(); wb.save(buf)
    ui.download(buf.getvalue(), "simulation_results.xlsx")

DAY = TODAY
CSS = """<style>body{background:#eef2f3;color:#17323a;font-family:'Segoe UI',system-ui,sans-serif}
.q-card{box-shadow:none;border:1px solid #dbe4e6;border-radius:12px}
.q-drawer{background:#102a32;color:#e6f0f1}.num{font-size:28px;font-weight:700;line-height:1.1}
.unit{cursor:pointer;border-left:6px solid}.unit:hover{border-color:#17323a}</style>"""
SHADE = {"silent": True, "itemStyle": {"color": "#17323a", "opacity": .05},
         "data": [[{"name": "forecast", "xAxis": MONTHS[M[TODAY]]}, {"xAxis": MONTHS[-1]}]]}

def nav(title):
    ui.add_head_html(CSS); ui.colors(primary=TEAL)
    with ui.left_drawer(value=True).props("width=210"):
        ui.label("Generator CMMS").classes("text-xl font-bold mb-4")
        for text, icon, path in (("Dashboard", "dashboard", "/"), ("Fleet", "bolt", "/fleet"),
                                 ("Method", "account_tree", "/method")):
            ui.button(text, icon=icon, on_click=lambda p=path: ui.navigate.to(p)).props("flat align=left color=white no-caps").classes("w-full")
        ui.button("Export to Excel", icon="download", on_click=export).props("no-caps").classes("w-full mt-6")
    ui.label(title).classes("text-2xl font-bold")

def clock(draw):
    """Playback bar shared by dashboard and fleet; draw(day, playing) refreshes the page."""
    s = dict(play=False)
    def go(day):
        global DAY
        DAY = int(day)
        slider.value = DAY
        date.text = f"{sim.DATE[DAY]:%d %b %Y}  ({'history' if DAY <= TODAY else 'forecast'})"
        draw(DAY, s["play"])
    def toggle():
        s["play"] = not s["play"]
        button.props(f"icon={'pause' if s['play'] else 'play_arrow'}")
        go(DAY)
    with ui.card().classes("w-full"):
        with ui.row().classes("w-full items-center"):
            button = ui.button(icon="play_arrow", on_click=toggle).props("round")
            step = ui.select({1: "1 day", 7: "1 week", 30: "1 month"}, value=7, label="Speed").classes("w-28")
            ui.button("Today", on_click=lambda: go(TODAY)).props("outline no-caps")
            ui.button("Restart", on_click=lambda: go(0)).props("outline no-caps")
            date = ui.label().classes("text-xl font-bold ml-auto")
        slider = ui.slider(min=0, max=sim.DAYS - 1, value=DAY, on_change=lambda e: e.value != DAY and go(e.value))
    def tick():
        if s["play"]:
            if DAY >= sim.DAYS - 1:
                toggle()
            else:
                go(min(DAY + step.value, sim.DAYS - 1))
    ui.timer(0.5, tick)
    return lambda: go(DAY)

def echart(title, option, height="h-72"):
    with ui.card().classes("w-full"):
        ui.label(title).classes("font-bold")
        return ui.echart({"animation": False, "toolbox": {"feature": {"saveAsImage": {}}}, **option}).classes(f"w-full {height}")

def days(n):
    word = "day" if abs(n) == 1 else "days"
    return f"{-n} {word} overdue" if n < 0 else "due today" if n == 0 else f"in {n} {word}"

def bullets(tasks):
    for t in tasks:
        with ui.row().classes("items-start no-wrap gap-2 w-full py-1"):
            ui.icon("check_circle_outline", color="primary", size="18px").classes("mt-1")
            ui.label(t)

def state(u, day):
    n = sim.upcoming(u, day)[0]
    return n, flow.status(n["left"])

COLORS = {k: v[1] for k, v in flow.FILL.items()}

def donut(data):
    return {"tooltip": {"trigger": "item"}, "legend": {"bottom": 0},
            "series": [{"type": "pie", "radius": ["45%", "70%"], "label": {"formatter": "{c}"}, "data": data}]}

@ui.page("/")
def dashboard():
    nav("Fleet dashboard")
    holder = {}
    def draw(day, playing):
        mi = M[day]
        past = [e for e in EV if e["day"] <= day]
        states = [state(u, day)[1] for u in units]
        fails = [e for e in past if e["type"] == "Failure"]
        vals = [len(past) - len(fails), round(sum(e["mh"] for e in past)), len(fails),
                sum(e["day"] <= day for e in RTF), states.count("Overdue")]
        for lab, v in zip(kpi, vals):
            lab.text = f"{v:,}"
        for c, (_, _, data, _) in zip(charts, CHARTS):
            for ser, (_, _, v) in zip(c.options["series"], data):
                ser["data"] = [round(x, 3) for x in v[:mi + 1]]
            c.update()
        status_pie.options["series"][0]["data"] = [{"name": k, "value": states.count(k), "itemStyle": {"color": v}} for k, v in COLORS.items()]
        part_pie.options["series"][0]["data"] = [{"name": p, "value": sum(e["what"] == p for e in fails)} for p in sim.PARTS]
        jobs = []
        for e in EV:
            due = e["day"] - e["delay"]
            if due <= day + 7 and e["day"] >= day and (e["type"] == "PM" or due <= day):
                late, u = day - due, by_id[e["unit"]]
                plural = "day" if abs(late) == 1 else "days"
                text = f"Overdue {late} {plural}" if late > 0 else "Due today" if late == 0 else f"In {-late} {plural}"
                if e["day"] == day:  # finished on the selected date, so no longer open
                    late, text = -100, "Done today"
                jobs.append(dict(n=len(jobs), late=late, state=text, unit=u["id"], place=u["place"], mh=e["mh"], person=u["person"],
                                 what=e["what"] + (" (repair)" if e["type"] == "Failure" else " service")))
        work.rows = sorted(jobs, key=lambda j: -j["late"])
        work.update()
        work_title.text = (("Today's work" if day == TODAY else f"Work on {sim.DATE[day]:%d %b %Y}")
                           + f": {sum(j['late'] >= 0 for j in jobs)} open, {sum(j['late'] == -100 for j in jobs)} done")
        cell = {}
        for e in past:
            key = (M[e["day"]], e["unit"])
            cell[key] = cell.get(key, 0) + e["mh"]
        heat.options["series"][0]["data"] = [[m, ids.index(u), round(v, 1)] for (m, u), v in cell.items()]
        for c in (status_pie, part_pie, heat):
            c.update()
    with ui.element("div").classes("w-full"):
        refresh = clock(lambda d, p: draw(d, p) if holder else None)
    with ui.grid(columns=5).classes("w-full"):
        kpi = []
        for name in ("PM jobs done", "Man-hours", "Failures with PM", "Failures without PM", "Overdue now"):
            with ui.card():
                kpi.append(ui.label().classes("num"))
                ui.label(name).classes("text-grey-7")
    ids = [u["id"] for u in units]
    by_id = {u["id"]: u for u in units}
    with ui.card().classes("w-full"):
        work_title = ui.label().classes("text-lg font-bold")
        ui.label("Overdue, due, done today and the next 7 days. Click a row to open the generator.").classes("text-grey-7")
        work = ui.table(columns=[{"name": k, "label": v, "field": k, "sortable": True, "align": "left"} for k, v in
            (("state", "Status"), ("unit", "Generator"), ("place", "Location"), ("what", "Work"),
             ("mh", "Man-hours"), ("person", "Technician"))], rows=[], row_key="n", pagination=8).classes("w-full")
        work.add_slot("body", """
            <q-tr :props="props" class="cursor-pointer" :style="props.row.late > 0 ? 'background:#fbd5cd' : props.row.late == 0 ? 'background:#fdf1d3' : ''"
                  @click="$parent.$emit('pick', props.row)">
              <q-td v-for="col in props.cols" :key="col.name" :props="props">{{ col.value }}</q-td>
            </q-tr>""")
        work.on("pick", lambda e: ui.navigate.to(f"/unit/{e.args['unit']}"))
    with ui.grid().classes("w-full grid-cols-1 lg:grid-cols-2"):
        status_pie = echart("Fleet status on the selected date", donut([]))
        part_pie = echart("Failures by component (with PM)", donut([]))
        charts = []
        for title, kind, data, stacked in CHARTS:
            series_ = [{"name": n, "type": kind, "data": [], "itemStyle": {"color": c}, "showSymbol": False,
                        **({"stack": "a"} if stacked else {}), **({"areaStyle": {"opacity": .12}} if kind == "line" else {})} for n, c, _ in data]
            series_[0]["markArea"] = SHADE
            charts.append(echart(title, {"tooltip": {"trigger": "axis"}, "legend": {"top": 0},
                "grid": {"left": 55, "right": 15, "bottom": 28, "top": 36}, "xAxis": {"type": "category", "data": MONTHS},
                "yAxis": {"type": "value", "scale": "%" in title}, "series": series_}))
    heat = echart("Workload heatmap: man-hours by generator and month", {
        "tooltip": {}, "grid": {"left": 65, "right": 15, "top": 10, "bottom": 75},
        "xAxis": {"type": "category", "data": MONTHS}, "yAxis": {"type": "category", "data": ids, "inverse": True},
        "visualMap": {"min": 0, "max": 40, "orient": "horizontal", "bottom": 0, "left": "center", "inRange": {"color": ["#d7ece8", "#0f766e", "#102a32"]}},
        "series": [{"type": "heatmap", "data": []}]}, "h-[640px]")
    holder["ready"] = True
    refresh()

@ui.page("/fleet")
def fleet_page():
    nav("Fleet: select a generator")
    holder = {}
    def draw(day, playing):
        grid.clear()
        with grid:
            for u in units:
                n, st = state(u, day)
                if only.value != "All" and st != only.value or search.value.lower() not in f"{u['id']} {u['model']}".lower():
                    continue
                with ui.card().classes("unit").style(f"border-left-color:{COLORS[st]}").on("click", lambda i=u["id"]: ui.navigate.to(f"/unit/{i}")):
                    with ui.row().classes("w-full justify-between"):
                        ui.label(u["id"]).classes("text-lg font-bold")
                        ui.label(st).style(f"color:{COLORS[st]};font-weight:700")
                    ui.label(u["model"]).classes("text-sm")
                    ui.label(f"{u['asset']}, {u['place']}").classes("text-sm text-grey-7")
                    ui.label(f"{u['duty']}, {u['H'][day]:,.0f} running hours").classes("text-sm text-grey-7")
                    ui.label(f"Next: {n['pack']}, {days(n['left'])}").classes("text-sm")
    with ui.element("div").classes("w-full"):
        refresh = clock(lambda d, p: draw(d, p) if holder else None)
    with ui.row():
        search = ui.input("Search unit or engine", on_change=lambda: holder and refresh()).classes("w-64")
        only = ui.select(["All", *COLORS], value="All", label="Status", on_change=lambda: holder and refresh()).classes("w-40")
    grid = ui.grid().classes("w-full grid-cols-1 md:grid-cols-3 xl:grid-cols-5")
    holder["ready"] = True
    refresh()

@ui.page("/unit/{uid}")
def unit_page(uid: str):
    u = next(x for x in units if x["id"] == uid)
    day = DAY
    nav(f"{uid}: {u['model']}")
    ids = [x["id"] for x in units]
    with ui.row().classes("items-center"):
        ui.select(ids, value=uid, label="Generator", on_change=lambda e: ui.navigate.to(f"/unit/{e.value}")).classes("w-36")
        ui.label(f"Status on {sim.DATE[day]:%d %b %Y}. {u['duty']} duty, about {u['avg']:.1f} h per day.")
    mine = [e for e in EV if e["unit"] == uid]
    past, future = [e for e in mine if e["day"] <= day], [e for e in mine if e["day"] > day]
    packs = sim.upcoming(u, day)
    mh, job_tasks, keys = {}, {}, {sim.label(h, d): (h, d) for h, d in u["packs"]}
    for name, (h, d) in keys.items():
        tasks = dict(u["packs"][h, d])
        if u["cum"]:
            for (a, b), t in u["packs"].items():
                if a <= h and b <= d and bool(a) == bool(h):
                    tasks.update(t)
        mh[name] = sum(tasks.values())
        job_tasks[name] = list(tasks)
    last = [e for e in past if e["type"] == "PM"]
    with ui.card().classes("w-full"):
        ui.label("Asset information (sample data)").classes("font-bold")
        with ui.grid(columns=4).classes("w-full gap-3"):
            for name, value in (("Asset ID", u["asset"]), ("Serial number", u["serial"]),
                                ("In service since", f"{u['start']:%d %b %Y}"), ("Engine power", u["power"]),
                                ("Location", u["place"]), ("Department", u["dept"]),
                                ("Responsible technician", u["person"]), ("Duty class", u["duty"])):
                with ui.column().classes("gap-0"):
                    ui.label(name).classes("text-xs text-grey-7")
                    ui.label(value).classes("font-bold")
    with ui.grid(columns=5).classes("w-full"):
        for value, name in ((flow.status(packs[0]["left"]), "Status"), (f"{u['H'][day]:,.0f}", "Running hours"),
                            (f"{sim.DATE[last[-1]['day']]:%d %b %Y}" if last else "none yet", "Last service"),
                            (f"{sim.DATE[0] + dt.timedelta(packs[0]['due']):%d %b %Y}", f"Next service due, {days(packs[0]['left'])}"), (str(len(past) - len(last)), "Failures so far")):
            with ui.card() as box:
                label = ui.label(value).classes("num")
                ui.label(name).classes("text-grey-7")
                if name == "Status":
                    fill, color = flow.FILL[value]
                    box.style(f"background:{fill};border:2px solid {color}")
                    label.style(f"color:{color}")
    def planned(events):
        out = []
        for i, e in enumerate(sorted(events, key=lambda e: e["day"] - e["delay"])):
            due = e["day"] - e["delay"]
            late = max(day - due, 0)
            out.append(dict(n=i, date=str(sim.DATE[due]), type=e["type"], what=e["what"], mh=e["mh"], late=late,
                            due=str(sim.DATE[due]), planned=True, state=f"Overdue {late} days" if late else "Planned"))
        return out
    def show(row):
        with ui.dialog(value=True), ui.card().classes("w-full").style("max-width:640px"):
            ui.label(f"{uid}: {row['what']}").classes("text-lg font-bold")
            if row.get("planned"):
                info = f"planned for {row['due']}, {row['state'].lower()}"
            else:
                info = f"due {row['due']}, completed {row['date']}, " + (f"{row['late']} days late" if row["late"] else "on time")
            ui.label(f"{row['type']}, {info}, {row['mh']:g} man-hours")
            if row["type"] == "PM":
                bullets(job_tasks[row["what"]])
            else:
                bullets([f"Corrective repair after a failure: {row['what'].lower()}"])
    def clickable(table):
        table.add_slot("body", """
            <q-tr :props="props" class="cursor-pointer" :style="props.row.late > 0 ? 'background:#fbd5cd;color:#8a2a0b' : ''"
                  @click="$parent.$emit('pick', props.row)">
              <q-td v-for="col in props.cols" :key="col.name" :props="props">{{ col.value }}</q-td>
            </q-tr>""")
        table.on("pick", lambda e: show(e.args))
    def rows(events):
        return [dict(n=i, date=str(sim.DATE[e["day"]]), type=e["type"], what=e["what"], mh=e["mh"], late=e["delay"],
                     due=str(sim.DATE[e["day"] - e["delay"]])) for i, e in enumerate(events)]
    cols = [{"name": k, "label": v, "field": k, "sortable": True, "align": "left"} for k, v in
            (("date", "Date"), ("type", "Type"), ("what", "Package or component"), ("mh", "Man-hours"), ("late", "Days late"))]
    with ui.tabs() as tabs:
        a, b, c, d = [ui.tab(x) for x in ("Timeline", "Workflow", "Maintenance history", "Upcoming maintenance")]
    with ui.tab_panels(tabs, value=a).classes("w-full bg-transparent"):
        with ui.tab_panel(a):
            cats = sorted({e["what"] for e in mine})
            def points(kind, ev, color):
                return {"name": kind, "type": "scatter", "symbolSize": 11, "itemStyle": {"color": color},
                        "data": [{"value": [str(sim.DATE[d]), e["what"]], "name": f"{sim.DATE[d]}: {e['what']}"}
                                 for e in ev for d in [e["day"] - e["delay"] if kind.startswith("Planned") else e["day"]]]}
            echart("History and forecast", {"tooltip": {"formatter": "{b}"}, "legend": {"top": 0}, "grid": {"left": 190, "right": 25},
                "xAxis": {"type": "time", "min": str(sim.START), "max": str(sim.END)}, "yAxis": {"type": "category", "data": cats},
                "series": [points("Done", [e for e in past if e["type"] == "PM"], TEAL),
                           points("Failure", [e for e in past if e["type"] == "Failure"], RED),
                           points("Planned (forecast)", [e for e in future if e["type"] == "PM"], "#9bb4ba")]}, "h-96").classes("w-full")
            echart("Running hours", {"tooltip": {"trigger": "axis"}, "xAxis": {"type": "time"}, "yAxis": {"type": "value", "scale": True},
                "series": [{"type": "line", "showSymbol": False, "itemStyle": {"color": INK}, "areaStyle": {"opacity": .1},
                            "data": [[str(sim.DATE[i]), round(u["H"][i])] for i in range(0, sim.DAYS, 7)]}]}).classes("w-full")
        with ui.tab_panel(b), ui.card().classes("w-full"):
            picture = flow.svg(u, packs, mh)
            ui.button("Download as image (SVG)", icon="image", on_click=lambda: ui.download(picture.encode(), f"{uid}_workflow.svg")).props("outline no-caps")
            ui.html(picture, sanitize=False).classes("w-full")
        with ui.tab_panel(c):
            ui.label("Click a row to see the work done. Red rows were completed late.").classes("text-grey-7")
            clickable(ui.table(columns=cols, rows=rows(past[::-1]), row_key="n", pagination=15).classes("w-full"))
        with ui.tab_panel(d):
            upcoming_cols = [{**cols[0], "label": "Planned date"}, cols[2], cols[3],
                             {"name": "state", "label": "Status", "field": "state", "align": "left"}]
            ui.label("A larger package also covers the smaller ones that fall under it.").classes("text-grey-7")
            clickable(ui.table(columns=upcoming_cols, rows=planned([e for e in future if e["type"] == "PM"]), row_key="n", pagination=10).classes("w-full"))
            ui.label("Tasks in each service package").classes("font-bold mt-4")
            for p in packs:
                with ui.expansion(f"{p['pack']}: {days(p['left'])}", icon="build").classes("w-full bg-white"):
                    bullets(p["tasks"])

@ui.page("/method")
def method_page():
    nav("Method and assumptions")
    rows = "\n".join(f"| {p} | {b} | {e} | {mh} | {dn} |" for p, (b, e, mh, dn, _) in sim.PARTS.items())
    ui.markdown(f"""
**All history and forecasts are simulated** (random seed {sim.SEED}); no plant records are used.
Intervals and PM man-hours come from `data.xlsx`. A service is due when the hour limit or the calendar limit is reached first.
In the past and future alike, 75 % of services are on time and the rest 1–14 days late.
Failure parameters and PM effect are **assumptions**: other maintenance on a part removes 40 % of its age.
{TECHS} technicians work 8 h a day, 7 days a week; open jobs wait in a queue.
Only unconditional replacements renew a part. A unit waiting for repair does not run.
Inspections do not stop a unit; other PM work does, for man-hours / {sim.CREW} technicians.
Routine, first-time and conditional tasks are not simulated.

| Component | Weibull shape | Scale (days) | Repair man-hours | Downtime (h) |
|---|---|---|---|---|
{rows}
""")
    ui.mermaid("""flowchart TD
A[Advance one day] --> B[Update running hours of each unit]
B --> C{Hour or calendar limit reached?}
C -- Yes --> D[Release PM job, on time or 1-14 days late]
C -- No --> E{Component failure?}
D --> E
E -- Yes --> F[Stop unit and open repair job]
E -- No --> G[Job queue: failures first, then oldest]
F --> G
G --> H{Technician hours left today?}
H -- Yes --> I[Work on job; when finished reset counters and record]
I --> H
H -- No --> J[Carry open work to next day]
J --> A""").classes("w-full flex justify-center")

if __name__ in {"__main__", "__mp_main__"}:
    multiprocessing.freeze_support()
    try:
        import webview  # noqa: F401  (desktop window; falls back to the browser)
        native = True
    except ImportError:
        native = False
    app.native.settings["ALLOW_DOWNLOADS"] = True
    ui.run(title="Generator maintenance simulator", native=native, reload=False,
           window_size=(1400, 900) if native else None)
