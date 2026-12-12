"""Nationale/regionale Einzelgefechte fürs Dashboard aufbereiten: python gefechte_import.py

Quellen (Ordner quellen/gefechte/):
- ophardt_pdf.json: automatisch aus den Ophardt-Protokoll-PDFs gelesen (ophardt_gefechte.py <PDF-Ordner> quellen/gefechte/ophardt_pdf.json)
- manuell.json: von Hand aus PDFs gelesen, die ophardt_gefechte.py nicht automatisch liest, plus Namenskorrekturen
Schreibt docs/data/gefechte_national.json. Das Dashboard zählt diese Gefechte mit den FIE-Gefechten
(state.json → opponents) zu einer Gesamtbilanz zusammen.

Regeln (Nutzer 06.12.2026):
- Nur Florett-Einzelgefechte (Vorrunde, Zwischenrunden, K.-o., Hoffnungsläufe). Freilose zählen nicht.
- Mannschaftswettbewerbe und Degen-Turniere zählen nicht (werden nur im Bericht genannt).
- Turniere, deren Gefechte schon als FIE-Gefechte im Dashboard stehen, werden nicht doppelt gezählt.
- Datum: bei Widerspruch gilt das geprüfte Datum aus manual.json (Ergebnisse), sonst das Datum der Ophardt-Biografie.
- International/national nach Ort (Nutzer 12.12.2026): Turniere außerhalb Deutschlands sind international (Feld
  "country" in manuell.json, Ophardt-Protokolle sind alle GER), in Deutschland nur eindeutig internationale
  (Weltcup, EM, WM). Das Feld "intl" im Turnier steuert die Aufteilung in Dashboard und Jahresbilanz.
"""
import json
import re
import unicodedata
from datetime import date
from pathlib import Path

ROOT = Path(__file__).parent
SRC = ROOT / "quellen" / "gefechte"
OUT = ROOT / "docs" / "data" / "gefechte_national.json"


def norm(name):
    """Namensschlüssel unabhängig von Reihenfolge, Groß-/Kleinschreibung und Akzenten."""
    n = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    return " ".join(sorted(re.findall(r"[a-z]+", n)))


def days(a, b):
    return abs((date.fromisoformat(a) - date.fromisoformat(b)).days)


def age_of(cat):
    m = re.search(r"U\d+(?:[+-]U\d+)?|Senior", cat or "")
    return (m.group(0) if m else "").replace("Senior", "Senioren")


INTL_NAME = re.compile(r"weltcup|world ?cup|welt|europameister|europe|world champ", re.I)


def is_intl(t):
    """International = im Ausland oder Weltcup/EM/WM (auch in Deutschland)."""
    return (t.get("country") or "GER") != "GER" or bool(INTL_NAME.search(t.get("name") or ""))


def merge_files(items):
    """Zwei PDFs eines Wettbewerbs (z. B. 'Vorrunde' und 'KO' als Ersatzausdruck) zu einem Turnier zusammenführen."""
    out = {}
    for t in items:
        k = (t["date"], t["name"], t["category"])
        if k in out:
            out[k]["pools"] += t.get("pools", [])
            out[k]["de"] += t.get("de", [])
            out[k]["files"].append(t["file"])
        else:
            out[k] = dict(t, pools=list(t.get("pools", [])), de=list(t.get("de", [])), files=[t["file"]])
    return list(out.values())


def build(pdf, manual_src, manual, laufbahn, fie_bouts):
    fix = manual_src.get("fix", {})
    hand = manual_src.get("turniere", [])
    files = {t["file"] for t in hand}
    raw = [t for t in pdf if t["file"] not in files] + hand  # von Hand gelesen ersetzt dieselbe Datei
    career = laufbahn.get("results", [])
    names = {r["event"]: r.get("name") or r["event"] for r in career}
    fie_dates = sorted({b["date"] for b in fie_bouts})
    res_hand = manual.get("results", [])

    tours, notes = [], []
    for t in sorted(merge_files(raw), key=lambda t: (t["date"], t["name"])):
        cat = t["category"]
        label = f"{t['date']} {t['name']} ({cat})"
        if "Team" in cat:
            notes.append(f"Mannschaft, nicht gezählt: {label}")
            continue
        if not cat.startswith("Florett"):
            n = sum(1 for p in t["pools"] for b in p["bouts"] if "win" in b) + sum(1 for b in t["de"] if "win" in b)
            notes.append(f"Degen, nicht in der Florett-Bilanz: {label}, {n} Gefechte")
            continue
        bouts = []
        for p in t["pools"]:
            for b in p["bouts"]:
                if "win" in b:
                    bouts.append(dict(b, phase=p["phase"], kind="pool"))
        for b in t["de"]:
            if "win" in b:
                bouts.append(dict(b, kind="de"))
        for b in bouts:
            f = fix.get(b["opponent"])
            if f:
                b.update(f)
        if not bouts:
            notes.append(f"Keine Gefechte lesbar: {label}")
            continue
        if any(t["date"] == d or 0 < (date.fromisoformat(d) - date.fromisoformat(t["date"])).days <= 3 for d in fie_dates):
            notes.append(f"Schon als FIE-Turnier erfasst, nicht doppelt gezählt: {label}")
            continue
        age = age_of(cat)
        name = names.get(t["name"], t["name"])
        # Ophardt-Biografie: Platzierung (gleiches Datum, Altersklasse, Einzel)
        cand = [r for r in career if r.get("weapon") == "Florett" and r.get("type") == "Einzel"
                and days(r["date"], t["date"]) <= 1 and (r["age"] in cat or r["age"] == "Senior" and "Senior" in cat)]
        d = t["date"]
        hand_rank = None
        # Handgepflegte Ergebnisse (manual.json) haben Vorrang beim Datum (z. B. Händel-Cup: Damen-Einzel am 2. Tag)
        for r in res_hand:
            if days(r["date"], d) <= 2 and r["date"] != d and set(norm(r["name"]).split()) <= set(norm(name).split()):
                notes.append(f"{name}: Datum {d} (Protokoll) → {r['date']} (Dashboard)")
                d = r["date"]
            if r["date"] == d and set(norm(r["name"]).split()) <= set(norm(name).split()) and r.get("place"):
                hand_rank = r["place"]
        e = {"date": d, "name": name, "city": t.get("city"), "age": age,
             "bouts": [{k: b[k] for k in ("phase", "kind", "opponent", "nat", "win", "score") if b.get(k) is not None}
                       for b in bouts]}
        if is_intl(t):
            e["intl"] = True
            e["country"] = t.get("country") or "GER"
        if len(cand) == 1 and cand[0].get("rank"):
            e["rank"] = cand[0]["rank"]
        elif hand_rank:
            e["rank"] = hand_rank
        tours.append(e)
    return tours, notes


def run():
    load = lambda p: json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    state = load(ROOT / "docs" / "data" / "state.json")
    fie = [dict(b, opponent=o["name"]) for o in state.get("opponents", []) for b in o.get("bouts", [])]
    pdf = load(SRC / "ophardt_pdf.json") or []
    tours, notes = build(pdf, load(SRC / "manuell.json"), load(ROOT / "manual.json"),
                         load(ROOT / "docs" / "data" / "laufbahn.json"), fie)
    return {"_hinweis": "Erzeugt von gefechte_import.py aus quellen/gefechte/. Nicht von Hand ändern.",
            "source": "Ophardt-Turnierprotokolle (PDF)", "imported": date.today().isoformat(),
            "tournaments": tours, "notes": notes}


if __name__ == "__main__":
    d = run()
    OUT.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    b = [x for t in d["tournaments"] for x in t["bouts"]]
    w = sum(x["win"] for x in b)
    print(f"{len(d['tournaments'])} Turniere, {len(b)} Gefechte, {w}:{len(b) - w}")
    print("\n".join(d["notes"]))
