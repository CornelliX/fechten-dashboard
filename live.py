"""Turniertag live: Soll gerade alle 15 Minuten aktualisiert werden? (Workflow „Turnier live“, live.yml)

Live-Fenster: an jedem Wettkampftag Ellas (Einzel; Team nur, wenn sie im Team gemeldet ist) ab Startzeit
(Event-Feld times, deutsche Zeit; ohne Startzeit 8 Uhr) höchstens 9 Stunden lang. An Einzeltagen endet das
Fenster vorher, sobald Ella ausgeschieden ist (ella_out). Danach gilt wieder der normale Rhythmus (daily.yml).

Aufruf: python live.py [--cron] → schreibt live=true/false nach $GITHUB_OUTPUT und gibt den Grund aus.
Mit --cron (geplanter Lauf) nichts tun, wenn state.json jünger als 20 Minuten ist: Dann läuft die
Kette der Selbstneustarts schon, ein zweiter Strang soll nicht entstehen.
Die Regeln für „ausgeschieden“ stehen gleichlautend in docs/index.html (ellaOut).
"""
import json
import os
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
BERLIN = ZoneInfo("Europe/Berlin")
WINDOW = timedelta(hours=9)
LEAD = timedelta(minutes=15)  # kurz vor dem Start schon einmal schauen (Pool-Einteilung, Uhrzeiten)
DEFAULT_START = "08:00"
CHAIN = timedelta(minutes=20)


def _days(start, end):
    d, e = date.fromisoformat(start), date.fromisoformat(end or start)
    while d <= e:
        yield d.isoformat()
        d += timedelta(days=1)


def ella_plan(e):
    """Wie ellaPlan() in index.html: {"einzel": [...], "team": [...]} oder None (nicht gemeldet)."""
    st = str(e.get("status") or "")
    if not (e.get("entered") or st.startswith("Gemeldet")):
        return None
    in_team = bool(e.get("team")) or e.get("team_entered") is True or bool(re.search("Team|Mannschaft", st))
    if e.get("source") == "FIE":
        return {"einzel": list(e.get("ella_days") or []), "team": list(e.get("team_days") or []) if in_team else []}
    einzel = sorted(e.get("days") or [])
    team = sorted(e.get("team_days") or [])
    if not einzel and not team:
        einzel = list(_days(e["date"], e.get("end")))
    return {"einzel": einzel, "team": team}


def is_ko(score):
    """K.-o.-Gefecht: mehr als 5 Treffer auf einer Seite (Vorrunde geht nur bis 5)."""
    return any(x.isdigit() and int(x) > 5 for x in str(score).split(":"))


def tournament_bouts(state, e):
    end = e.get("end") or e["date"]
    return [b for b in state.get("bouts", []) if e["date"] <= str(b.get("date")) <= end]


def ella_result(state, e):
    end = e.get("end") or e["date"]
    return next((r for r in state.get("results", []) if e["date"] <= str(r.get("date")) <= end and r.get("place")), None)


def ella_out(state, e, today):
    """Ist Ella im Einzel dieses Turniers ausgeschieden? Platzierung liegt vor, im K.-o. verloren oder für den
    zweiten Einzeltag nicht qualifiziert."""
    if ella_result(state, e) or e.get("out"):
        return True
    if any(not b.get("win") and is_ko(b.get("score")) for b in tournament_bouts(state, e)):
        return True
    plan = ella_plan(e) or {"einzel": []}
    return e.get("qualified") is False and today in plan["einzel"][1:]


def windows(e):
    """[(Turniertag, Art, Beginn, Ende)] in deutscher Zeit."""
    plan = ella_plan(e)
    if not plan:
        return []
    out = []
    for kind in ("einzel", "team"):
        for d in plan[kind]:
            t = (e.get("times") or {}).get(d) or f"{d}T{e.get('start') or DEFAULT_START}"
            try:
                start = datetime.fromisoformat(t).replace(tzinfo=BERLIN)
            except ValueError:
                start = datetime.fromisoformat(f"{d}T{DEFAULT_START}").replace(tzinfo=BERLIN)
            out.append((d, kind, start - LEAD, start + WINDOW))
    return out


def live_now(state, now):
    """(True, Grund) wenn jetzt ein Live-Fenster offen ist, sonst (False, Grund)."""
    today = now.astimezone(BERLIN).date().isoformat()
    for e in state.get("events", []):
        for day, kind, begin, end in windows(e):
            if not begin <= now <= end:
                continue
            if kind == "einzel" and ella_out(state, e, day):
                continue
            return True, f"{e['name']}: {kind} {day}, live bis {end:%H:%M} Uhr"
    return False, f"kein Live-Fenster ({today})"


def chain_running(state, now, cron):
    """Geplanter Lauf, aber die Kette hat gerade erst aktualisiert?"""
    try:
        return cron and now - datetime.fromisoformat(state["updated"]) < CHAIN
    except (KeyError, ValueError):
        return False


def main():
    state = json.loads((ROOT / "docs" / "data" / "state.json").read_text(encoding="utf-8"))
    now = datetime.now(BERLIN)
    live, why = live_now(state, now)
    if live and chain_running(state, now, "--cron" in sys.argv):
        live, why = False, "Kette läuft schon (letzte Aktualisierung vor weniger als 20 Minuten)"
    print(("LIVE: " if live else "Nichts zu tun: ") + why)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
            fh.write(f"live={'true' if live else 'false'}\n")


if __name__ == "__main__":
    main()
