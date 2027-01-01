#!/usr/bin/env python3
"""Ellas Fecht-Dashboard: holt FIE-Daten, mischt manual.json (Ophardt) ein,
erkennt Änderungen und schreibt docs/data/{state.json, changes.json, history.csv}.
Nur Standardbibliothek. Aufruf: python update.py"""
import csv
import html
import json
import os
import re
import secrets
import time
import unicodedata
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "docs" / "data"
FIE = "https://fie.org"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; fencing-dashboard/1.0)"}
TYPE_DE = {"World Cup": "Weltcup", "World Championship": "WM", "World Championships": "WM", "Zone Championships": "EM",
           "Satellite": "Satellite", "Grand Prix": "Grand Prix",
           "Coupe du Monde": "Weltcup", "Tournoi Satellite": "Satellite"}


# ---------- Abruf ----------

def get(url):
    time.sleep(1)  # höflich: ~15 Requests pro Lauf, einer pro Sekunde
    with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def nuxt_queries(html):
    """FIE ist eine Nuxt-App; die Seitendaten stecken devalue-serialisiert in __NUXT_DATA__.
    Liefert {json(queryKey): body} aller vue-query-Abfragen der Seite."""
    m = re.search(r'<script[^>]*id="__NUXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        raise ValueError("__NUXT_DATA__ fehlt, FIE-Seitenstruktur geändert?")
    arr, memo = json.loads(m.group(1)), {}
    wrappers = {"Reactive", "ShallowReactive", "Ref", "ShallowRef", "EmptyRef", "EmptyShallowRef", "NuxtError"}

    def r(i):
        if i < 0:  # devalue-Sonderwerte (undefined, NaN, ...)
            return None
        if i in memo:
            return memo[i]
        v = arr[i]
        if isinstance(v, list):
            if v and isinstance(v[0], str):  # devalue-Typen: ["Reactive", idx], ["Date", "..."], ["Set", ...]
                t, rest = v[0], v[1:]
                if t in wrappers:
                    memo[i] = r(rest[0]) if rest else None
                elif t == "Set":
                    memo[i] = [r(x) for x in rest]
                elif t in ("Map", "null"):
                    memo[i] = {str(r(k)) if t == "Map" else k: r(x) for k, x in zip(rest[::2], rest[1::2])}
                else:  # Date, RegExp, BigInt, ...: Literalwert
                    memo[i] = rest[0] if rest else None
                return memo[i]
            memo[i] = out = []
            out.extend(r(x) for x in v)
            return out
        if isinstance(v, dict):
            memo[i] = out = {}
            for k, x in v.items():
                out[k] = r(x)
            return out
        memo[i] = v
        return v

    root = r(0)
    return {json.dumps(q["queryKey"]): (q["state"].get("data") or {}).get("body")
            for q in root["state"]["$svue-query"]["queries"]}


def pick(queries, prefix):
    return next((v for k, v in queries.items() if k.startswith(prefix)), None)


def season_of(d):
    """FIE-Saison 2027 = 2026/27, Wechsel im August."""
    return d.year + 1 if d.month >= 8 else d.year


def fetch_ranking(cfg, season):
    q = urllib.parse.urlencode({"season": season, "weapon": cfg["weapon"], "gender": cfg["gender"],
                                "category": cfg["category"], "type": "I"})
    body = pick(nuxt_queries(get(f"{FIE}/athletes/detailed-ranking?{q}")), '["fencers", "detailed-ranking"')
    me = next((f for f in body["fencers"] if f["addrId"] == cfg["fie_id"]), None)
    raw = (me or {}).get("competitionPoints", {})
    comp_points = {k: float(v.strip("()")) for k, v in raw.items()}
    comps = {c["key"]: c for c in body.get("competitions", [])}
    # Welche Turniere mit wie vielen Punkten zählen; "(8.000)" = Streichergebnis
    breakdown = [{"key": k, "label": f"{event_de(comps[k]['name'])} {comps[k]['location']} {comps[k]['beginDate'][:4]}"
                  if k in comps else k, "points": comp_points[k], "counted": not v.startswith("(")}
                 for k, v in raw.items()]
    return {
        "rank": me and me["rank"],
        "points": me and float(me["points"]),
        "comp_points": comp_points,
        "breakdown": breakdown,
        "top_ger": [{"rank": f["rank"], "name": f["name"], "points": float(f["points"]), "id": f["addrId"]}
                    for f in body["fencers"] if f["countryCode"] == "GER"][:12],
    }


def fetch_profile(cfg):
    fid = cfg["fie_id"]
    qs = nuxt_queries(get(f"{FIE}/athletes/{fid}"))
    prof = pick(qs, f'["fencers", {fid}, null]')
    results = (pick(qs, f'["fencers", {fid}, "results"') or {}).get("items", [])
    bouts = pick(qs, f'["fencers", {fid}, "latest-bouts"') or []
    return {
        "rank": prof["rank"], "points": float(prof["points"]), "image": prof.get("image"),
        "born": str(prof.get("date") or "")[:4] or None, "hand": prof.get("hand"),
        "seasons": [{"season": s["season"], "rank": s["rank"], "points": float(s["point"])}
                    for s in prof.get("ranking", []) if s.get("category") == cfg["category"]],
        "results": [result_row(x, cfg["category"]) for x in results],
        "bouts": [{"date": b["date"][:10], "event": f"{event_de(b['name'])} {b['location']}",
                   "win": b["isWinner"], "score": f"{b['score']['fencer']}:{b['score']['opponent']}",
                   "opponent": " ".join(b["opponent"]["name"].split()), "nat": b["opponent"]["nationality"]}
                  for b in bouts],
    }


def result_row(x, cat):
    """FIE-Ergebnis -> Dashboard-Zeile. Senior-Schlüssel bleiben wie bisher, U20 bekommt ein Suffix."""
    name = f"{event_de(x['competitionType'])} {x['city']}" + (" (U20)" if cat == "J" else "")
    return {"key": f"fie-{x['season']}-{x['competitionId']}" + ("-J" if cat == "J" else ""), "date": x["date"],
            "name": name, "city": x["city"], "place": x["place"], "season": x["season"],
            "competition_id": x["competitionId"], "category": cat, "source": "FIE"}


def fetch_results(cfg, season, back=1):
    """Ergebnisse dieser und der letzten `back` Saisons, Senior und U20 (alte bleiben im State erhalten)."""
    out = []
    for s in range(season, season - back - 1, -1):
        for cat in ("S", "J"):
            q = urllib.parse.urlencode({"category": cat, "season": s})
            items = json.loads(get(f"{FIE}/api/fie/fencer/{cfg['fie_id']}/results?{q}")).get("items", [])
            out += [result_row(x, cat) for x in items]
    return out


def fetch_field(season, competition_id):
    season, competition_id = int(season), int(competition_id)  # nur Zahlen in die URL
    return json.loads(get(f"{FIE}/api/fie/competition/{season}/{competition_id}")).get("fencerCount")


def event_de(name):
    """FIE-Wettkampfnamen (oft französisch) kurz auf Deutsch."""
    n = " ".join(name.split())
    if n.startswith("Championnats"):
        return "EM" if "Europe" in n else "WM" if "Monde" in n else n
    return next((v for k, v in TYPE_DE.items() if k.lower() == n.lower()), n)  # "Coupe du monde" == "Coupe du Monde"


def parse_opponents(items, fid):
    """Bilanz je Gegnerin aus den Einzelgefechten (FIE-'victories' zählt aus Sicht der Gegnerin)."""
    rows = []
    for o in items:
        bouts = []
        for e in o.get("events", []):
            me, other = (e["fencer1"], e["fencer2"]) if e["fencer1"].get("id") == fid else (e["fencer2"], e["fencer1"])
            bouts.append({"date": e["date"][:10], "win": bool(me.get("isWinner")),
                          "score": f"{me.get('score')}:{other.get('score')}",
                          "event": f"{event_de(e['name'])} {e['location']}" + (" (U20)" if e.get("category") == "J" else "")})
        if bouts:
            rows.append(opp_row(o["id"], o["name"], (o.get("flag") or "").upper(), bouts))
    return sort_opponents(rows)


def opp_row(oid, name, nat, bouts):
    """Zeile der Gefechtsbilanz je Gegnerin; alle Gefechte, neueste zuerst (für die Jahresbilanz)."""
    # gleicher Tag: K.-o.-Gefecht (über 5 Treffer) kam nach der Vorrunde
    bouts = sorted(bouts, key=lambda b: (b["date"], any(x.isdigit() and int(x) > 5 for x in b["score"].split(":"))), reverse=True)
    wins = sum(b["win"] for b in bouts)
    return {"id": oid, "name": " ".join(name.split()), "nat": nat, "wins": wins, "losses": len(bouts) - wins,
            "last": bouts[0], "bouts": bouts}


def sort_opponents(rows):
    return sorted(rows, key=lambda r: (r["wins"] + r["losses"], r["last"]["date"]), reverse=True)  # häufigste, dann jüngste


def opp_key(name):
    """Gegnerin unabhängig von Schreibweise/Reihenfolge der Namen (wie oppKey in index.html)."""
    return " ".join(sorted(_fold(name).replace("ß", "ss").replace("-", " ").split()))


def merge_latest_bouts(opponents, bouts, old_opponents=()):
    """Die FIE-Gegnerinnen-Liste (opponents) hinkt den "letzten Gefechten" des Profils (latest-bouts) oft Tage
    hinterher (Shanghai 11.12.2026: in "Letzte Gefechte", aber nicht in der Gefechtsbilanz). Fehlende Gefechte
    werden ergänzt und mit "latest": True markiert; sie bleiben im State, bis die FIE sie selbst führt."""
    rows = {opp_key(o["name"]): dict(o, bouts=list(o["bouts"])) for o in opponents}
    seen = {(b["date"], k, b["score"]) for k, o in rows.items() for b in o["bouts"]}
    carried = [dict(b, opponent=o["name"], nat=o.get("nat")) for o in old_opponents for b in o.get("bouts", []) if b.get("latest")]
    touched = set()
    for b in list(bouts) + carried:
        k = opp_key(b["opponent"])
        if not k or (b["date"], k, b["score"]) in seen:
            continue
        seen.add((b["date"], k, b["score"]))
        o = rows.setdefault(k, {"id": None, "name": b["opponent"], "nat": b.get("nat") or "", "bouts": []})
        o["bouts"].append({"date": b["date"], "win": bool(b["win"]), "score": b["score"], "event": b["event"], "latest": True})
        touched.add(k)
    return sort_opponents([opp_row(o["id"], o["name"], o["nat"], o["bouts"]) if k in touched else o for k, o in rows.items()])


def fetch_opponents(cfg):
    items, page = [], 1
    while page <= 10:  # 20 pro Seite
        d = json.loads(get(f"{FIE}/api/fie/fencer/{cfg['fie_id']}/opponents?page={page}"))
        items += d.get("items", [])
        if not d.get("items") or len(items) >= d.get("totalFound", 0):
            break
        page += 1
    return parse_opponents(items, cfg["fie_id"])


DFB_NEWS = "https://www.fechten.org/news/listenansicht"


def parse_dfb_news(page):
    """Neueste Meldung der DFB-Nachrichtenliste (jüngstes Datum; angeheftete Topnews stehen nicht immer oben)."""
    def clean(x):
        return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", x or "")).split())
    items = []
    for chunk in page.split('news-list-item')[1:]:
        head = re.search(r'itemprop="headline">\s*<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', chunk, re.S)
        when = re.search(r'datetime="(\d{4}-\d{2}-\d{2})"', chunk)
        if not head or not when:
            continue
        href = html.unescape(head.group(1))
        url = "https://www.fechten.org" + href if href.startswith("/") else href
        if not url.startswith("https://www.fechten.org/"):  # nur Links auf die DFB-Seite
            continue
        cat = re.search(r'<span class="label[^"]*">(.*?)</span>', chunk, re.S)
        lead = re.search(r'<div class="lead"[^>]*>(.*?)</div>', chunk, re.S)
        items.append({"date": when.group(1), "title": clean(head.group(2)), "url": url,
                      "category": clean(cat.group(1)) if cat else "", "teaser": clean(lead.group(1)) if lead else ""})
    if not items:
        raise ValueError("keine Meldungen gefunden, Seitenstruktur geändert?")
    relevant = [i for i in items if dfb_news_relevant(i)]
    # {} = gelesen, aber nichts zu Damenflorett/Ella (≠ None = Abruf fehlgeschlagen, alter Stand bleibt)
    return max(relevant, key=lambda i: i["date"]) if relevant else {}  # bei gleichem Datum gewinnt die erste


def dfb_news_relevant(item):
    """Nur Meldungen zu Ella oder Damenflorett (Florett + Damen/Frauen/Fechterinnen), nicht Herren/Säbel/Degen."""
    t = _fold(" ".join((item.get("title", ""), item.get("teaser", ""))))
    return ("gamke" in t or "damenflorett" in t or "florettfechterin" in t
            or ("florett" in t and re.search(r"\b(damen|frauen|fechterinnen)\b", t) and "herrenflorett" not in t))


def fetch_dfb_news(cfg):
    return parse_dfb_news(get(DFB_NEWS))


# ---------- DFB-Fotoarchiv ----------
# Nur Albumtitel + Datum (öffentlich auf fechten.org). Album-/Download-Links werden bewusst NICHT
# übernommen: Die Archiv-Nutzungsbedingungen (§ 4) verbieten ihre Veröffentlichung.
PHOTO_ARCHIVE = "https://www.fechten.org/service/foto-archiv/bilder/"


def parse_photo_albums(page):
    albums = []
    for chunk in page.split('news-list-item')[1:]:
        title = re.search(r'itemprop="headline">\s*<a[^>]*title="([^"]*)"', chunk)
        when = re.search(r'datetime="(\d{4}-\d{2}-\d{2})"', chunk)
        if title and when:
            albums.append({"title": " ".join(html.unescape(title.group(1)).split()), "date": when.group(1)})
    return albums


def fetch_photo_albums(cfg):
    return parse_photo_albums(get(PHOTO_ARCHIVE))


# ---------- d'Artagnan LIVE (z. B. Hochschulmeisterschaften) ----------
DARTAGNAN = "https://www.dartagnan.live/"


def _text(x):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", x or "")).split())


def parse_dartagnan_home(page):
    """Turniere der Startseite: [{"slug", "name", "city", "date", "end"}]."""
    out = []
    for box in page.split('compBox')[1:]:
        m = re.search(r'<h3>(.*?)</h3>(.*?)<a href="turniere/([\w.-]+)/index\.html"', box, re.S)
        when = m and re.search(r'^(.*?)\s+am\s+(\d\d)\.(\d\d)\.(\d{4})(?:-(\d\d)\.(\d\d)\.(\d{4}))?', _text(m.group(2)))
        if not when:
            continue
        g = when.groups()
        out.append({"slug": m.group(3), "name": re.sub(r"\s*\d{4}$", "", _text(m.group(1))), "city": g[0],
                    "date": f"{g[3]}-{g[2]}-{g[1]}", "end": f"{g[6]}-{g[5]}-{g[4]}" if g[4] else None})
    return out


def parse_dartagnan_comps(page):
    """Damenflorett-Wettbewerbe eines Turniers: [(Bezeichnung, Nummer)]."""
    out = []
    for part in page.split("<h3>")[1:]:
        label, rest = part.split("</h3>", 1)
        num = re.search(r'href="\.\./de/(\d+)-fencers\.html"', rest)
        if num and re.search(r"damenflorett|florett damen", _text(label), re.I):
            out.append((_text(label), num.group(1)))
    return out


def parse_dartagnan_place(page, name):
    """Platz von "Vorname Nachname" in der Platzierungsliste, sonst None.
    Ganzer Nachname zählt, auch Doppelnamen ohne Bindestrich ("Lucia Acedo Arnela" ≠ "… Arnela")."""
    full = _fold(name).split()
    for row in page.split("<tr")[1:]:
        tds = [_fold(_text(td)) for td in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
        if (len(tds) >= 3 and tds[0].isdigit() and tds[1] and tds[2]
                and full[-len(tds[1].split()):] == tds[1].split() and full[0] == tds[2].split()[0]):
            return int(tds[0])
    return None


def fetch_dartagnan(cfg, today):
    """Ergebnisse der letzten 14 Tage; ältere bleiben über den alten State erhalten."""
    out = []
    for t in parse_dartagnan_home(get(DARTAGNAN)):
        if not (today - timedelta(days=14)).isoformat() <= t["date"] <= today.isoformat():
            continue
        base = f"{DARTAGNAN}turniere/{t['slug']}/de/"
        for label, num in parse_dartagnan_comps(get(base + "index.html")):
            place = parse_dartagnan_place(get(f"{base}{num}-rankings.html"), cfg["name"])
            if place:
                extra = "" if _fold(label) == "damenflorett" else f" ({label})"
                out.append({"key": f"da-{t['slug']}-{num}", "date": t["date"], "end": t["end"], "name": t["name"] + extra,
                            "city": t["city"], "place": place, "source": "dartagnan.live",
                            "url": f"{base}{num}-rankings.html#:~:text={urllib.parse.quote(cfg['name'].split()[-1])}"})
    return out


def _fold(s):
    """Kleinbuchstaben ohne Akzente/Umlaute, für robusten Ortsvergleich."""
    s = unicodedata.normalize("NFKD", str(s or "").lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def match_album(album, item):
    """Passt ein Fotoalbum zu einem Turnier? Datum im Fenster, Ort im Titel, Waffe Florett oder nicht genannt."""
    try:
        a = date.fromisoformat(album["date"])
        start = date.fromisoformat(str(item["date"])[:10])
        end = date.fromisoformat(str(item.get("end") or item["date"])[:10])
    except (ValueError, KeyError):
        return False
    if not (start - timedelta(days=1) <= a <= end + timedelta(days=7)):
        return False
    title, city = _fold(album["title"]), _fold(item.get("city"))
    if not city or city not in title:
        return False
    weapons = ("degen", "sabel", "florett")
    named = [w for w in weapons if w in title]
    return not named or named == ["florett"]


FENCINGTV = "https://fencingtv.com"
MONTHS_EN = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
             "november", "december")


def fetch_fencingtv(cfg=None):
    """Kalender der FIE-Streamingplattform FencingTV: alle Turnier-Slugs (/competitions/<slug>)."""
    return sorted(set(re.findall(r'/competitions/([a-z0-9][a-z0-9-]+)', get(f"{FENCINGTV}/competitions"))))


def fencingtv_slug(ev, slugs, override=None):
    """Passende FencingTV-Seite zu einem FIE-Turnier: Ort + Turnierart im Slug, keine Nachwuchs-/Veteranenturniere,
    Jahr des Turniers im Slug; bei mehreren der mit dem Monatsnamen.
    Vergibt FencingTV ein falsches Jahr (hong-kong-world-cup-2025 für Januar 2026), hilft nur fie_tv.
    override (manual.json fie_tv) gewinnt: Slug oder ganze URL. Nichts Eindeutiges → None."""
    if override:
        return override if str(override).startswith("https://") else f"{FENCINGTV}/competitions/{override}"
    city = re.sub(r"[^a-z0-9]+", "-", _fold(ev.get("city"))).strip("-")
    kind = {"World Cup": "world-cup", "Grand Prix": "grand-prix", "World Championship": "world-champ",
            "World Championships": "world-champ", "Zone Championships": "european-champ"}.get(ev.get("type"))
    if not kind or not city or city == "tbd":
        return None
    year = int(str(ev["date"])[:4])
    month = MONTHS_EN[int(str(ev["date"])[5:7]) - 1]
    junior = ("cadet", "junior", "veteran", "youth")
    hits = [s for s in slugs if kind in s and (kind in ("world-champ", "european-champ") or city in s)
            and not any(j in s for j in junior) and re.search(rf"(^|-){year}(-|$)", s)]
    if len(hits) > 1:
        hits = [s for s in hits if month in s] or [s for s in hits if not any(m in s for m in MONTHS_EN)]
    return f"{FENCINGTV}/competitions/{hits[0]}" if len(hits) == 1 else None


def fetch_events(cfg):
    data = json.loads(get(f"{FIE}/api/fie/tournaments?upcoming=true&limit=100&sort=dateAsc"))
    events = []
    for t in data["items"]:
        if not (cfg["weapon"] in t["weapons"] and cfg["gender"] in t["genders"] and cfg["category"] in t["categories"]):
            continue
        if t["type"] == "Zone Championships" and "European" not in t["name"]:
            continue  # für GER nur die EM relevant
        q = urllib.parse.urlencode({"page": 1, "pageSize": 24, "search": cfg["fie_search"], "type": "I"})
        entries = json.loads(get(f"{FIE}/api/fie/tournaments/{t['id']}/event-entries?{q}")).get("entries", [])
        start = date.fromisoformat(t["startDate"])
        ev = {"key": f"fie-{t['id']}", "fie_id": t["id"], "date": t["startDate"], "end": t["endDate"],
              "name": f"{event_de(t['type'])} {t['startDate'][:4] if t['city'] in ('', 'TBD') else t['city']}", "city": t["city"], "country": t["country"], "type": t["type"],
              "entered": any(e["fencer"]["id"] == cfg["fie_id"] for e in entries),
              "url": f"{FIE}/tournaments/{season_of(start)}/{t['id']}", "source": "FIE"}
        try:  # Tagesprogramm: Nebeninfo, ein Fehler hier darf den Kalender nicht kippen
            ev.update(fie_program(json.loads(get(f"{FIE}/api/fie/tournaments/{int(t['id'])}")).get("events", []), cfg, t["id"]))
        except Exception:
            pass
        me = next((e["fencer"] for e in entries if e["fencer"]["id"] == cfg["fie_id"]), None)
        days = ev.get("ella_days") or []
        if me and ev.get("live") and len(days) > 1 and days[0] <= date.today().isoformat() <= days[-1]:
            try:  # Für den zweiten Einzeltag qualifiziert? Steht sie im Haupttableau (T64)?
                ev["qualified"] = qualified(get(ev["live"] + "/tableau"), cfg["fie_id"])
            except Exception:
                pass
        if me and ev.get("live") and days and (date.fromisoformat(days[0]) - timedelta(days=1)).isoformat() <= date.today().isoformat() <= days[-1]:
            ev["pool_url"] = ev["live"] + "/pools"  # Pool-Einteilung (öffentlich, ohne Login)
            try:  # Ellas Pool-Nummer (Einteilung erscheint am Vorabend), am Wettkampftag Gefechte + nächstes Gefecht
                page = get(ev["pool_url"])
                try:
                    lv = fie_live(nuxt_queries(page), cfg["fie_id"], days)
                except Exception:
                    lv = {}
                if lv.get("pool"):
                    ev["pool"] = lv["pool"]
                else:
                    ev.update(pool_info(page, cfg["fie_id"]))
                if berlin_today().isoformat() >= days[0]:
                    ev.update({k: v for k, v in lv.items() if k == "live_bouts"})
                    if lv.get("next_bout"):
                        ev["next_bout"] = dict(lv["next_bout"], date=berlin_today().isoformat())
            except Exception:
                pass
        if ev.get("team_days") and me and start <= date.today() + timedelta(days=45):
            try:  # Team-Meldung: Ella in der Teamliste ihrer Nation? (nur für nahe Turniere, spart Abrufe)
                ev.update(team_check(lambda search: json.loads(get(f"{FIE}/api/fie/tournaments/{int(t['id'])}/event-entries?"
                    + urllib.parse.urlencode({"page": 1, "pageSize": 50, "search": search, "type": "E"}))).get("entries", []), cfg, me))
            except Exception:
                pass
        events.append(ev)
    return events


WEAPON_DE = {"F": "Florett", "E": "Degen", "S": "Säbel"}


def fie_program(comps, cfg, tid):
    """Tagesprogramm eines FIE-Turniers ({Datum: "Herren-Einzel, …"}), Ellas Wettkampftage und Live-Link.

    ella_days sind alle Tage ihres Einzels (am ersten startet sie, an den weiteren nur nach Qualifikation).
    Team-Tage zählen im Dashboard nur, wenn sie fürs Team gemeldet ist (team_entered, fie_team oder Status).
    """
    program, out = {}, {}
    for c in sorted(comps, key=lambda c: (c["startDate"], c["isTeam"])):
        if c["category"] != cfg["category"]:
            continue
        # Kurz wie "Herren-Einzel" (passt in eine Zeile); die Waffe nur, wenn sie nicht Ellas ist
        weapon = "" if c["weapon"] == cfg["weapon"] else f"{WEAPON_DE.get(c['weapon'], c['weapon'])}-"
        label = f"{'Damen' if c['gender'] == 'F' else 'Herren'}-{weapon}{'Team' if c['isTeam'] else 'Einzel'}"
        for d in program_days(c):
            if label not in program.setdefault(d, []):
                program[d].append(label)
        if (c["weapon"], c["gender"]) == (cfg["weapon"], cfg["gender"]):
            if c["isTeam"]:
                out["team_days"] = program_days(c)
                out["team_url"] = f"{FIE}/tournaments/{int(c['season'])}/{int(tid)}/event/{int(c['competitionId'])}"
            else:
                out["ella_days"] = program_days(c)  # erster Tag = Start, weitere Tage nur nach Qualifikation
                out["live"] = f"{FIE}/tournaments/{int(c['season'])}/{int(tid)}/event/{int(c['competitionId'])}"
    if program:
        out["program"] = {k: ", ".join(v) for k, v in sorted(program.items())}
    return out


def qualified(tableau_html, fid):
    """Haupttableau (T64, zweiter Einzeltag): True = Ella steht drin, False = Tableau steht ohne sie, None = noch leer."""
    ids = set(re.findall(r'/athletes/(\d+)', tableau_html))
    return (str(int(fid)) in ids) if ids else None


def pool_override(v):
    """manual.json fie_pool: Zahl oder {"nr": 5, "url": "…"} → Event-Felder pool/pool_url."""
    if isinstance(v, dict):
        return {k: x for k, x in (("pool", v.get("nr")), ("pool_url", v.get("url"))) if x}
    return {"pool": v} if isinstance(v, int) and not isinstance(v, bool) else {}


def pool_info(html, fid):
    """Ellas Pool auf der FIE-Seite …/event/<comp>/pools: {"pool": 5}.

    Die Seite listet die Pools nacheinander ("Pool 1", Fechterinnen mit Link /athletes/<id>, "Pool 2", …).
    Steht Ella noch nicht drin (Einteilung fehlt): {}. Steht sie drin, aber keine Nummer davor: Textstück als pool_debug.
    """
    m = re.search(rf'/athletes/{int(fid)}(?!\d)', html)
    if not m:
        return {}
    before = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html[:m.start()]))
    nums = re.findall(r"\b(?:Pool|Poule|Piscina|Pule)\s*(?:N[o°º]\.?\s*|#\s*)?(\d{1,3})\b", before, re.I)
    if nums:
        return {"pool": int(nums[-1])}
    return {"pool_debug": before[-300:]}


# ---------- Live am Turniertag: Gefechte und nächstes Gefecht ----------
# Reihenfolge der Poolgefechte laut FIE-Reglement o.69 (Pool mit 4-8 Fechterinnen; Positionen auf dem Poolblatt).
POOL_ORDER = {
    4: "1-4 2-3 1-3 2-4 3-4 1-2",
    5: "1-2 3-4 5-1 2-3 5-4 1-3 2-5 4-1 3-5 4-2",
    6: "1-2 4-3 6-5 3-1 2-6 5-4 1-6 3-5 4-2 5-1 6-4 2-3 1-4 5-2 3-6",
    7: "1-4 2-5 3-6 7-1 5-4 2-3 6-7 5-1 4-3 6-2 5-7 3-1 4-6 7-2 3-5 1-6 2-4 7-3 6-5 1-2 4-7",
    8: "2-3 1-5 7-4 6-8 1-2 3-4 5-6 8-7 4-1 5-2 8-3 6-7 4-2 8-1 7-5 3-6 2-8 5-4 6-1 3-7 4-8 2-6 3-5 1-7 4-6 8-5 7-2 1-3",
}


def pool_sequence(n, me):
    """Ellas Gegnerinnen (0-basierte Positionen) in der Reihenfolge der Poolgefechte; me = Ellas Position (0-basiert)."""
    order = POOL_ORDER.get(n)
    if not order:
        return [i for i in range(n) if i != me]
    out = []
    for pair in order.split():
        a, b = (int(x) - 1 for x in pair.split("-"))
        if me in (a, b):
            out.append(b if a == me else a)
    return out


def round_de(size):
    return {2: "Finale", 4: "Halbfinale", 8: "Viertelfinale"}.get(size, f"{size}er-K.-o.")


def _clean(n):
    return " ".join(str(n or "").split())


def _is_me(name, cfg_name):
    return set(_fold(_clean(name)).split()) == set(_fold(cfg_name).split()) if name else False


def fie_live(queries, fid, days):
    """Ellas Gefechte und nächstes Gefecht aus der FIE-Wettbewerbsseite (__NUXT_DATA__ von …/event/<comp>/pools).

    Liefert {"pool": Nr., "live_bouts": [neueste zuerst], "next_bout": {...} oder None}. Die FIE nennt keine Uhrzeiten
    je Gefecht, daher beim nächsten Gefecht nur Gegnerin und Runde. Tableau-Gefechte: Suite A (Vorrunden-Tableau) am
    ersten Einzeltag, weitere Suiten (Haupttableau) am letzten.
    """
    pools = (pick(queries, '["competitions", "results", "pools"') or {}).get("pools") or []
    suites = (pick(queries, '["competitions", "results", "tableau"') or {}).get("tableau") or []
    out, bouts, nxt = {}, [], None
    for pool in pools:
        rows = pool.get("rows") or []
        me = next((i for i, r in enumerate(rows) if r.get("fencerId") == fid), None)
        if me is None:
            continue
        out["pool"] = pool.get("poolId")
        m = re.match(r"(\d\d)\.(\d\d)\.(\d{4})", str(pool.get("time") or ""))
        day = f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else (days[0] if days else None)
        for o in pool_sequence(len(rows), me):
            mine, theirs = (rows[me].get("matches") or [])[o:o + 1], (rows[o].get("matches") or [])[me:me + 1]
            if mine and mine[0] and theirs and theirs[0]:
                bouts.append({"date": day, "win": bool(mine[0].get("v")), "score": f"{mine[0].get('score')}:{theirs[0].get('score')}",
                              "opponent": _clean(rows[o].get("name")), "nat": rows[o].get("nationality") or "", "phase": "Vorrunde"})
            elif nxt is None:
                nxt = {"opponent": _clean(rows[o].get("name")), "nat": rows[o].get("nationality") or "", "phase": "Vorrunde"}
        break
    pool_bouts = bouts
    ko, ko_next = [], None
    for si, suite in enumerate(suites):
        rounds = list((suite.get("rounds") or {}).items())
        for ri, (rid, matches) in enumerate(rounds):
            size = int(re.sub(r"\D", "", rid) or 0) or len(matches) * 2
            for mi, m in enumerate(matches):
                f1, f2 = m.get("fencer1") or {}, m.get("fencer2") or {}
                if fid not in (f1.get("id"), f2.get("id")) or m.get("isBye"):
                    continue
                me, other = (f1, f2) if f1.get("id") == fid else (f2, f1)
                day = days[0] if si == 0 else days[-1] if days else None
                if me.get("isWinner") or other.get("isWinner"):
                    ko.append({"date": day, "win": bool(me.get("isWinner")), "score": f"{me.get('score')}:{other.get('score')}",
                               "opponent": _clean(other.get("name")), "nat": other.get("nationality") or "", "phase": round_de(size)})
                    # Gegnerin der nächsten Runde: Siegerin des Nachbargefechts (nicht beim Übergang ins Haupttableau,
                    # dort wird neu gesetzt)
                    if me.get("isWinner") and size > 2 and (ri + 1 < len(rounds) or si == len(suites) - 1):
                        sib = matches[mi ^ 1] if (mi ^ 1) < len(matches) else None
                        nsize = size // 2
                        if sib:
                            a, b = sib.get("fencer1") or {}, sib.get("fencer2") or {}
                            w = a if a.get("isWinner") else b if b.get("isWinner") else None
                            if sib.get("isBye"):
                                w = a if a.get("id") else b
                            ko_next = ({"opponent": _clean(w.get("name")), "nat": w.get("nationality") or ""} if w and w.get("id")
                                       else {"from": [_clean(a.get("name")), _clean(b.get("name"))]}) | {"phase": round_de(nsize)}
                        else:
                            ko_next = {"phase": round_de(nsize)}
                    elif me.get("isWinner") and size > 2:
                        ko_next = {"phase": "Haupttableau"}
                    else:
                        ko_next = None
                elif other.get("id"):
                    ko_next = {"opponent": _clean(other.get("name")), "nat": other.get("nationality") or "", "phase": round_de(size)}
                else:
                    ko_next = {"phase": round_de(size)}
    if ko:
        out["live_bouts"] = list(reversed(ko)) + list(reversed(pool_bouts))
        out["next_bout"] = ko_next
    else:
        out["live_bouts"] = list(reversed(pool_bouts))
        out["next_bout"] = nxt
    if not out["live_bouts"]:
        del out["live_bouts"]
    return out


FWW = "https://www.fencingworldwide.com/de"


def _hm(s):
    m = re.search(r"(\d{1,2}):(\d\d)", s or "")
    return f"{int(m.group(1)):02d}:{m.group(2)}" if m else None


def fww_pools(html, name, day):
    """Fencing-Worldwide-Poolseite: Ellas Poolgefechte (Reihenfolge laut Reglement) und nächste Gegnerin.
    Uhrzeit nur für das erste Poolgefecht (Beginn des Pools)."""
    for part in re.split(r'<a name="pool-', html)[1:]:
        rows = part.split('<td class="nation"')[1:]
        cells = [re.findall(r"<td[^>]*>(.*?)</td>", "<td" + r, re.S) for r in rows]
        names = [_text(re.sub(r"<small>.*", "", c[1], flags=re.S)) if len(c) > 1 else "" for c in cells]
        me = next((i for i, n in enumerate(names) if _is_me(n, name)), None)
        if me is None:
            continue
        nat = [_text(c[0]).split()[-1] if c and _text(c[0]) else "" for c in cells]
        n = len(cells)
        res = lambda i, j: _text(cells[i][3 + j]) if len(cells[i]) > 3 + j else ""
        nr = re.match(r"(\d+)", part)
        head = part[:part.find("<table")]
        out = {"pool": int(nr.group(1)) if nr else None, "live_bouts": [], "next_bout": None}
        for o in pool_sequence(n, me):
            a, b = res(me, o), res(o, me)
            if re.fullmatch(r"[VD]\d+", a) and re.fullmatch(r"[VD]\d+", b):
                out["live_bouts"].insert(0, {"date": day, "win": a[0] == "V", "score": f"{a[1:]}:{b[1:]}",
                                             "opponent": names[o], "nat": nat[o], "phase": "Vorrunde"})
            elif out["next_bout"] is None:
                out["next_bout"] = {"opponent": names[o], "nat": nat[o], "phase": "Vorrunde",
                                    **({"time": t} if not out["live_bouts"] and (t := _hm(_text(head))) else {})}
        return out
    return {}


def fww_tableau(html, name, day):
    """Fencing-Worldwide-K.-o.-Seite (…/direct/N): Ellas Gefechte und nächstes Gefecht mit Uhrzeit und Bahn.
    Auch Hoffnungsläufe (DFB-Turniere): Eine Niederlage ist erst das Aus, wenn kein offenes Gefecht mehr folgt.
    Die Seite listet Hoffnungsläufe nicht zeitlich; sortiert wird nach der Uhrzeit der Gefechte."""
    done, pending = [], []
    for idx, blk in enumerate( html.split('<div class="fullmatch')[1:]):
        label = _text(re.search(r'd-lg-none small">(.*?)<a', blk, re.S).group(1)) if 'd-lg-none small">' in blk else ""
        parts = blk.split('class="row gx-0')[1:4]
        if len(parts) < 3:
            continue

        def fencer(p):
            a = re.search(r"data-codenr=\"\d+\">(.*?)</a>", p, re.S)
            cols = re.findall(r'<div class="col-1[^"]*text-end[^"]*">(.*?)</div>', p, re.S)
            nat = re.findall(r'<span class="mini">(.*?)</span>', p, re.S)
            return {"name": _text(a.group(1)) if a else "", "nat": _text(nat[-1]) if nat else "",
                    "status": _text(cols[-2]) if len(cols) >= 2 else "", "score": _text(cols[-1]) if cols else ""}
        f1, f2, info = fencer(parts[0]), fencer(parts[2]), parts[1]
        if not (_is_me(f1["name"], name) or _is_me(f2["name"], name)):
            continue
        me, other = (f1, f2) if _is_me(f1["name"], name) else (f2, f1)
        phase = re.sub(r":\s*\d+$", "", label).replace(" Tableau", "er-K.-o.").replace("erer", "er").strip()
        if "Freilos" in parts[2] + parts[0] and not other["name"]:
            continue
        clock = re.search(r"fa-clock[^>]*></i>(.*?)<br", info, re.S)
        t = _hm(clock.group(1) if clock else "")
        key = (t or "99:99", idx)
        if me["status"] in ("V", "D"):
            done.append((key, {"date": day, "win": me["status"] == "V", "score": f"{me['score']}:{other['score']}",
                               "opponent": other["name"], "nat": other["nat"], "phase": phase}))
        else:
            piste = re.search(r"fa-road[^>]*></i>\s*(?:<a[^>]*>)?\s*([\w-]+)", info)
            nb = {"opponent": other["name"] or None, "nat": other["nat"], "phase": phase,
                  "time": t, "piste": piste.group(1) if piste else None}
            pending.append((key, {k: v for k, v in nb.items() if v}))
    bouts = [b for _, b in sorted(done, key=lambda x: x[0], reverse=True)]
    nxt = min(pending, key=lambda x: x[0])[1] if pending else None
    return {"live_bouts": bouts, "next_bout": nxt}


def fww_live(e, cfg, day, fetch=None):
    """Nationales Turnier am Wettkampftag: Pools und K.-o. von Fencing Worldwide (Event-Feld comp)."""
    fetch = fetch or get
    base = f"{FWW}/{int(e['comp'])}-{str(e['date'])[:4]}"
    pools = fww_pools(fetch(e.get("pools_url") or base + "/pools/1"), cfg["name"], day)
    try:
        ko = fww_tableau(fetch(e.get("tableau_url") or base + "/direct/2"), cfg["name"], day)
    except Exception:
        ko = {"live_bouts": [], "next_bout": None}
    out = {k: v for k, v in pools.items() if k == "pool" and v}
    lb = ko["live_bouts"] + pools.get("live_bouts", [])
    if lb:
        out["live_bouts"] = lb
    nb = ko["next_bout"] if ko["live_bouts"] or ko["next_bout"] and pools.get("next_bout") is None else pools.get("next_bout")
    if nb:
        out["next_bout"] = nb
    if ko["live_bouts"] and not ko["next_bout"] and not ko["live_bouts"][0]["win"]:
        out["out"] = True  # letztes K.-o.-Gefecht verloren, kein weiteres offen (auch kein Hoffnungslauf)
    return out


BERLIN = "Europe/Berlin"


def berlin_today():
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo(BERLIN)).date()


def german_times(times):
    """Startzeiten je Turniertag ({"tz": Ortszeitzone, "2026-12-11": "09:00"}) → deutsche Zeit {Turniertag: "JJJJ-MM-TTTHH:MM"}.

    Der Schlüssel bleibt der Turniertag vor Ort; das Datum im Wert zeigt, ob es in Deutschland schon/noch ein anderer Tag ist.
    """
    from zoneinfo import ZoneInfo
    tz = ZoneInfo(times.get("tz") or BERLIN)
    out = {}
    for day, hm in times.items():
        if day == "tz" or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) or not re.fullmatch(r"\d{1,2}:\d{2}", str(hm)):
            continue
        local = datetime.fromisoformat(f"{day}T{int(hm.split(':')[0]):02d}:{hm.split(':')[1]}").replace(tzinfo=tz)
        out[day] = local.astimezone(ZoneInfo(BERLIN)).strftime("%Y-%m-%dT%H:%M")
    return out


def time_fields(times):
    """Event-Felder zu Startzeiten: times (deutsche Zeit) und, bei anderer Zeitzone, times_local (Ortszeit "HH:MM")."""
    if not isinstance(times, dict):
        return {}
    out = {"times": german_times(times)}
    if (times.get("tz") or BERLIN) != BERLIN:
        out["times_local"] = {d: f"{int(h.split(':')[0]):02d}:{h.split(':')[1]}" for d, h in times.items() if d in out["times"]}
    return out


COUNTRY_DE = {"GER": "Deutschland"}


def team_check(entries_for, cfg, me):
    """FIE-Teammeldung (Einträge vom Typ "E"): team_entered True/False, None = für ihre Nation noch keine Teamliste."""
    if any(e["fencer"]["id"] == cfg["fie_id"] for e in entries_for(cfg["fie_search"])):
        return {"team_entered": True, "team": COUNTRY_DE.get(me["countryCode"], me["country"].title())}
    mates = [e for e in entries_for(me["country"]) if e["fencer"]["countryCode"] == me["countryCode"]
             and e["fencer"]["gender"] == cfg["gender"] and e["fencer"]["weapon"] == cfg["weapon"]]
    return {"team_entered": False if mates else None}


def program_days(c):
    d, e = date.fromisoformat(c["startDate"]), date.fromisoformat(c["endDate"] or c["startDate"])
    return [(d + timedelta(days=i)).isoformat() for i in range((e - d).days + 1)]


# ---------- Zusammenbau ----------

def withdrawn(ev, manual):
    """Ella nimmt nicht teil: manual.json fie_status "Nicht relevant" (Dashboard und Kalender blenden das Turnier aus)."""
    return manual.get("fie_status", {}).get(str(ev["fie_id"])) == "Nicht relevant"


def event_status(ev, manual):
    if ev.get("entered") and not withdrawn(ev, manual):  # Absage gewinnt, auch wenn die FIE-Meldung noch besteht
        return "Gemeldet (FIE)"
    return manual.get("fie_status", {}).get(str(ev["fie_id"]), "Keine Meldung bekannt")


def build_state(cfg, manual, old, today, fetchers=None):
    f = {"ranking": fetch_ranking, "profile": fetch_profile, "events": fetch_events, "results": fetch_results,
         "field": fetch_field, "opponents": fetch_opponents, "dfb_news": fetch_dfb_news,
         "photo_albums": fetch_photo_albums, "dartagnan": fetch_dartagnan, "fencingtv": fetch_fencingtv, "fww": fww_live,
         **(fetchers or {})}
    season, errors = season_of(today), []

    def attempt(label, fn):
        try:
            return fn()
        except Exception as e:  # Quelle down/geändert: alten Stand behalten, Fehler anzeigen
            errors.append(f"{label}: {e}")
            return None

    rank = attempt("FIE-Rangliste", lambda: f["ranking"](cfg, season))
    prof = attempt("FIE-Profil", lambda: f["profile"](cfg))
    events = attempt("FIE-Kalender", lambda: f["events"](cfg))
    # Einmalig die ganze FIE-Laufbahn nachladen; danach reichen zwei Saisons (alte bleiben im State)
    # ponytail: fester Rückblick von 4 Saisons, bei älteren Laufbahnen erhöhen
    has_history = any(r.get("source") == "FIE" and int(r.get("season") or season) < season - 1
                      for r in old.get("results", []))
    more_results = attempt("FIE-Ergebnisse", lambda: f["results"](cfg, season, 1 if has_history else 4))
    opponents = attempt("FIE-Gegnerinnen", lambda: f["opponents"](cfg))
    dfb_news = attempt("DFB-News", lambda: f["dfb_news"](cfg))
    new_albums = attempt("DFB-Fotoarchiv", lambda: f["photo_albums"](cfg))
    dartagnan = attempt("dartagnan.live", lambda: f["dartagnan"](cfg, today))
    tv_slugs = attempt("FencingTV", lambda: f["fencingtv"](cfg))

    fie = dict(old.get("fie") or {}, season=season)
    fie["ranking_url"] = f"{FIE}/athletes/detailed-ranking?" + urllib.parse.urlencode(
        {"season": season, "weapon": cfg["weapon"], "gender": cfg["gender"], "category": cfg["category"], "type": "I"})
    if prof:
        fie.update(rank=prof["rank"], points=prof["points"], image=prof["image"], seasons=prof["seasons"],
                   born=prof.get("born"), hand=prof.get("hand"))
    if rank and rank["rank"]:
        fie.update(rank=rank["rank"], points=rank["points"])
    if rank:
        fie["top_ger"] = rank["top_ger"]
        fie["breakdown"] = rank.get("breakdown", [])

    results = {r["key"]: r for r in old.get("results", []) if r.get("source") == "FIE"}
    for r in (prof or {}).get("results", []) + (more_results or []):
        prev = results.get(r["key"], {})
        pts = (rank or {}).get("comp_points", {}).get(f"{r['competition_id']}_{r['season']}") if r.get("category", "S") == "S" else None
        field = prev.get("field")
        if field is None:  # Teilnehmerzahl ändert sich nach dem Turnier nicht: nur einmal abrufen
            try:
                field = f["field"](r["season"], r["competition_id"])
            except Exception:  # Nebeninfo, kein Fehlerbanner; nächster Lauf versucht es erneut
                field = None
        results[r["key"]] = dict(r, points=pts if pts is not None else prev.get("points"), field=field)
    results.update({r["key"]: r for r in old.get("results", []) if r.get("source") == "dartagnan.live"})
    results.update({r["key"]: r for r in dartagnan or []})
    for m in manual.get("results", []):
        results[f"m-{m['date']}-{m['name']}"] = dict(m, key=f"m-{m['date']}-{m['name']}", source="Ophardt (manuell)")

    # Fotoalben sammeln (das Archiv zeigt nur die 12 neuesten) und passenden Ergebnissen zuordnen
    albums = {(a["title"], a["date"]): a for a in (old.get("photo_albums") or []) + (new_albums or [])}
    photo_albums = sorted(albums.values(), key=lambda a: a["date"], reverse=True)
    for k, r in results.items():
        hit = next((a for a in photo_albums if match_album(a, r)), None)
        if hit:
            results[k] = dict(r, photos=hit["title"])
        elif "photos" in r:
            results[k] = {x: v for x, v in r.items() if x != "photos"}

    fie_events = events if events is not None else [e for e in old.get("events", []) if e.get("source") == "FIE"]
    fie_team = manual.get("fie_team", {})  # FIE-Turnier-ID → Team, für das Ella gemeldet ist (z. B. "Deutschland")
    fie_times = manual.get("fie_times", {})  # FIE-Turnier-ID → {"tz": Ortszeitzone, Datum: "HH:MM" Ortszeit}
    fie_pool = manual.get("fie_pool", {})  # FIE-Turnier-ID → Pool-Nummer oder {"nr": 5, "url": "…"} (falls die Automatik nichts findet)
    fie_ella = manual.get("fie_ella", {})  # FIE-Turnier-ID → Link zu Ellas Ergebnisseite (FencingTV-Fechterseite, ID je Turnier neu)
    fie_next = manual.get("fie_next", {})  # FIE-Turnier-ID → nächstes Gefecht {"date", "time": "HH:MM", "opponent", "nat"} (von Hand)
    fie_tv = manual.get("fie_tv", {})  # FIE-Turnier-ID → FencingTV-Slug oder URL (nur falls die Automatik danebenliegt)
    old_tv = {e.get("key"): e.get("tv") for e in old.get("events", [])}

    def tv(e):  # Livestream-Seite auf FencingTV; Kalender nicht erreichbar → alter Link bleibt
        if tv_slugs is None and not fie_tv.get(str(e["fie_id"])):
            return old_tv.get(e["key"])
        return fencingtv_slug(e, tv_slugs or [], fie_tv.get(str(e["fie_id"])))

    all_events = [dict({k: v for k, v in e.items() if k != "tv"}, status=event_status(e, manual),
                       **({"entered": False} if withdrawn(e, manual) else {}),
                       **({"team": fie_team[str(e["fie_id"])]} if fie_team.get(str(e["fie_id"])) else {}),
                       **time_fields(fie_times.get(str(e["fie_id"]))), **({"tv": t} if (t := tv(e)) else {}),
                       **pool_override(fie_pool.get(str(e["fie_id"]))),
                       **({"ella_url": u} if str(u := fie_ella.get(str(e["fie_id"]), "")).startswith("https://") else {}),
                       **({"next_bout": n} if isinstance(n := fie_next.get(str(e["fie_id"])), dict) else {}))
                  for e in fie_events]
    all_events += [dict(m, key=f"m-{m['date']}-{m['name']}", source="Ophardt (manuell)",
                        **time_fields(dict(m["times"], tz=m.get("tz", BERLIN)) if isinstance(m.get("times"), dict) else None))
                   for m in manual.get("events", [])]

    # Nationale Turniere am Wettkampftag: Gefechte + nächstes Gefecht von Fencing Worldwide (Event-Feld comp)
    bday = berlin_today().isoformat() if today == date.today() else today.isoformat()
    for i, e in enumerate(all_events):
        if e.get("source") == "FIE" or not str(e.get("comp") or "").isdigit():
            continue
        days = e.get("days") or [d.isoformat() for d in (date.fromisoformat(e["date"]) + timedelta(days=k)
                for k in range((date.fromisoformat(e.get("end") or e["date"]) - date.fromisoformat(e["date"])).days + 1))]
        if bday not in days or not str(e.get("status") or "").startswith("Gemeldet"):
            continue
        lv = attempt("Fencing Worldwide", lambda: f["fww"](e, cfg, bday))
        if lv:
            nb = lv.pop("next_bout", None)
            all_events[i] = dict(e, **{k: v for k, v in lv.items() if k not in e},
                                 **({"next_bout": dict(nb, date=bday)} if nb and "next_bout" not in e else {}))

    # Live-Gefechte der FIE-Turniere (Pools/Tableau) sofort in "Letzte Gefechte" und Gefechtsbilanz; bleiben bis zu
    # 14 Tage im State, bis das FIE-Profil sie selbst führt
    prof_bouts = prof["bouts"] if prof else old.get("bouts", [])
    have = {(b["date"], opp_key(b["opponent"]), b["score"]) for b in prof_bouts}
    live_new = [dict(b, event=e["name"], live=True) for e in all_events if e.get("source") == "FIE" for b in e.get("live_bouts", [])]
    live_old = [b for b in old.get("bouts", []) if b.get("live") and str(b.get("date")) >= (today - timedelta(days=14)).isoformat()]
    extra, seen = [], set(have)
    for b in live_new + live_old:
        k = (b["date"], opp_key(b["opponent"]), b["score"])
        if b.get("date") and k not in seen:
            seen.add(k)
            extra.append(b)
    bouts = extra + prof_bouts

    dfb = manual.get("dfb", {})
    # Vorheriger Stand je Rangliste: wird bei jeder Platz-/Punkteänderung durch den alten Stand ersetzt
    old_dfb, old_fie = old.get("dfb") or {}, old.get("fie") or {}
    changed = lambda o, n: o.get("rank") and (o.get("rank"), o.get("points")) != (n.get("rank"), n.get("points"))
    dfb_prev = ({k: old_dfb.get(k) for k in ("rank", "points", "calculated", "top10")}
                if changed(old_dfb, dfb) else old.get("dfb_prev"))
    fie_prev = ({"rank": old_fie.get("rank"), "points": old_fie.get("points"), "breakdown": old_fie.get("breakdown"),
                 "date": str(old.get("updated", ""))[:10]} if changed(old_fie, fie) else old.get("fie_prev"))

    return {
        "updated": datetime.now(timezone.utc).isoformat(timespec="minutes"),
        "name": cfg["name"],
        "fie_id": cfg["fie_id"],
        "errors": errors,
        "fie": fie,
        "dfb": dfb,
        "dfb_prev": dfb_prev,
        "fie_prev": fie_prev,
        "explain": {"dfb": explain_dfb(dfb_prev, dfb), "fie": explain_fie(fie_prev, fie)},
        "results": sorted(results.values(), key=lambda r: str(r["date"]), reverse=True),
        "bouts": bouts,
        "opponents": merge_latest_bouts(opponents if opponents is not None else old.get("opponents", []),
                                        bouts, old.get("opponents", [])),
        "dfb_news": dfb_news if dfb_news is not None else old.get("dfb_news"),
        "photo_albums": photo_albums,
        "events": sorted(all_events, key=lambda e: e["date"]),
    }


# ---------- Änderungen ----------

def de(x):
    return f"{x:g}".replace(".", ",") if isinstance(x, (int, float)) else str(x)


def dmy(s):
    p = str(s).split("-")
    return ".".join(reversed(p)) if len(p) == 3 else str(s)


# ---------- Erläuterungen zu den Ranglisten (Aufklappmenü in den Karten oben) ----------
# Zeilen mit "– " am Anfang werden als Aufzählung dargestellt.

def _movement(o, n):
    """Kernsatz: Platz- und Punkteänderung, inkl. des scheinbaren Widerspruchs."""
    dr, dp = o["rank"] - n["rank"], round((n.get("points") or 0) - (o.get("points") or 0), 3)
    pts = f"{de(o.get('points'))} → {de(n.get('points'))} Punkte" + (f" ({'+' if dp > 0 else '−'}{de(abs(dp))})" if dp else "")
    head = f"Platz {o['rank']} → {n['rank']}, {pts}."
    if dr > 0 and dp < 0:
        why = "Weniger Punkte und trotzdem besser platziert: Konkurrentinnen vor ihr haben noch mehr Punkte verloren."
    elif dr < 0 and dp > 0:
        why = "Mehr Punkte und trotzdem schlechter platziert: Andere haben noch mehr Punkte hinzugewonnen."
    elif dr and not dp:
        why = "Ihre Punkte sind gleich geblieben; verschoben haben sich die Punkte der anderen."
    elif not dr and dp:
        why = "Der Platz ist gleich geblieben, nur die Punkte haben sich verändert."
    else:
        why = ""
    return [head] + ([why] if why else [])


def explain_dfb(prev, cur):
    if not cur.get("rank"):
        return []
    out = []
    if prev and prev.get("rank"):
        out.append(f"Seit der Berechnung vom {dmy(prev.get('calculated'))}:")
        out += _movement(prev, cur)
        old = {r["name"]: r for r in prev.get("top10") or []}
        new = {r["name"]: r for r in cur.get("top10") or []}
        is_me = lambda name: "gamke" in name.lower()
        for name, r in old.items():  # vorher vor ihr, jetzt hinter ihr
            if not is_me(name) and r["rank"] < prev["rank"] and (name not in new or new[name]["rank"] > cur["rank"]):
                now = f"{de(new[name]['points'])} Punkte" if name in new else "nicht mehr in den Top 10"
                out.append(f"– Überholt: {name} ({de(r['points'])} → {now})")
        for name, r in new.items():  # vorher hinter ihr, jetzt vor ihr
            if not is_me(name) and r["rank"] < cur["rank"] and (name not in old or old[name]["rank"] > prev["rank"]):
                before = f"{de(old[name]['points'])}" if name in old else "außerhalb der Top 10"
                out.append(f"– Vorbeigezogen: {name} ({before} → {de(r['points'])} Punkte)")
    out.append("So rechnet die DFB-Rangliste: Jedes Ergebnis zählt ein Jahr und fällt danach heraus, "
               "schwächere Ergebnisse können als Streichergebnis wegfallen. Punkte ändern sich deshalb "
               "bei jeder Neuberechnung, auch ohne neues Turnier.")
    if cur.get("calculated"):
        out.append(f"Aktueller Stand: berechnet am {dmy(cur['calculated'])} (Ophardt).")
    return out


def explain_fie(prev, cur):
    if not cur.get("rank"):
        return []
    out = []
    if prev and prev.get("rank"):
        out.append(f"Seit {prev['label']}:" if prev.get("label") else f"Seit dem {dmy(prev.get('date'))}:")
        out += _movement(prev, cur)
        ob = {b["key"]: b for b in prev.get("breakdown") or []}
        nb = {b["key"]: b for b in cur.get("breakdown") or []}
        if ob:
            out += [f"– Neu gewertet: {b['label']} (+{de(b['points'])})" for k, b in nb.items() if k not in ob and b["counted"]]
            out += [f"– Weggefallen: {b['label']} (−{de(b['points'])})" for k, b in ob.items() if k not in nb and b["counted"]]
            out += [f"– Jetzt Streichergebnis: {b['label']} ({de(b['points'])})" for k, b in nb.items()
                    if k in ob and ob[k]["counted"] and not b["counted"]]
    counted = [b for b in cur.get("breakdown") or [] if b["counted"]]
    dropped = [b for b in cur.get("breakdown") or [] if not b["counted"]]
    if counted:
        out.append("Aktuell gewertet:")
        out += [f"– {b['label']}: {de(b['points'])}" for b in counted]
    out += [f"– Streichergebnis, zählt nicht: {b['label']} ({de(b['points'])})" for b in dropped]
    out.append("So rechnet die FIE-Weltrangliste: Gewertet werden die Ergebnisse der letzten zwölf Monate. "
               "Die Punkte eines Turniers fallen weg, sobald es im neuen Jahr wieder ausgetragen wird. "
               "Es zählt nur eine begrenzte Zahl bester Ergebnisse, der Rest wird gestrichen.")
    return out


def rank_change(label, o, n):
    if not (o or {}).get("rank") or not (n or {}).get("rank"):
        return None
    if (o["rank"], o.get("points")) == (n["rank"], n.get("points")):
        return None
    arrow = "↑" if n["rank"] < o["rank"] else "↓" if n["rank"] > o["rank"] else "→"
    return (f"{label}: Platz {o['rank']} → {n['rank']} {arrow} "
            f"({de(o.get('points'))} → {de(n.get('points'))} Punkte)")


PHOTO_ARCHIVE_PUBLIC = "https://www.fechten.org/service/foto-archiv"  # öffentliche Seite mit Nutzungsbedingungen


def at(url, text):
    """Link mit Text-Fragment: Safari/Chrome springen direkt zur Fundstelle (ohne Treffer: Seitenanfang)."""
    return f"{url}#:~:text={urllib.parse.quote(text)}"


def diff(old, new):
    """Änderungen als [{"text": ..., "url": ...}]; url nur, wenn es ein direktes Ziel gibt."""
    out = []

    def add(text, url=None, ella=False):  # ella: betrifft Ella direkt → Mail an alle (main)
        out.append({"text": text, **({"url": url} if url else {}), **({"ella": True} if ella else {})})

    fie_n, dfb_n = new.get("fie") or {}, new.get("dfb") or {}
    surname = (new.get("name") or "").split()[-1:]
    first = (new.get("name") or "Ella").split()[0]
    for label, o, n, url in (("FIE-Weltrangliste", old.get("fie"), fie_n, fie_n.get("ranking_url")),
                             ("DFB-Rangliste", old.get("dfb"), dfb_n, dfb_n.get("url"))):
        c = rank_change(label, o, n)
        if c:
            add(c, at(url, surname[0]) if url and surname else url, ella=True)

    athlete = f"{FIE}/athletes/{new['fie_id']}" if new.get("fie_id") else None
    old_r = {r["key"]: r for r in old.get("results", [])}
    # Ältere Ergebnisse, die erst jetzt mitgeladen werden (z. B. Vorsaison, U20), sind keine Neuigkeit
    cutoff = (date.fromisoformat(new.get("updated", "9999-12-31")[:10]) - timedelta(days=14)).isoformat()  # ponytail: feste 14 Tage; spät nachgetragene Turniere bleiben stumm
    for r in new.get("results", []):
        o = old_r.get(r["key"])
        r_url = r.get("url") or (athlete if r.get("source") == "FIE" else None)
        if not r_url:  # Ergebnis-News immer mit Direktlink: sonst Live-Link des Turniers im Ergebnis-Zeitraum
            r_url = next((e.get("live") for e in new.get("events", []) if e.get("live") and e["date"] <= str(r["date"]) <= (e.get("end") or e["date"])), None)
        if o is None:
            # gleiches Datum + Platz schon bekannt (anderer Quelle, z. B. erst manuell, dann dartagnan.live): keine Neuigkeit
            if str(r["date"]) >= cutoff and not any((x.get("date"), x.get("place")) == (r["date"], r["place"]) for x in old_r.values()):
                # Top 10 national bzw. Top 32 international (FIE oder "international": true in manual.json)
                intl = r.get("source") == "FIE" or r.get("international")
                top = str(r["place"]).isdigit() and int(r["place"]) <= (32 if intl else 10)
                add(f"{'BREAKING NEWS! ' if top else ''}Neues Ergebnis: {r['name']}: Platz {r['place']} für {first}", r_url, ella=True)
        elif o.get("place") != r.get("place"):
            add(f"Ergebnis geändert: {r['name']}: Platz {o.get('place')} → {r.get('place')}", r_url, ella=True)
        if r.get("photos") and r.get("photos") != (o or {}).get("photos") and str(r["date"]) >= cutoff:
            # Turnier nur nennen, wenn es nicht schon im Albumtitel steht (keine Dopplung)
            same = _fold(r.get("city")) and _fold(r.get("city")) in _fold(r["photos"])
            add(f"Neue Fotos im DFB-Fotoarchiv: {r['photos']}" + ("" if same else f" ({r['name']})"),
                PHOTO_ARCHIVE_PUBLIC)

    old_e = {e["key"]: e for e in old.get("events", [])}
    for e in new.get("events", []):
        o = old_e.get(e["key"])
        if o is None:
            add(f"Neuer Termin: {e['name']} ({dmy(e['date'])}), {e.get('status')}", e.get("url"),
                ella=str(e.get("status") or "").startswith("Gemeldet"))
            continue
        if o.get("status") != e.get("status") and e.get("status") == "Nicht relevant":
            add(f"{e['name']}: Ella nimmt nicht teil", e.get("url"))  # nur Feed, keine Mail an alle
        elif o.get("status") != e.get("status"):
            add(f"{e['name']}: {o.get('status')} → {e.get('status')}", e.get("url"), ella=True)
        if o.get("date") != e.get("date"):
            add(f"{e['name']} verschoben: {dmy(o['date'])} → {dmy(e['date'])}", e.get("url"))
    return out


# ---------- Schreiben ----------

def append_history(path, state, today):
    rows = list(csv.DictReader(path.open(encoding="utf-8"))) if path.exists() else []
    last = {r["source"]: r for r in rows}
    new = []
    for src, d in (("FIE", state["fie"]), ("DFB", state["dfb"])):
        if d.get("rank") and (src not in last or (last[src]["rank"], last[src]["points"]) != (str(d["rank"]), str(d["points"]))):
            new.append({"date": today.isoformat(), "source": src, "rank": d["rank"], "points": d["points"]})
    with path.open("a", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, ["date", "source", "rank", "points"])
        if not rows:
            w.writeheader()
        w.writerows(new)


def ics(events, name, stamp):
    """Kalender-Abo (RFC 5545): ganztägige Termine, stabile UIDs, Status in der Beschreibung."""
    def esc(s):  # Steuerzeichen/CR raus (sonst ließen sich eigene Kalenderzeilen einschleusen), dann RFC-Escaping
        s = re.sub(r"[\x00-\x09\x0b-\x1f\x7f]", "", str(s or "").replace("\r\n", "\n").replace("\r", "\n"))
        return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")

    def fold(line):  # Zeilen > 75 Bytes umbrechen (Folgezeile beginnt mit Leerzeichen), Umlaute = 2 Bytes
        parts, cur = [], ""
        for ch in line:
            if len((cur + ch).encode()) > (75 if not parts else 74):
                parts.append(cur)
                cur = ""
            cur += ch
        return "\r\n ".join(parts + [cur])

    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//fechten-dashboard//DE", "CALSCALE:GREGORIAN",
             "METHOD:PUBLISH", f"X-WR-CALNAME:{esc(name)} Fechten", "REFRESH-INTERVAL;VALUE=DURATION:PT12H",
             "X-PUBLISHED-TTL:PT12H"]
    for e in events:
        if "Nicht relevant" in str(e.get("status")):
            continue
        try:
            start = date.fromisoformat(str(e["date"]))
            end = date.fromisoformat(str(e.get("end") or e["date"]))
        except ValueError:
            continue
        url = str(e.get("url") or "")
        desc = f"Status: {e.get('status')}" + (f"\n{url}" if re.match(r"^https?://", url) else "")
        uid = re.sub(r"[^A-Za-z0-9-]+", "-", e["key"]).strip("-")
        lines += ["BEGIN:VEVENT", f"UID:{uid}@fechten-dashboard", f"DTSTAMP:{stamp}",
                  f"DTSTART;VALUE=DATE:{start:%Y%m%d}", f"DTEND;VALUE=DATE:{end + timedelta(days=1):%Y%m%d}",
                  f"SUMMARY:{esc(e['name'])}", f"LOCATION:{esc(e.get('city'))}", f"DESCRIPTION:{esc(desc)}",
                  "TRANSP:TRANSPARENT", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(fold(line) for line in lines) + "\r\n"


def xmas(feed, today):
    """Am 24.12. einmal "Frohes Fecht!" mit Link zum animierten Weihnachtsbild (das Dashboard zeigt es an dem Tag oben)."""
    if today.strftime("%m-%d") != "12-24" or any(c.get("date") == today.isoformat() and c["text"] == "Frohes Fecht!" for c in feed):
        return []
    return [{"text": "Frohes Fecht!", "url": "https://cornellix.github.io/fechten-dashboard/weihnachten.webp"}]


def manual_news(feed, manual):
    """Eigene Meldungen aus manual.json → "news" (z. B. Konkurrenz storniert), jede nur einmal im Feed."""
    seen = {c["text"] for c in feed}
    return [{"text": n["text"], **({"url": n["url"]} if n.get("url") else {})}
            for n in manual.get("news", []) if n.get("text") and n["text"] not in seen]


def main():
    cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    manual = json.loads((ROOT / "manual.json").read_text(encoding="utf-8"))
    DATA.mkdir(parents=True, exist_ok=True)
    state_path, changes_path = DATA / "state.json", DATA / "changes.json"
    old = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    today = date.today()

    new = build_state(cfg, manual, old, today)
    changes = diff(old, new) if old else [{"text": "Dashboard gestartet, ab jetzt werden Änderungen erfasst."}]

    state_path.write_text(json.dumps(new, ensure_ascii=False, indent=1), encoding="utf-8")
    feed = json.loads(changes_path.read_text(encoding="utf-8")) if changes_path.exists() else []
    changes = xmas(feed, today) + manual_news(feed, manual) + changes
    ella = [c for c in changes if c.pop("ella", False)]  # Flag nicht in den Feed schreiben
    feed = [{"date": today.isoformat(), **c} for c in changes] + feed
    changes_path.write_text(json.dumps(feed, ensure_ascii=False, indent=1), encoding="utf-8")
    append_history(DATA / "history.csv", new, today)
    stamp = new["updated"][:16].replace("-", "").replace(":", "") + "00Z"  # 2026-11-16T11:32 -> 20261116T113200Z
    (DATA / "termine.ics").write_bytes(ics(new["events"], cfg["name"], stamp).encode("utf-8"))

    for c in changes:
        print("•", c["text"])
    for e in new["errors"]:
        print("FEHLER", e)
    if ella and os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
            fh.write(mail_output(ella))


def mail_output(ella):
    """GITHUB_OUTPUT für die Mail an alle: Betreff + Text. Texte stammen teils von fremden Seiten:
    Zeilenumbrüche raus, zufälliger Begrenzer gegen eingeschleuste Outputs."""
    one = lambda x: " ".join(str(x).split())
    lines = [f"• {one(c['text'])}" + (f"\n  {''.join(c['url'].split())}" if c.get("url") else "") for c in ella]
    body = "\n".join(lines + ["", "Dashboard: https://cornellix.github.io/fechten-dashboard/"])
    first = one(ella[0]["text"])
    subject = f"Ella: {first}" if len(ella) == 1 else f"Ella: {len(ella)} Neuigkeiten"
    delim = f"EOF_{secrets.token_hex(16)}"
    return f"send=true\nsubject={subject[:150]}\nbody<<{delim}\n{body}\n{delim}\n"


if __name__ == "__main__":
    main()
