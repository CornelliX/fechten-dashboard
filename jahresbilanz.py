"""Jahresbilanz für die Silvesterseite (docs/silvester.html): python jahresbilanz.py [Jahr] [--silvester]

Schreibt docs/data/jahresbilanz.json ({"2026": {...}}, ältere Jahre bleiben erhalten).
Gefechte: FIE (state.opponents) plus Einzelgefechte aus gefechte_national.json.
International/national nach Ort (Nutzer 12.12.2026): international sind alle Turniere im Ausland sowie Weltcup,
EM und WM in Deutschland; "bouts"/"wins"/"tournaments" = international, "nat_*" = Turniere in Deutschland.
Platzierungen aus der Ophardt-Laufbahn plus neueren FIE-Ergebnissen, Ranglisten aus history.csv.
"""
import csv, json, os, re, secrets, sys
from datetime import date
from pathlib import Path

DATA = Path(__file__).resolve().parent / "docs" / "data"
INTL_NAME = re.compile(r"weltcup|world ?cup|welt|europameister|europe|world champ", re.I)
# Orte in Deutschland, an denen Turniere mit internationalem/zonalem Ophardt-Bereich stattfanden (z. B. Goldenes Florett)
GER_CITIES = {"leipzig", "nürnberg", "tauberbischofsheim", "heidenheim", "bonn", "dormagen", "koblenz", "berlin"}


def place_intl(r, ger_cities):
    """Platzierung aus der Ophardt-Laufbahn: international nach Ort, Weltcup/EM/WM immer international."""
    if INTL_NAME.search(f'{r.get("name", "")} {r.get("event", "")}'):
        return True
    if not r["section"].startswith(("International", "Zonal")):
        return False
    return (r.get("city") or "").split()[0].lower() not in ger_cities if r.get("city") else True


def _score(b):
    me, other = (int(x) for x in b["score"].split(":"))
    return me - other, -other  # größte Differenz; bei Gleichstand weniger Gegentreffer (5:0 vor 15:10)


def bilanz(state, laufbahn, history, jahr, national=None):
    y = str(jahr)
    nt_all = [t for t in (national or {}).get("tournaments", []) if t["date"].startswith(y)]
    nt = [t for t in nt_all if not t.get("intl")]           # Turniere in Deutschland
    it = [t for t in nt_all if t.get("intl")]               # Nicht-FIE-Turniere im Ausland (z. B. EM U23, Antony)
    bouts = [dict(b, opponent=o["name"], nat=o["nat"]) for o in state.get("opponents", [])
             for b in o.get("bouts", []) if b["date"].startswith(y)]
    bouts += [dict(b, date=t["date"], event=t["name"]) for t in it for b in t["bouts"]]
    wins = [b for b in bouts if b["win"] and all(x.isdigit() for x in b["score"].split(":"))]
    top = max(wins, key=_score, default=None)

    # Platzierungen: Laufbahn (mit Bereich und Einzel/Mannschaft) + FIE-Ergebnisse, die nach dem Import kamen
    ger = GER_CITIES | {(t.get("city") or "").split()[0].lower() for t in (national or {}).get("tournaments", [])
                        if t.get("city") and not t.get("intl")}
    rows = [{"date": r["date"], "place": r["rank"], "team": r["type"] != "Einzel",
             "national": not place_intl(r, ger), "name": r["name"], "city": r.get("city", "")}
            for r in laufbahn.get("results", []) if r["date"].startswith(y) and r.get("rank")]
    known = {(r["date"], r["team"]) for r in rows}
    rows += [{"date": r["date"], "place": r["place"], "team": False, "national": False, "name": r["name"], "city": ""}
             for r in state.get("results", []) if r.get("source") == "FIE" and r["date"].startswith(y)
             and (r["date"], False) not in known]
    # schönere Namen aus dem Dashboard (z. B. "Turnier Dörnigheim" statt "Internationales Turnier")
    names = {(r["date"], "Mannschaft" in r["name"]): r["name"] for r in state.get("results", [])}
    for r in rows:
        r["name"] = names.get((r["date"], r["team"])) or " ".join(x for x in (r["name"], r["city"]) if x)
        del r["city"]

    def best(national):
        c = [r for r in rows if not r["team"] and r["national"] == national]
        b = min(c, key=lambda r: (r["place"], [-int(x) for x in r["date"].split("-")]), default=None)
        return b and {k: b[k] for k in ("date", "place", "name")}  # bei Gleichstand das jüngere

    def best_rank(source):
        ranks = [int(h["rank"]) for h in history if h["source"] == source and h["date"].startswith(y) and h["rank"]]
        return min(ranks, default=None)

    nat = [b for t in nt for b in t["bouts"]]
    return {
        "year": jahr,
        "bouts": len(bouts), "wins": len(wins),
        "tournaments": len({(b["date"], b["event"]) for b in bouts}),
        "top_win": top and {k: top[k] for k in ("score", "opponent", "nat", "event", "date")},
        "best_national": best(True), "best_international": best(False),
        "team": sorted(({k: r[k] for k in ("date", "place", "name")} for r in rows if r["team"] and r["place"] <= 3),
                       key=lambda r: (r["place"], r["date"])),
        "dfb_rank": best_rank("DFB"), "fie_rank": best_rank("FIE"),
        # Einzelgefechte bei Turnieren in Deutschland (gefechte_national.json ohne "intl")
        "nat_bouts": len(nat), "nat_wins": sum(b["win"] for b in nat),
        "nat_tournaments": len({t["date"] for t in nt}),
        # Zusatzzahlen für den Story-Rückblick (Wrapped) auf der Silvesterseite
        "story": story(state, history, jahr, bouts + [dict(b, date=t["date"], event=t.get("name", "")) for t in nt for b in t["bouts"]]),
    }


# Turnierorte → (ISO-Land, Breite, Länge); unbekannte Orte zählen beim Land/der Reise nicht mit
ORTE = {
    "Altenburg": ("DE", 50.99, 12.43), "Amsterdam": ("NL", 52.37, 4.90), "Antony": ("FR", 48.75, 2.30),
    "Paris": ("FR", 48.86, 2.35), "Aue": ("DE", 50.59, 12.70), "Bad Elster": ("DE", 50.28, 12.23),
    "Barcelona": ("ES", 41.39, 2.17), "Sabadell": ("ES", 41.55, 2.11), "Berlin": ("DE", 52.52, 13.40),
    "Bitterfeld": ("DE", 51.62, 12.32), "Bonn": ("DE", 50.74, 7.10), "Buchholz": ("DE", 53.33, 9.87),
    "Busan": ("KR", 35.18, 129.08), "Cabries": ("FR", 43.44, 5.38), "Cagliari": ("IT", 39.22, 9.12),
    "Cairo": ("EG", 30.04, 31.24), "Kairo": ("EG", 30.04, 31.24), "Chemnitz": ("DE", 50.83, 12.92),
    "Cottbus": ("DE", 51.76, 14.33), "Dresden": ("DE", 51.05, 13.74), "Dörnigheim": ("DE", 50.13, 8.84),
    "Esslingen": ("DE", 48.74, 9.31), "Göttingen": ("DE", 51.54, 9.93), "Görlitz": ("DE", 51.15, 14.99),
    "Halle": ("DE", 51.48, 11.97), "Istanbul": ("TR", 41.01, 28.98), "Jena": ("DE", 50.93, 11.59),
    "Koblenz": ("DE", 50.36, 7.59), "Kolkwitz": ("DE", 51.75, 14.25), "Kraftsdorf": ("DE", 50.88, 12.02),
    "Leipzig": ("DE", 51.34, 12.37), "Liberec": ("CZ", 50.77, 15.06), "Meißen": ("DE", 51.16, 13.47),
    "Moers": ("DE", 51.45, 6.63), "Nürnberg": ("DE", 49.45, 11.08), "Plovdiv": ("BG", 42.14, 24.75),
    "Poznan": ("PL", 52.41, 16.93), "Praha": ("CZ", 50.08, 14.44), "Prag": ("CZ", 50.08, 14.44),
    "Radebeul": ("DE", 51.10, 13.66), "Samorin": ("SK", 48.03, 17.31), "Schkeuditz": ("DE", 51.40, 12.22),
    "Schwerin": ("DE", 53.63, 11.41), "Shanghai": ("CN", 31.23, 121.47), "Spremberg": ("DE", 51.57, 14.38),
    "Stuttgart": ("DE", 48.78, 9.18), "Tauberbischofsheim": ("DE", 49.62, 9.66), "Tbilisi": ("GE", 41.72, 44.79),
    "Tiflis": ("GE", 41.72, 44.79), "Torino": ("IT", 45.07, 7.69), "Turin": ("IT", 45.07, 7.69),
    "Udine": ("IT", 46.06, 13.24), "Weimar": ("DE", 50.98, 11.33), "Weinheim": ("DE", 49.55, 8.67),
    "Winsen": ("DE", 53.36, 10.21), "Wroclaw": ("PL", 51.11, 17.04), "Zagreb": ("HR", 45.81, 15.98),
}
MONATE = "Januar Februar März April Mai Juni Juli August September Oktober November Dezember".split()


def ort(city):
    """'Antony Paris' / 'Leipzig-Mölkau' / 'Winsen (Luhe)' → Eintrag aus ORTE (oder None)."""
    for w in re.split(r"[\s/()-]+", city or ""):
        if w in ORTE:
            return w, ORTE[w]
    return None, None


def km(a, b):
    from math import radians, sin, cos, asin, sqrt
    (la1, lo1), (la2, lo2) = (map(radians, a), map(radians, b))
    h = sin((la2 - la1) / 2) ** 2 + cos(la1) * cos(la2) * sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371 * asin(sqrt(h))


def fecht_typ(s):
    """Augenzwinkernder 'Fecht-Typ' wie Spotifys Hörer-Typ: die auffälligste Zahl des Jahres gewinnt."""
    # Typen, die schon eine eigene Karte haben (Weltenbummlerin, Nervenstärke, Podest), stehen nicht mehr zur Wahl (Nutzer 26.12.2026)
    n = max(s["bouts"], 1)
    gold_team = [m for m in s["medals"] if m.get("team") and m.get("place") == 1]
    dm = gold_team and all(m["name"].startswith("Deutsche") for m in gold_team)
    klassen = [k for k in ("U20", "U23", "Senioren") if any(k in m["name"] for m in gold_team)]
    gold_team_text = f'{len(gold_team)}× {"Deutsche Meisterin" if dm else "Gold"} mit der Mannschaft' \
        + (f' ({" und ".join(klassen)})' if klassen else '')
    cand = [
        (s["wins"] / n * 1.4, "Die Siegerin", f'{round(100 * s["wins"] / n)} % ihrer Gefechte gewonnen'),
        (len(gold_team) * .6, "Die Teamplayerin", gold_team_text),
        (s["hits_for"] / max(s["hits_against"], 1) * .8, "Die Treffsichere",
         f'{s["hits_for"]} Treffer gesetzt, nur {s["hits_against"]} kassiert'),
    ]
    _, title, why = max(cand, key=lambda c: c[0])
    return {"title": title, "why": why}


def story(state, history, jahr, bouts):
    """Kennzahlen für die Story-Karten: Reise, Treffer, Gegnerinnen, knappe Siege, Medaillen, Ranglisten, Monate."""
    y = str(jahr)
    sc = [b for b in bouts if re.fullmatch(r"\d+:\d+", str(b.get("score", "")))]
    pts = [tuple(int(x) for x in b["score"].split(":")) for b in sc]
    # Turniere: Einzel und Mannschaft am selben Ort/Tag zählen einmal
    res = sorted((r for r in state.get("results", []) if r["date"].startswith(y)), key=lambda r: r["date"])
    trips = {}
    for r in res:
        key = (r["date"], (r.get("city") or r.get("name") or "?").split()[0])
        trips.setdefault(key, {"date": r["date"], "name": re.sub(r" (Mannschaft|Einzel)$", "", r.get("name", "")), "city": r.get("city", "")})
    trips = list(trips.values())
    stops, countries = [], []
    for t in trips:
        name, o = ort(t["city"])
        if o:
            t.update(city=name, country=o[0], lat=o[1], lon=o[2])
            stops.append((o[1], o[2]))
            if o[0] not in countries:
                countries.append(o[0])
    legs = round(sum(km(a, b) for a, b in zip(stops, stops[1:])))
    far = max((t for t in trips if "lat" in t), key=lambda t: km((t["lat"], t["lon"]), (50.1, 9.7)), default=None)

    opp = {}
    for b in bouts:
        if not b.get("opponent"):
            continue
        o = opp.setdefault(b["opponent"], {"name": b["opponent"], "nat": b.get("nat", ""), "w": 0, "l": 0})
        o["w" if b["win"] else "l"] += 1
    top_opp = max(opp.values(), key=lambda o: (o["w"] + o["l"], o["w"]), default=None)
    months = [[0, 0] for _ in range(12)]
    for b in bouts:
        m = months[int(b["date"][5:7]) - 1]
        m[0] += bool(b["win"]); m[1] += 1
    best_m = max(range(12), key=lambda i: (months[i][0], months[i][0] / max(months[i][1], 1)))

    def trend(source):
        h = sorted((r["date"], int(r["rank"])) for r in history if r["source"] == source and r["rank"])
        before = [r for d, r in h if d < y]
        year = [r for d, r in h if d.startswith(y)]
        return year and {"start": (before or year)[-1 if before else 0], "best": min(year), "end": year[-1]}

    s = {
        "bouts": len(bouts), "wins": sum(bool(b["win"]) for b in bouts),
        "hits_for": sum(a for a, _ in pts), "hits_against": sum(b for _, b in pts),
        "close_wins": sum(1 for b, (a, c) in zip(sc, pts) if b["win"] and a - c == 1),
        "close_losses": sum(1 for b, (a, c) in zip(sc, pts) if not b["win"] and c - a == 1),
        "nations": len({b.get("nat") for b in bouts if b.get("nat")}), "opponents": len(opp),
        "top_opponent": top_opp,
        "trips": trips, "countries": countries, "km": legs,
        "farthest": far and {k: far[k] for k in ("city", "country", "name", "date")},
        "medals": [{"date": r["date"], "place": r["place"], "name": r.get("name", ""), "team": "Mannschaft" in r.get("name", "")}
                   for r in sorted((r for r in res if r.get("place") and r["place"] <= 3), key=lambda r: (r["place"], r["date"]))],
        "months": months, "best_month": {"name": MONATE[best_m], "wins": months[best_m][0], "bouts": months[best_m][1]},
        "fie": trend("FIE"), "dfb": trend("DFB"),
    }
    s["type"] = fecht_typ(s)
    return s


def silvester_news(feed, jahr, base):
    """News-Eintrag zur Silvesterseite vorn in den Feed; zweiter Aufruf ändert nichts (False)."""
    url = f"{base}silvester.html?jahr={jahr}"
    if any(c.get("url") == url for c in feed):
        return feed, False
    return [{"date": f"{jahr}-12-31", "text": f"Ellas Fecht-Jahr {jahr}: Die Jahresbilanz ist da!", "url": url}] + feed, True


def bilanz_jahr(heute, silvester=False):
    """Startet GitHub den Silvesterlauf erst nach Mitternacht, gilt weiter das alte Jahr."""
    return heute.year - (silvester and heute.month == 1)


if __name__ == "__main__":
    # python jahresbilanz.py [Jahr]          Bilanz berechnen und speichern (Vorschau)
    # python jahresbilanz.py --silvester     wie oben fürs aktuelle Jahr + News + Benachrichtigungstext (silvester.yml)
    silvester = "--silvester" in sys.argv
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    jahr = int(args[0]) if args else bilanz_jahr(date.today(), silvester)
    load = lambda n: json.loads((DATA / n).read_text(encoding="utf-8"))
    with open(DATA / "history.csv", encoding="utf-8") as f:
        history = list(csv.DictReader(f))
    out = DATA / "jahresbilanz.json"
    alle = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}
    nat = load("gefechte_national.json") if (DATA / "gefechte_national.json").exists() else None
    alle[str(jahr)] = bilanz(load("state.json"), load("laufbahn.json"), history, jahr, nat)
    out.write_text(json.dumps(alle, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(alle[str(jahr)], ensure_ascii=False, indent=1))
    if silvester:
        from turniertag import DASHBOARD
        feed, neu = silvester_news(load("changes.json"), jahr, DASHBOARD)
        (DATA / "changes.json").write_text(json.dumps(feed, ensure_ascii=False, indent=1), encoding="utf-8")
        # Benachrichtigung nur beim ersten Lauf (der News-Eintrag ist zugleich der Merker)
        if neu and os.environ.get("GITHUB_OUTPUT"):
            b, link = alle[str(jahr)], feed[0]["url"]
            n, w = b["bouts"] + b.get("nat_bouts", 0), b["wins"] + b.get("nat_wins", 0)
            push = f"{w} von {n} Gefechten gewonnen. Prost auf {jahr + 1}!"
            body = f"Ellas Fecht-Jahr {jahr}: Die Jahresbilanz ist da!\n\n{link}\n\nDashboard: {DASHBOARD}"
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
                delim = f"EOF_{secrets.token_hex(16)}"
                f.write(f"send=true\nlink={link}\npush={push}\nbody<<{delim}\n{body}\n{delim}\n")
