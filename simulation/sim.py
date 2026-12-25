"""Daily-step maintenance simulation of a diesel generator fleet (all data is simulated)."""
import datetime as dt, json, math, random, re
from pathlib import Path
import openpyxl

HERE = Path(__file__).parent
START, END = dt.date(2023, 1, 1), dt.date(2030, 12, 31)
DAYS = (END - START).days + 1
DATE = [START + dt.timedelta(i) for i in range(DAYS)]
# ASSUMED: inspections are done without stopping the unit; other work stops it, with a crew of 2
STOP, CREW = r"replace|change|overhaul|clean|adjust|flush|repair|drain", 2
SEED, FLEET_SIZE, STANDBY_UNITS = 6, 30, 8
# ASSUMED failure model (Weibull, age in load-weighted days):
# name: (shape, scale, repair man-hours, downtime hours, keywords of PM tasks)
PARTS = {
    "Battery": (2.5, 900, 1.5, 6, r"batter|electrolyte"),
    "Fuel system": (2.0, 700, 4, 10, r"fuel"),
    "Cooling": (2.2, 1100, 6, 18, r"coolant|radiator"),
    "Lubrication": (2.8, 1400, 12, 48, r"\boil\b"),
    "Belts": (2.5, 1200, 2, 8, r"belt"),
}

def load():
    names = json.loads((HERE / "tasks_en.json").read_text(encoding="utf-8"))
    models = []
    for ws in openpyxl.load_workbook(HERE / "data.xlsx", data_only=True):
        if ws["A14"].value != "Seviye / grup":
            continue
        duties = {}
        for r in ws.iter_rows(min_row=15, values_only=True):
            if not r[4] or r[8] != "Periyodik" or not (r[1] or r[2]):
                continue
            duty = "Standby" if r[5] == "Yedek" else "Prime"
            key = (r[1] or 0, r[2] or 0)
            # setdefault keeps one row per task, so variants are not counted twice
            duties.setdefault(duty, {}).setdefault(key, {}).setdefault(names.get(r[4], r[4]), float(r[12] or 0))
        model = re.sub(r"\s*\(.*?\)", "", f"{ws['B3'].value} {ws['B4'].value}")
        kw = re.search(r"\d+(?:\s*-\s*\d+)?\s*kW(?!m)", str(ws["B5"].value))
        models.append(dict(power=kw.group(0) if kw else "not stated", name=model, cum=ws["B7"].value == "E", duties=duties))
    return models

def label(h, d):
    return " / ".join(x for x in (f"{h} h" if h else "", f"{round(d / 30.4)} months" if d else "") if x)

def fleet():
    rng, models = random.Random(SEED), load()
    sb = [m for m in models if "Standby" in m["duties"]]
    pr = [m for m in models if "Prime" in m["duties"]]
    rng.shuffle(pr)
    picks = [(rng.choice(sb), "Standby") for _ in range(STANDBY_UNITS)]
    picks += [(m, "Prime") for m in (pr * 2)[: FLEET_SIZE - STANDBY_UNITS]]
    units, info = [], random.Random(77)
    # SAMPLE asset data, not from a real company
    places = [("Hospital block A", "Facilities"), ("Data center", "IT infrastructure"), ("Production line 1", "Production"),
              ("Cooling plant", "Utilities"), ("Water treatment", "Utilities"), ("Warehouse", "Logistics")]
    people = ["M. Anderson", "S. Carter", "E. Brooks", "B. Miller", "H. Walker"]
    for i, (m, duty) in enumerate(picks):
        avg = rng.uniform(0.5, 1.2) if duty == "Standby" else rng.uniform(6, 14)
        place, dept = places[i % len(places)]
        start = START - dt.timedelta(round(2000 / avg))  # units have about 2000 h at the start date
        units.append(dict(asset=f"DG-{start.year}-{i+1:03d}", serial=f"SN-{info.randint(100000, 999999)}",
                          start=start, place=place, dept=dept, person=people[i % len(people)], power=m["power"],
                          id=f"GEN-{i+1:02d}", model=m["name"], cum=m["cum"], duty=duty, avg=avg,
                          packs=m["duties"][duty]))
    return units

def effect(tasks):
    """Age multiplier per part. Only an unconditional replacement renews a part (ASSUMED)."""
    out = {}
    for part, spec in PARTS.items():
        hit = [t for t in tasks if re.search(spec[4], t, re.I)]
        if hit:
            renew = any(not re.search(r"if necessary|analy|according|inspect|check", t, re.I)
                        and re.search(r"(^|[;:] *)(replace|change)\b", t, re.I) for t in hit)
            out[part] = 0.0 if renew else 0.6
    return out

def run(units, pm=True, techs=2, seed=0, backlog=None):
    """Fleet-wide daily loop with a shared repair queue. pm=False is run-to-failure."""
    events, queue, st = [], [], []
    for n, u in enumerate(units):
        use = random.Random(100 + n)
        fail, late = random.Random(900 + n + 1000 * seed), random.Random(500 + n + 1000 * seed)
        state, info = {}, {}
        for h, d in u["packs"]:
            f = random.Random(f"{n}-{h}-{d}").random() * 0.9
            state[h, d] = dict(h=2000.0 - h * f, d=-int(d * f), wait=None, queued=False)
            done = [(h, d)]
            if u["cum"]:
                done += [(a, b) for a, b in u["packs"] if (a, b) != (h, d) and a <= h and b <= d and bool(a) == bool(h)]
            tasks = {}
            for k in done:
                tasks.update(u["packs"][k])
            stop = sum(v for t, v in tasks.items() if re.search(STOP, t, re.I)) / CREW
            info[h, d] = (done, sum(tasks.values()), stop, effect(tasks))
        u["plan"] = {k: [] for k in state}
        u["H"], u["log"] = [], {k: [(v["d"], v["h"])] for k, v in state.items()}
        st.append(dict(u=u, use=use, fail=fail, late=late, state=state, info=info, hours=2000.0,
                       age={p: fail.uniform(0, 300) for p in PARTS}, broken=set()))
    for day in range(DAYS):
        for x in st:
            u = x["u"]
            run_h = u["avg"] * x["use"].uniform(0.6, 1.4)
            if not x["broken"]:  # a unit waiting for repair does not run
                x["hours"] += run_h
            u["H"].append(x["hours"])
            if pm:
                # longest package first, so a cumulative job covers the shorter ones
                for (h, d), s in sorted(x["state"].items(), reverse=True):
                    due = (h and x["hours"] - s["h"] >= h) or (d and day - s["d"] >= d)
                    if s["queued"] or not due:
                        continue
                    if s["wait"] is None:  # 75 % released on time, otherwise 1-14 days late
                        s["wait"] = 0 if x["late"].random() < 0.75 else x["late"].randint(1, 14)
                        s["due"] = day
                    if s["wait"] > 0:
                        s["wait"] -= 1
                        continue
                    done, mh, stop, eff = x["info"][h, d]
                    for k in done:
                        x["state"][k]["queued"] = True
                    queue.append(dict(x=x, type="PM", what=label(h, d), mh=mh, left=mh, stop=stop,
                                      done=done, eff=eff, due=s["due"]))
            step = 1.0 if u["duty"] == "Standby" else u["avg"] / 10
            for part, (beta, eta, mh, down, _) in PARTS.items():
                r = x["fail"].random()
                if part in x["broken"]:
                    continue
                a = x["age"][part]
                x["age"][part] += step
                if r < 1 - math.exp((a / eta) ** beta - ((a + step) / eta) ** beta):
                    x["broken"].add(part)
                    queue.append(dict(x=x, type="Failure", what=part, mh=mh, left=mh, stop=down, due=day))
        free = techs * 8.0  # ASSUMED: 8 h per technician, 7 days a week
        for j in sorted(queue, key=lambda j: (j["type"] != "Failure", j["due"])):
            work = min(free, j["left"], CREW * 8.0)
            free -= work
            j["left"] -= work
            if j["left"] > 1e-9:
                continue
            x, wait = j["x"], day - j["due"]
            down = j["stop"]
            if j["type"] == "PM":
                for k in j["done"]:
                    x["state"][k].update(h=x["hours"], d=day, wait=None, queued=False)
                    x["u"]["log"][k].append((day, x["hours"]))
                    x["u"]["plan"][k].append((day, j["due"]))
                for part, m in j["eff"].items():
                    x["age"][part] *= m
            else:
                x["broken"].discard(j["what"])
                x["age"][j["what"]] = 0
                down += 24 * wait
            events.append(dict(day=day, unit=x["u"]["id"], type=j["type"], what=j["what"],
                               mh=j["mh"], down=down, delay=wait))
        queue = [j for j in queue if j["left"] > 1e-9]
        if backlog is not None:
            backlog.append(sum(j["left"] for j in queue))
    return events

def upcoming(u, day):
    """Remaining days per package: min of hour limit and calendar limit."""
    out = []
    for (h, d), log in u["log"].items():
        last_day, last_h = [x for x in log if x[0] <= day][-1]
        c = []
        if h: c.append(((h - (u["H"][day] - last_h)) / u["avg"], "hours"))
        if d: c.append((d - (day - last_day), "calendar"))
        left, by = min(c)
        # same source as the service tables: due date of the next simulated job
        job = next(((done, due) for done, due in u["plan"][h, d] if done > day), None)
        due = job[1] if job else day + round(left)
        left = due - day
        out.append(dict(pack=label(h, d), due=due, left=left, by=by, tasks=list(u["packs"][h, d])))
    return sorted(out, key=lambda x: x["left"])
