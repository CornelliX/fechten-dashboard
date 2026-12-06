"""Ellas Einzelgefechte direkt aus Ophardt-Turnierprotokollen (PDF) lesen:
python ophardt_gefechte.py <Ordner mit PDFs> [Ausgabe.json]

Liest Vorrunden-/Zwischenrunden-Tabellen (Runden-Matrix) und K.-o.-Tableaus aus den Protokoll-PDFs,
wie Ophardt sie erzeugt (iText). Braucht pdftotext (poppler-utils).
Dateinamen wie im Ordner "Fechten": "JJJJ-MM-TT Ort - Turnier - Florett Damen U17 Einzel.pdf".

Ergebnis je PDF: {"file", "date", "city", "name", "category", "pools": [...], "de": [...], "ok": bool, "problems": [...]}
"""
import html
import json
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

ME = "ella gamke"  # norm("GAMKE Ella")
CELL = re.compile(r"^(V\d*|D?\d+)$")
NATION = re.compile(r"^[A-Z]{3}$")
PHASES = re.compile(r"^\s*(Vorrunde|\d\. Zwischenrunde|Zwischenrunde|Endrunde|Finalrunde|Hoffnungsrunde)\s*$")


def norm(name):
    n = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return " ".join(sorted(re.findall(r"[a-z]+", n)))


def pdftext(pdf, *args):
    return subprocess.run(["pdftotext", *args, str(pdf), "-"], capture_output=True, text=True).stdout


def cell_score(c, win_default):
    """'V' / 'V5' → (True, 5); 'D3' / '3' → (False, 3)."""
    if c.startswith("V"):
        return True, int(c[1:]) if len(c) > 1 else win_default
    return False, int(c.lstrip("D"))


# ---------- Runden (Pools) ----------

def parse_pools(text):
    """Alle Runden-Matrizen, in denen Ella steht. Gibt Liste von {"phase", "bouts": [...]} zurück."""
    lines = text.splitlines()
    phase, out, seen = "Vorrunde", [], set()
    i = 0
    while i < len(lines):
        ln = lines[i]
        m = PHASES.match(ln)
        if m:
            phase = m.group(1)
        toks = ln.split()
        if "Nr." in toks and "V" in toks and "TD" in toks:
            k = toks.index("Nr.")
            nums = []
            for t in toks[k + 1:]:
                if t.isdigit():
                    nums.append(int(t))
                else:
                    break
            n = len(nums)
            if n >= 3 and nums == list(range(1, n + 1)):
                rows, j = [], i + 1
                while j < len(lines) and len(rows) < n:
                    r = parse_pool_row(lines[j], len(rows) + 1, n)
                    if r:
                        rows.append(r)
                    elif len(lines[j].split()) > 2 or any(c.isdigit() for c in lines[j]):
                        break  # keine Tabellenzeile mehr (umbrochene Vornamen wie "Xenia" werden übersprungen)
                    j += 1
                if len(rows) == n:
                    key = (phase, tuple(sorted(norm(r[0]) for r in rows)))
                    me = [ix for ix, r in enumerate(rows) if norm(r[0]) == ME]
                    if me and key not in seen:
                        seen.add(key)
                        pb = pool_bouts(rows, me[0])
                        out.append({"phase": phase, "bouts": pb, "v": rows[me[0]][3],
                                    "td": rows[me[0]][4], "tr": rows[me[0]][5],
                                    "check": sum(1 for b in pb if b.get("win")) == rows[me[0]][3]})
                i = j
                continue
        i += 1
    return out


def parse_pool_row(line, nr, n):
    """'GAMKE Ella   GER TV Markkleeberg   2 D1 V5 V5 V5 D1 3 17 13 0.600 4 3.' → (Name, Nation, [Zellen])."""
    toks = line.split()
    for k in range(len(toks) - n, 0, -1):
        if toks[k] == str(nr) and all(CELL.match(t) or t in ("A", "E", "-") for t in toks[k + 1:k + n]) \
                and k + n + 3 < len(toks) and toks[k + n].isdigit() and toks[k + n + 1].isdigit() \
                and toks[k + n + 2].isdigit() and re.match(r"^-?\d+[.,]\d+$", toks[k + n + 3]):
            head = toks[:k]
            # Nation: erstes Kürzel ab dem 3. Wort ("VON SCHEVEN Nola GER …", "OPP Lisa GER …")
            ni = next((i for i, t in enumerate(head) if i >= 2 and NATION.match(t)), None)
            nat = head[ni] if ni is not None else None
            name_toks = head[:ni] if ni is not None else head
            return " ".join(name_toks), nat, toks[k + 1:k + n], int(toks[k + n]), int(toks[k + n + 1]), int(toks[k + n + 2])
    return None


def pool_bouts(rows, me):
    res = []
    mine = rows[me][2]
    for j, (name, nat, cells, *_) in enumerate(rows):
        if j == me:
            continue
        c_me = mine[j if j < me else j - 1]
        c_op = cells[me if me < j else me - 1]
        if not (CELL.match(c_me) and CELL.match(c_op)):
            res.append({"opponent": name, "nat": nat, "skip": f"{c_me}/{c_op}"})
            continue
        w1, s1 = cell_score(c_me, 5)
        w2, s2 = cell_score(c_op, 5)
        if w1 == w2:
            res.append({"opponent": name, "nat": nat, "skip": f"{c_me}/{c_op}"})
            continue
        res.append({"opponent": name, "nat": nat, "win": w1, "score": f"{s1}:{s2}"})
    return res


def parse_pools_bbox(pdf):
    """Runden-Matrizen über Wortpositionen lesen (robust bei leeren Zellen und umbrochenen Zeilen)."""
    out, phase = [], "Vorrunde"
    for ws in words_by_page(pdf):
        lines = {}
        for w in ws:
            lines.setdefault(round(w[1] / 2.5), []).append(w)
        for k in sorted(lines):
            txt = " ".join(w[4] for w in sorted(lines[k], key=lambda w: w[0]))
            if PHASES.match(txt):
                phase = PHASES.match(txt).group(1)
        for h in (w for w in ws if w[4] == "Nr."):
            same = sorted((w for w in ws if abs(w[1] - h[1]) < 2 and w[0] > h[0]), key=lambda w: w[0])
            cols = []
            for w in same:
                if w[4] == str(len(cols) + 1):
                    cols.append((w[0] + w[2]) / 2)
                else:
                    break
            n = len(cols)
            if n < 3 or len(same) <= n or same[n][4] != "V":
                continue
            vx = (same[n][0] + same[n][2]) / 2
            natw = [w for w in ws if w[4] == "Nation" and abs(w[1] - h[1]) < 2]
            nat_x = natw[0][0] - 60 if natw else None
            step = cols[1] - cols[0]
            rows = {}
            below = sorted((w for w in ws if h[1] + 4 < w[1] < h[1] + 4 + (n + 2) * 16), key=lambda w: (w[1], w[0]))
            for w in below:  # Zeilennummer in der Nr.-Spalte
                if abs(w[2] - h[2]) < step and w[4].isdigit() and 1 <= int(w[4]) <= n and int(w[4]) not in rows \
                        and w[0] > (nat_x or 0):
                    rows[int(w[4])] = w[1]
            if sorted(rows) != list(range(1, n + 1)):
                continue
            table = []
            for r in range(1, n + 1):
                y = rows[r]
                rw = [w for w in ws if abs(w[1] - y) < 2.5]
                cells = {}
                for c, cx in enumerate(cols, 1):
                    hit = [w for w in rw if abs((w[0] + w[2]) / 2 - cx) < step / 2]
                    cells[c] = hit[0][4] if hit else None
                vv = [w for w in rw if abs((w[0] + w[2]) / 2 - vx) < step / 2]
                after = [w[4] for w in sorted(rw, key=lambda w: w[0]) if w[0] > vx + step / 2 and w[4].lstrip("-").isdigit()]
                left = sorted((w for w in ws if abs(w[1] - y) < 2.5 and w[2] < h[0] - 2), key=lambda w: w[0])
                lt = [w[4] for w in left]
                ni = next((i for i, t in enumerate(lt) if i >= 2 and NATION.match(t)), None)
                nat = lt[ni] if ni is not None else None
                name = " ".join(lt[:ni] if ni is not None else lt)
                table.append((name, nat, cells, int(vv[0][4]) if vv and vv[0][4].isdigit() else None,
                              *([int(after[0]), int(after[1])] if len(after) >= 2 else [None, None])))
            me = [i for i, t in enumerate(table) if norm(t[0]) == ME]
            if not me:
                continue
            i = me[0]
            bouts = []
            for j, (name, nat, cells, *_) in enumerate(table):
                if j == i:
                    continue
                a, b = table[i][2].get(j + 1), cells.get(i + 1)
                if not (a and b and CELL.match(a) and CELL.match(b)) or a.startswith("V") == b.startswith("V"):
                    bouts.append({"opponent": name, "nat": nat, "skip": f"{a}/{b}"})
                    continue
                w1, s1 = cell_score(a, 5)
                w2, s2 = cell_score(b, 5)
                bouts.append({"opponent": name, "nat": nat, "win": w1, "score": f"{s1}:{s2}"})
            wins = sum(1 for b in bouts if b.get("win"))
            out.append({"phase": phase, "bouts": bouts, "v": table[i][3], "td": table[i][4], "tr": table[i][5],
                        "check": wins == table[i][3],
                        "key": tuple(sorted(norm(t[0]) for t in table))})
    return out


# ---------- K.-o.-Tableau ----------

def words_by_page(pdf):
    xml = pdftext(pdf, "-bbox")
    pages = []
    for pg in re.split(r"<page ", xml)[1:]:
        ws = [(float(a), float(b), float(c), float(d), html.unescape(t)) for a, b, c, d, t in
              re.findall(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>', pg)]
        pages.append(ws)
    return pages


ROUND = re.compile(r"^(\d+)er$")
SPECIAL = ("Halbfinale", "Finale", "Viertelfinale", "Achtelfinale")


def headers(ws):
    """Spaltenköpfe 'x | 128er Tableau', 'I | Halbfinale', 'K | Finale' → [(x_start, Runde)]."""
    bars = [w for w in ws if w[4] == "|"]
    hs = []
    for b in bars:
        nxt = sorted((w for w in ws if abs(w[1] - b[1]) < 2 and w[0] > b[2] and w[0] - b[2] < 8), key=lambda w: w[0])
        if not nxt:
            continue
        t = nxt[0][4]
        m = ROUND.match(t)
        if m:
            rnd = f"{m.group(1)}er Tableau"
        elif t in SPECIAL:
            rnd = t
        elif t == "Hoffnungslauf":
            after = sorted((w for w in ws if abs(w[1] - b[1]) < 2 and w[0] > nxt[0][2]), key=lambda w: w[0])
            rnd = f"Hoffnungslauf {after[0][4]}" if after and re.match(r"^\d+-\d+$", after[0][4]) else t
        else:
            continue
        letter = [w for w in ws if abs(w[1] - b[1]) < 2 and w[2] <= b[0] and b[0] - w[2] < 6]
        hs.append(((letter[0][0] if letter else b[0]) - 4, b[1], rnd))
    if not hs:
        return []
    y = min(h[1] for h in hs)
    return sorted((x, r) for x, yy, r in hs if abs(yy - y) < 3)


def lines_in(ws, x0, x1, ytop):
    sel = sorted((w for w in ws if x0 <= w[0] < x1 and w[1] > ytop + 8), key=lambda w: (w[1], w[0]))
    lines = []
    for w in sel:
        if lines and abs(lines[-1][0] - w[1]) < 2.5:
            lines[-1][1].append(w)
        else:
            lines.append([w[1], [w]])
    return [(y, sorted(ws_, key=lambda w: w[0])) for y, ws_ in lines]


def parse_entry_lines(lines, same_line=False):
    """Einträge einer Tableau-Spalte: [(y, Name, Nation, Ergebnis-Token)]."""
    entries = []
    for idx, (y, ws) in enumerate(lines):
        toks = [w[4] for w in ws]
        if "Freilos" in " ".join(toks):
            entries.append((y, "Freilos", None, None))
            continue
        t = toks[1:] if toks and toks[0].isdigit() else toks
        if t and not NATION.match(t[0]) and same_line:
            # Name, Nation und Ergebnis in einer Zeile: "SIMKOVA Anna (40)  CZE  6"
            for i in range(2, len(t)):
                rest = t[i + 1:]
                if NATION.match(t[i]) and len(rest) <= 2 and all(x in ("V", "D") or x.isdigit() for x in rest) \
                        and re.match(r"^[A-ZÄÖÜ][A-ZÄÖÜß'\-]+$", t[0]) and t[0] not in ("Bahn", "R:"):
                    name = " ".join(x for x in t[:i] if not re.match(r"^\(\d+\)$", x))
                    entries.append((y, name, t[i], rest))
                    break
            continue
        if not t or not NATION.match(t[0]):
            continue
        rest = t[1:]
        if not all(x in ("V", "D") or x.isdigit() for x in rest) or len(rest) > 2:
            continue
        # Name: nächste Zeile darüber (höchstens ~14 pt), die wie "NACHNAME Vorname" aussieht
        name = None
        for yy, ws2 in reversed(lines[:idx]):
            if y - yy > 16:
                break
            tt = [w[4] for w in ws2]
            tt = tt[1:] if tt and tt[0].isdigit() else tt
            if tt and tt[0] not in ("Bahn", "R:") and re.match(r"^[A-ZÄÖÜß'\-]{2,}", tt[0]) and len(tt) >= 2 \
                    and not NATION.match(tt[0]) or (tt and len(tt) >= 2 and re.match(r"^[A-ZÄÖÜ][A-ZÄÖÜß'\-]+$", tt[0])
                                                    and tt[1][:1].isupper() and tt[0] not in ("Bahn", "R:")):
                name = " ".join(x for x in tt if not re.match(r"^\(\d+\)$", x))
                break
        entries.append((y, name, t[0], rest))
    return entries


def pair_ok(a, b):
    """Passt das Paar zu einem Gefecht? (eine Siegerin + eine Verliererin, oder Freilos)"""
    if a[1] == "Freilos" or b[1] == "Freilos":
        return a[1] != b[1]
    ra, rb = a[3] or [], b[3] or []
    if not ra and not rb:
        return True  # Ergebnis steht erst in der nächsten Spalte
    return bool(ra and rb) and (ra[0] == "V") != (rb[0] == "V")


def pair_offset(ents):
    """Beginnt die Spalte auf dieser Seite mitten in einem Paar? Versatz 0 oder 1 je nach stimmigeren Paaren."""
    score = lambda off: sum(pair_ok(ents[i], ents[i + 1]) for i in range(off, len(ents) - 1, 2)) \
        - sum(not pair_ok(ents[i], ents[i + 1]) for i in range(off, len(ents) - 1, 2))
    return 0 if score(0) >= score(1) else 1


def parse_de(pdf, win_default):
    """Erst Standard-Layout; nur wenn das Lücken lässt, auch "Name Nation Ergebnis" in einer Zeile zulassen."""
    a = _parse_de(pdf, win_default, False)
    if not a[1]:
        return a
    b = _parse_de(pdf, win_default, True)
    return b if len(b[1]) < len(a[1]) else a


def _parse_de(pdf, win_default, same_line):
    bouts, problems, seen = [], [], set()
    for ws in words_by_page(pdf):
        hs = headers(ws)
        if not hs:
            continue
        ytop = min(w[1] for w in ws if w[4] == "|")
        for i, (x0, rnd) in enumerate(hs):
            x1 = hs[i + 1][0] if i + 1 < len(hs) else 10_000
            ents = parse_entry_lines(lines_in(ws, x0, x1, ytop), same_line)
            off = pair_offset(ents)
            for k, e in enumerate(ents):
                if not e[1] or norm(e[1]) != ME:
                    continue
                if rnd in seen:
                    continue
                pk = ((k - off) ^ 1) + off  # Partner im Paar (0,1), (2,3) … bzw. um eins verschoben
                if not 0 <= pk < len(ents) or not pair_ok(e, ents[pk]):
                    alt = 2 * k - pk  # anderer Nachbar (Seitenumbruch mitten im Tableau)
                    if 0 <= alt < len(ents) and pair_ok(e, ents[alt]):
                        pk = alt
                if not 0 <= pk < len(ents):
                    problems.append(f"{rnd}: kein Partner gefunden")
                    continue
                p = ents[pk]
                if p[1] == "Freilos":
                    seen.add(rnd)
                    bouts.append({"phase": rnd, "bye": True})
                    continue
                a, b = e[3] or [], p[3] or []
                if not a or not b or (a[0] == "V") == (b[0] == "V") \
                        or not (b if a[0] == "V" else a)[-1].isdigit():
                    problems.append(f"{rnd}: Ergebnis unklar ({' '.join(a)} / {' '.join(b)}) gegen {p[1]}")
                    continue
                seen.add(rnd)
                win = a[0] == "V"
                ws_, ls_ = (a, b) if win else (b, a)
                wscore = int(ws_[1]) if len(ws_) > 1 else win_default
                lscore = int(ls_[-1]) if ls_[-1].isdigit() else -1
                if lscore >= wscore:
                    problems.append(f"{rnd}: Siegerin {wscore} ≤ Verliererin {lscore}?")
                s = f"{wscore}:{lscore}" if win else f"{lscore}:{wscore}"
                bouts.append({"phase": rnd, "opponent": p[1], "nat": p[2], "win": win, "score": s})
    def order(b):  # Hauptrunde absteigend, Hoffnungsläufe danach (9-12 vor 5-6), dann Halbfinale/Finale
        p = b["phase"]
        if p[0].isdigit():
            return -int(re.match(r"\d+", p).group())
        if p.startswith("Hoffnungslauf"):
            return -8 + 1 / int(re.search(r"(\d+)", p).group(1))  # 13-16 vor 9-12 vor 7-8 vor 5-6
        return {"Achtelfinale": -16, "Viertelfinale": -8, "Halbfinale": -4, "Finale": -2}[p]
    return sorted(bouts, key=order), problems


# ---------- Datei ----------

FNAME = re.compile(r"^(\d{4}-\d{2}-\d{2}) (.+?) - (.+) - ((?:Florett|Degen|Säbel) .+?)(?: \(.*\))?$")


def parse_file(pdf):
    m = FNAME.match(Path(pdf).stem)
    date, city, name, cat = m.groups() if m else (None, None, Path(pdf).stem, "")
    age = (re.search(r"U\d+", cat) or [None])[0]
    de_win = 10 if age and int(age[1:]) <= 13 else 15
    text = pdftext(pdf, "-layout")
    pools = parse_pools(text)
    # Ergänzend über Wortpositionen: Runden, die das Textlayout nicht sauber hergibt
    have = {frozenset(norm(b["opponent"]) for b in p["bouts"]) for p in pools}
    for p in parse_pools_bbox(pdf):
        opp = frozenset(norm(b["opponent"]) for b in p["bouts"])
        if p["check"] and opp not in have and not any(opp & h for h in have):
            have.add(opp)
            pools.append({"phase": p["phase"], "bouts": p["bouts"], "v": p["v"], "td": p["td"], "tr": p["tr"],
                          "check": True, "bbox": True})
    res = {"file": Path(pdf).name, "date": date, "city": city, "name": name, "category": cat,
           "pools": pools, "de": [], "problems": []}
    if "Team" not in cat:
        res["de"], res["problems"] = parse_de(pdf, de_win)
    res["ok"] = bool(res["pools"] or res["de"]) and not res["problems"]
    return res


if __name__ == "__main__":
    # Ganzer Ordner:   python ophardt_gefechte.py <PDF-Ordner> quellen/gefechte/ophardt_pdf.json  (schreibt die Datei neu)
    # Einzelne PDF(s): python ophardt_gefechte.py <neu.pdf> [...] quellen/gefechte/ophardt_pdf.json  (ergänzt bzw. ersetzt
    #                  nur diese Dateien; Nachtrag nach einem Turnier, danach python gefechte_import.py)
    *srcs, dest = [Path(a) for a in sys.argv[1:]] if len(sys.argv) > 2 else [Path(sys.argv[1]), Path("ophardt_gefechte.json")]
    if len(srcs) == 1 and srcs[0].is_dir():
        out = [parse_file(p) for p in sorted(srcs[0].rglob("*.pdf")) if FNAME.match(p.stem)]
    else:
        bad = [p.name for p in srcs if not FNAME.match(p.stem)]
        if bad:
            sys.exit(f"Dateiname passt nicht zum Schema 'JJJJ-MM-TT Ort - Turnier - Florett Damen <Klasse> Einzel.pdf': {bad}")
        new = [parse_file(p) for p in srcs]
        names = {r["file"] for r in new}
        old = json.loads(dest.read_text(encoding="utf-8")) if dest.exists() else []
        out = sorted([r for r in old if r["file"] not in names] + new, key=lambda r: (r["date"] or "", r["file"]))
    dest.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for r in out:
        nb = sum(1 for p in r["pools"] for b in p["bouts"] if "win" in b) + sum(1 for b in r["de"] if "win" in b)
        print(f"{'OK ' if r['ok'] else '!! '} {r['date']} {r['name'][:40]:40} {r['category'][:28]:28} {nb:3} Gefechte {r['problems']}")
