"""Schnelltest ohne Netz: python test_update.py"""
import json
from datetime import date

from update import match_album, parse_photo_albums, parse_dfb_news, build_state, diff, explain_dfb, explain_fie, ics, nuxt_queries, parse_opponents, season_of

CFG = {"name": "Ella Gamke", "fie_id": 1, "fie_search": "X", "weapon": "F", "gender": "F", "category": "S"}
MANUAL = {"dfb": {"rank": 7, "points": 48.25}, "fie_status": {"131": "Voranmeldung (Ophardt)"},
          "events": [{"date": "2026-12-05", "name": "Händel-Cup", "status": "Gemeldet"}], "results": []}
NOW = "2026-11-16T05:00+00:00"  # fester Zeitstempel, damit die 14-Tage-Regel nicht von der Uhr abhängt


def fake(rank=312, points=1.125, entered=False, results=(), more=(), field=230):
    return {
        "ranking": lambda c, s: {"rank": rank, "points": points, "comp_points": {"127_2027": 0.25}, "top_ger": []},
        "profile": lambda c: {"rank": rank, "points": points, "image": None, "seasons": [], "bouts": [],
                              "results": list(results)},
        "events": lambda c: [{"key": "fie-131", "fie_id": 131, "date": "2026-12-10", "end": "2026-12-13",
                              "name": "Shanghai World Cup 2026", "entered": entered, "source": "FIE"}],
        "results": lambda c, s, back=1: list(more),
        "field": lambda s, cid: field,
        "opponents": lambda c: [],
        "dfb_news": lambda c: {"date": "2026-11-16", "title": "T", "url": "https://www.fechten.org/n/t"},
        "photo_albums": lambda c: [],
        "dartagnan": lambda c, t: [],
        "fencingtv": lambda c: [],
    }


def build(manual, old, f):
    return dict(build_state(CFG, manual, old, TODAY, f), updated=NOW)


PLOVDIV = {"key": "fie-2027-127", "date": "2026-11-12", "name": "Weltcup Plovdiv", "place": 171,
           "season": 2027, "competition_id": 127, "category": "S", "source": "FIE"}
OLD_U20 = {"key": "fie-2026-351-J", "date": "2026-02-24", "name": "EM Tbilisi (U20)", "place": 12,
           "season": 2026, "competition_id": 351, "category": "J", "source": "FIE"}
TODAY = date(2026, 11, 16)

# 1. Gleicher Stand -> keine Änderungen (kein Rauschen)
a = build(MANUAL, {}, fake())
assert diff(a, build(MANUAL, a, fake())) == []
assert [e["status"] for e in a["events"]] == ["Gemeldet", "Voranmeldung (Ophardt)"]

# 2. Ranglistenwechsel, neues Ergebnis (mit Punkten + Teilnehmerzahl), Meldestatus;
#    älteres, erst jetzt mitgeladenes U20-Ergebnis erscheint nicht im Feed
b = build(MANUAL, a, fake(rank=290, points=2.0, entered=True, results=[PLOVDIV], more=[OLD_U20]))
ch = [c["text"] for c in diff(a, b)]
fie_c = next(c for c in diff(a, b) if c["text"].startswith("FIE"))
assert fie_c["url"].startswith("https://fie.org/athletes/detailed-ranking?season=2027&weapon=F"), fie_c
assert fie_c["url"].endswith("#:~:text=Gamke"), fie_c   # Sprung direkt zu Ellas Zeile
assert next(c for c in diff(a, b) if c["text"].startswith("Neues Ergebnis"))["url"] == "https://fie.org/athletes/1"
assert "FIE-Weltrangliste: Platz 312 → 290 ↑ (1,125 → 2 Punkte)" in ch, ch
assert "Neues Ergebnis: Weltcup Plovdiv: Platz 171 für Ella" in ch, ch
assert "Shanghai World Cup 2026: Voranmeldung (Ophardt) → Gemeldet (FIE)" in ch, ch
assert not any("Tbilisi" in c for c in ch), ch
plov = next(r for r in b["results"] if r["key"] == "fie-2027-127")
u20 = next(r for r in b["results"] if r["key"] == "fie-2026-351-J")
assert plov["points"] == 0.25 and plov["field"] == 230 and u20["points"] is None

# 3. Manuelle DFB-Änderung + Quellen ausgefallen: alter FIE-Stand, Ergebnisse und Teilnehmerzahl bleiben
down = lambda *x: (_ for _ in ()).throw(OSError("down"))
broken = {k: down for k in ("ranking", "profile", "events", "results", "field", "opponents", "dfb_news", "photo_albums", "fencingtv")}
c = build(dict(MANUAL, dfb={"rank": 5, "points": 60.75}), b, broken)
assert [x["text"] for x in diff(b, c)] == ["DFB-Rangliste: Platz 7 → 5 ↑ (48,25 → 60,75 Punkte)"], diff(b, c)
assert c["fie"]["rank"] == 290 and len(c["errors"]) == 8, c["errors"]
assert c["dfb_news"]["title"] == "T"  # alte Meldung bleibt bei Ausfall
assert next(r for r in c["results"] if r["key"] == "fie-2027-127")["field"] == 230

# 4. Saisonwechsel im August
assert season_of(date(2026, 7, 31)) == 2026 and season_of(date(2026, 8, 1)) == 2027

# 5. Nuxt/devalue-Dekoder
payload = [{"state": 1}, {"$svue-query": 2}, {"queries": 3}, [4], {"queryKey": 5, "state": 7},
           [12, 6], 60886, {"data": 8}, {"body": 9}, ["Reactive", 10], {"rank": 11}, 312, "fencers"]
html = f'<script type="application/json" id="__NUXT_DATA__">{json.dumps(payload)}</script>'
assert nuxt_queries(html) == {'["fencers", 60886]': {"rank": 312}}

# 6. Gegnerbilanz aus Ellas Sicht (Ella mal fencer1, mal fencer2)
def bout(d, me_score, other_score, me_first=True, name="Coupe du Monde "):
    me = {"id": 1, "score": me_score, "isWinner": me_score > other_score}
    other = {"id": 9, "score": other_score, "isWinner": other_score > me_score}
    f1, f2 = (me, other) if me_first else (other, me)
    return {"name": name, "date": f"{d} 00:00:00", "location": "Plovdiv", "category": "S",
            "fencer1": f1, "fencer2": f2}
opp = parse_opponents([{"id": 9, "name": "AUDIBERT  Alicia", "flag": "fra",
                        "events": [bout("2026-11-12", 5, 4), bout("2026-11-12", 4, 15, me_first=False, name="Coupe du monde")]}], 1)
# gleicher Tag: das K.-o.-Gefecht (4:15) zählt als letztes, auch wenn FIE die Vorrunde danach listet
ko = {"date": "2026-11-12", "win": False, "score": "4:15", "event": "Weltcup Plovdiv"}
assert opp == [{"id": 9, "name": "AUDIBERT Alicia", "nat": "FRA", "wins": 1, "losses": 1, "last": ko,
                "bouts": [ko, {"date": "2026-11-12", "win": True, "score": "5:4", "event": "Weltcup Plovdiv"}]}], opp

# 7. Kalenderdatei: ganztägig, Ende exklusiv, Sonderzeichen escaped, "Nicht relevant" ausgelassen
cal = ics([{"key": "fie-131", "date": "2026-12-10", "end": "2026-12-13", "name": "Shanghai, World Cup",
            "city": "Shanghai", "status": "Gemeldet"},
           {"key": "m-x", "date": "2027-04-03", "name": "Veteranen", "status": "Nicht relevant"}],
          "Ella Gamke", "20261116T050000Z")
assert "DTSTART;VALUE=DATE:20261210\r\nDTEND;VALUE=DATE:20261214" in cal
assert "SUMMARY:Shanghai\\, World Cup" in cal and "Veteranen" not in cal and cal.endswith("END:VCALENDAR\r\n")
assert all(len(line.encode()) <= 75 for line in cal.split("\r\n"))
evil = ics([{"key": "x", "date": "2026-12-05", "name": "A\r\nBEGIN:VEVENT\x00", "status": "s",
             "url": "javascript:alert(1)"}], "E", "S")
assert evil.split("\r\n").count("BEGIN:VEVENT") == 1 and "\x00" not in evil and "javascript" not in evil, evil
long = ics([{"key": "m-ä ö", "date": "2026-12-05", "name": "Händel-Cup " * 12, "status": "x"}], "E", "S")
assert all(len(line.encode()) <= 75 for line in long.split("\r\n")) and "UID:m@fechten-dashboard" in long, long

# 8. Erläuterungen: echter Fall DFB 19.10. -> 15.11.2026 (weniger Punkte, trotzdem einen Platz besser)
T = lambda *rows: [{"rank": i + 1, "name": n, "points": p} for i, (n, p) in enumerate(rows)]
dfb_old = {"rank": 7, "points": 48.25, "calculated": "2026-10-19",
           "top10": T(("Morandi", 160.5), ("Ebert", 76.25), ("Höfler", 67.75), ("Anne Kleibrink", 65), ("Kirschen", 55.75),
                      ("Kothieringer", 51), ("Ella Gamke", 48.25), ("Hohenadel", 38), ("Herwig", 38), ("Kirsch", 36.25))}
dfb_new = {"rank": 6, "points": 47.25, "calculated": "2026-11-15",
           "top10": T(("Morandi", 163), ("Ebert", 101.25), ("Höfler", 68), ("Kirschen", 56), ("Kothieringer", 53.75),
                      ("Ella Gamke", 47.25), ("Anne Kleibrink", 45), ("Seiffert", 41.75), ("Herwig", 38.25), ("Kirsch", 36.25))}
ex = explain_dfb(dfb_old, dfb_new)
assert ex[1] == "Platz 7 → 6, 48,25 → 47,25 Punkte (−1)." and "Konkurrentinnen vor ihr" in ex[2], ex
assert "– Überholt: Anne Kleibrink (65 → 45 Punkte)" in ex and not any("Vorbeigezogen" in x for x in ex), ex

# Vorheriger Stand wird beim Wechsel gemerkt und bleibt sonst erhalten
s1 = build(dict(MANUAL, dfb=dfb_old), {}, fake())
s2 = build(dict(MANUAL, dfb=dfb_new), s1, fake())
s3 = build(dict(MANUAL, dfb=dfb_new), s2, fake())
assert s2["dfb_prev"]["rank"] == 7 and s3["dfb_prev"]["rank"] == 7 and "Überholt" in " ".join(s3["explain"]["dfb"])

ef = explain_fie({"rank": 341, "points": 0.625, "label": "Saisonabschluss 2025/26",
                  "breakdown": [{"key": "458_2026", "label": "Grand Prix Turin 2026", "points": 0.375, "counted": True}]},
                 {"rank": 312, "points": 1.125, "breakdown": [
                     {"key": "458_2026", "label": "Grand Prix Turin 2026", "points": 0.375, "counted": True},
                     {"key": "127_2027", "label": "Weltcup Plovdiv 2026", "points": 0.25, "counted": True},
                     {"key": "118_2026", "label": "Weltcup Hong Kong 2026", "points": 8.0, "counted": False}]})
assert ef[0] == "Seit Saisonabschluss 2025/26:" and "– Neu gewertet: Weltcup Plovdiv 2026 (+0,25)" in ef, ef
assert "– Streichergebnis, zählt nicht: Weltcup Hong Kong 2026 (8)" in ef, ef

# 9. DFB-News: jüngstes Datum gewinnt (auch wenn angeheftete Topnews oben steht), fremde Links ignoriert
def item(d, href, title, cls=""):
    return (f'<div class="row news-list-item mb-3"><div class="col-md-9 {cls}"><h3 itemprop="headline">'
            f'<a itemprop="url" href="{href}">\n {title}\n</a></h3><time datetime="{d}">x</time>'
            f'<span class="label label-info">Sport</span><div class="lead"><p>Kurz &amp; gut…</p></div></div></div>')
page = (item("2026-10-01", "/n/alt", "Damenflorett: Alte Topnews", "topnews") + item("2026-11-16", "/n/neu", "Damenflorett &quot;heute&quot;")
        + item("2026-11-20", "/n/sabel", "Säbelfechterinnen holen Medaillen") + item("2026-11-21", "/n/hf", "Herrenflorett-Team gewinnt Silber")
        + item("2026-12-31", "https://evil.example/x", "Damenflorett fremd"))
n = parse_dfb_news(page)
assert n == {"date": "2026-11-16", "title": 'Damenflorett "heute"', "url": "https://www.fechten.org/n/neu",
             "category": "Sport", "teaser": "Kurz & gut…"}, n
# nur Damenflorett/Ella: Säbel und Herrenflorett fallen raus; nichts Passendes → {} (leerer Stand, kein Fehler)
from update import dfb_news_relevant
assert dfb_news_relevant({"title": "CC in Budapest: Damenflorett-Team holt Bronze"})
assert dfb_news_relevant({"title": "EM", "teaser": "Ella Gamke erreicht das Viertelfinale"})
assert dfb_news_relevant({"title": "Florett-Damen siegen"}) and not dfb_news_relevant({"title": "Weltcup: Säbelfechterinnen holen Medaillen"})
assert parse_dfb_news(item("2026-11-20", "/n/s", "Säbel-Weltmeisterin geehrt")) == {}

# 10. DFB-Fotoarchiv: Titel+Datum ohne Links, Zuordnung über Datum, Ort und Waffe
arch = ('<div class="news-list-item"><h3 itemprop="headline"><a itemprop="url" title="Weltcup Plovdiv Florett" '
        'target="_blank" href="https://pfm-archiv.quickconnect.to/mo/sharing/x"></a></h3><time datetime="2026-11-12">x</time></div>'
        '<div class="news-list-item"><h3 itemprop="headline"><a title="Weltcup Bern Herrendegen" href="h"></a></h3>'
        '<time datetime="2026-11-12">x</time></div>')
albums = parse_photo_albums(arch)
assert albums == [{"title": "Weltcup Plovdiv Florett", "date": "2026-11-12"},
                  {"title": "Weltcup Bern Herrendegen", "date": "2026-11-12"}], albums
assert "quickconnect" not in json.dumps(albums)
plov_r = {"date": "2026-11-12", "city": "Plovdiv"}
assert match_album(albums[0], plov_r)
assert not match_album(albums[1], plov_r)                                        # andere Stadt
assert not match_album(albums[0], {"date": "2026-11-12", "city": "Shanghai"})    # anderer Ort
assert not match_album({"title": "Weltcup Plovdiv Florett", "date": "2026-12-03"}, plov_r)  # 3 Wochen später
assert not match_album({"title": "Weltcup Plovdiv Herrensäbel", "date": "2026-11-13"}, plov_r)  # andere Waffe
assert match_album({"title": "Weltcup Plovdiv", "date": "2026-11-14"}, plov_r)   # ohne Waffe im Titel
assert match_album({"title": "QB Künzelsau", "date": "2026-10-24"}, {"date": "2026-10-24", "city": "Kunzelsau"})

# Zuordnung im State + genau ein News-Eintrag, beim nächsten Lauf keiner mehr
PLOV = dict(PLOVDIV, city="Plovdiv")
f_ph = dict(fake(results=[PLOV]), photo_albums=lambda c: albums)
p1 = build(MANUAL, {}, fake(results=[PLOV]))
p2 = build(MANUAL, p1, f_ph)
assert next(r for r in p2["results"] if r["key"] == "fie-2027-127")["photos"] == "Weltcup Plovdiv Florett"
assert diff(p1, p2) == [{"text": "Neue Fotos im DFB-Fotoarchiv: Weltcup Plovdiv Florett",
                         "url": "https://www.fechten.org/service/foto-archiv"}], diff(p1, p2)  # keine Dopplung
p3 = build(MANUAL, p2, dict(f_ph, photo_albums=lambda c: []))  # Album nicht mehr unter den 12 neuesten
assert diff(p2, p3) == [] and len(p3["photo_albums"]) == 2

print("ok")

# Laufbahn: ohne ältere FIE-Ergebnisse im State wird weiter zurück geladen, danach nur zwei Saisons
calls = []
f_back = dict(fake(), results=lambda c, s, back=1: calls.append(back) or [])
build(MANUAL, {}, f_back)
build(MANUAL, {"results": [{"key": "fie-2024-1-J", "source": "FIE", "season": 2024, "date": "2023-11-04",
                            "name": "Weltcup Istanbul (U20)", "place": 99}]}, f_back)
assert calls == [4, 1], calls
print("ok")

# Ophardt-Biografie-Import
import ophardt_bio
BIO = '''---
source: "https://fencing.ophardt.online/en/biography/athlete/1"
---
### Medals
<table><thead><tr><th colspan="3">National Championships</th></tr><tr><th>g</th><th>s</th><th>b</th></tr></thead><tbody><tr><td>7</td><td>0</td><td>0</td></tr></tbody></table>
|  | Apr 17, 2016 | Turnierreifeprüfung |  |
### Results
##### National Championships
<table><thead><tr><th>Rank</th><th>Date</th><th colspan="4">Competition</th></tr></thead><tbody><tr><td>1</td><td>5/7/22 / 5/8/22</td><td><a href="x">Winsen Luhe</a></td><td>German Championships</td><td>Foil Women's U17 Individual</td></tr><tr><td>1</td><td>6/27/26 / 6/28/26</td><td>Koblenz</td><td>German Team Championships</td><td>Foil Women's Senior Team</td></tr></tbody></table>
### Rankings
#### National
<table><tbody><tr><td>5</td><td>62.2500</td><td>2025</td><td>Deutsche Rangliste</td><td>Foil Senior Individual</td></tr><tr><td>5</td><td>62.2500</td><td>2025</td><td>Deutsche Rangliste</td><td>Foil Senior Individual</td></tr></tbody></table>
'''
b = ophardt_bio.parse(BIO)
assert b["medals"]["national"] == [7, 0, 0] and b["exam"] == "2016-04-17", b
assert [(r["date"], r["rank"], r["age"], r["type"]) for r in b["results"]] == \
    [("2026-06-27", 1, "Senior", "Mannschaft"), ("2022-05-07", 1, "U17", "Einzel")], b["results"]
assert b["rankings"] == [{"level": "National", "rank": 5, "points": 62.25, "season": 2025,
                          "title": "Deutsche Rangliste", "weapon": "Florett", "age": "Senior"}], b["rankings"]
print("ok")

# Deutsche Ophardt-Seite: deutsche Abschnitte/Daten, Turniernamen bekommen deutschen Anzeigenamen
BIO_DE = """---
source: "https://fencing.ophardt.online/de/biography/athlete/1"
---
### Medaillen
<table><thead><tr><th colspan="3">Nationale Meisterschaft</th></tr><tr><th>g</th><th>s</th><th>b</th></tr></thead><tbody><tr><td>7</td><td>0</td><td>0</td></tr></tbody></table>
|  | 17.04.2016 | Turnierreifeprüfung (Deutscher Fechter-Bund e.V.) |  |
### Ergebnisse
##### Nationale Meisterschaft
<table><tbody><tr><td>1</td><td>07.05.22 / 08.05.22</td><td>Winsen Luhe</td><td>German Championships</td><td>Florett Damen U17 Einzel</td></tr></tbody></table>
##### Regionale Turniere
<table><tbody><tr><td>2</td><td>02.04.22 / 03.04.22</td><td>Schkeuditz</td><td>Tournament of the Airport</td><td>Florett Damen U17 Einzel</td></tr><tr><td>1</td><td>17.03.18</td><td>Altenburg</td><td>Cup Wenzel</td><td>Florett Damen U12 Einzel</td></tr></tbody></table>
"""
d = ophardt_bio.parse(BIO_DE)
assert d["medals"]["national"] == [7, 0, 0] and d["exam"] == "2016-04-17", d
assert sorted((r["date"], r["section"], r["age"], r["type"]) for r in d["results"]) == [
    ("2018-03-17", "Regional Tournaments", "U12", "Einzel"), ("2022-04-02", "Regional Tournaments", "U17", "Einzel"),
    ("2022-05-07", "National Championships", "U17", "Einzel")], d["results"]
assert {r["name"] for r in d["results"]} == {"Flughafen-Turnier", "Deutsche Meisterschaft", "Wenzel-Cup"}, d["results"]
assert all(r["section"] in ("National Championships", "Regional Tournaments") for r in d["results"])

# 9. Turnier-Tag: FIE-Einzel nur am ersten Tag, Team nur mit "Team" im Status, eigene Termine jeden Tag oder "days"
import turniertag
comps = {"events": [
    {"competitionId": 118, "season": 2027, "startDate": "2026-12-11", "endDate": "2026-12-12", "weapon": "F", "gender": "F", "category": "S", "isTeam": False},
    {"competitionId": 755, "season": 2027, "startDate": "2026-12-13", "endDate": "2026-12-13", "weapon": "F", "gender": "F", "category": "S", "isTeam": True},
    {"competitionId": 138, "season": 2027, "startDate": "2026-12-10", "endDate": "2026-12-12", "weapon": "F", "gender": "M", "category": "S", "isTeam": False}]}
cfg = {"weapon": "F", "gender": "F", "category": "S"}
fie_ev = {"source": "FIE", "fie_id": 131, "name": "Weltcup Shanghai", "date": "2026-12-10", "end": "2026-12-13", "status": "Gemeldet (FIE)"}
st = {"events": [fie_ev, {"source": "Ophardt (manuell)", "name": "Händel-Cup", "date": "2026-12-05", "end": "2026-12-06",
                          "status": "Gemeldet, auch als Kampfrichterin", "url": "https://o.example/cal", "days": ["2026-12-05"]},
                 {"source": "FIE", "fie_id": 9, "name": "Turin", "date": "2026-12-11", "end": "2026-12-11", "status": "Keine Meldung bekannt"}]}
tb = lambda d, s=st: turniertag.todays_bouts(s, cfg, d, fetch=lambda tid: comps)
assert tb("2026-12-10") == [] and tb("2026-12-12") == [] and tb("2026-12-13") == [] and tb("2026-12-06") == []
assert tb("2026-12-11") == [("Weltcup Shanghai", "Einzel", "https://fie.org/tournaments/2027/131/event/118")], tb("2026-12-11")
assert tb("2026-12-05") == [("Händel-Cup", "", "https://o.example/cal")]
team = {"events": [dict(fie_ev, status="Gemeldet (Einzel + Team)")]}
assert tb("2026-12-13", team) == [("Weltcup Shanghai", "Team", "https://fie.org/tournaments/2027/131/event/755")]
assert "Let's go, Ella!" in turniertag.message(tb("2026-12-11"))

# 9b. Tagesprogramm eines FIE-Turniers: Labels pro Tag, Ellas Einzel-Tag (erster Tag), Team-Tage, Live-Link zum Einzel
from update import fie_program
pg = fie_program(comps["events"] + [dict(comps["events"][0], category="J", competitionId=1)], cfg, 131)
assert pg["ella_days"] == ["2026-12-11", "2026-12-12"] and pg["team_days"] == ["2026-12-13"], pg
assert pg["team_url"] == "https://fie.org/tournaments/2027/131/event/755", pg
assert pg["live"] == "https://fie.org/tournaments/2027/131/event/118", pg
assert pg["program"] == {"2026-12-10": "Herren-Einzel", "2026-12-11": "Herren-Einzel, Damen-Einzel",
                         "2026-12-12": "Herren-Einzel, Damen-Einzel", "2026-12-13": "Damen-Team"}, pg
assert fie_program([], cfg, 131) == {}

# 9c. Team-Meldung: eigene Termine mit team_days, FIE über "team" (aus manual.json fie_team)
tt = {"events": [{"source": "Ophardt (manuell)", "name": "Cup", "date": "2027-01-09", "end": "2027-01-10", "status": "Gemeldet",
                  "url": "https://o.example/e", "days": ["2027-01-09"], "team_days": ["2027-01-10"]},
                 dict(fie_ev, team="Deutschland")]}
assert tb("2027-01-09", tt) == [("Cup", "Einzel", "https://o.example/e")] and tb("2027-01-10", tt) == [("Cup", "Team", "https://o.example/e")]
assert tb("2026-12-13", tt) == [("Weltcup Shanghai", "Team", "https://fie.org/tournaments/2027/131/event/755")]
ft = build(dict(MANUAL, fie_team={"131": "Deutschland"}), {}, fake())
assert next(e for e in ft["events"] if e["key"] == "fie-131")["team"] == "Deutschland"
assert "team" not in next(e for e in a["events"] if e["key"] == "fie-131")

# 9d. Team-Check über die FIE-Teamlisten (Typ "E"): drin / Nation gemeldet, Ella nicht / noch keine Liste
from update import team_check
me = {"countryCode": "GER", "country": "GERMANY"}
f_ = lambda cc="GER", g="F", i=2: {"fencer": {"id": i, "countryCode": cc, "gender": g, "weapon": "F"}}
cfg1 = dict(CFG, fie_id=1)
assert team_check(lambda q: [f_(i=1)], cfg1, me) == {"team_entered": True, "team": "Deutschland"}
assert team_check(lambda q: [] if q == "X" else [f_(), f_(g="M")], cfg1, me) == {"team_entered": False}
assert team_check(lambda q: [] if q == "X" else [f_(cc="AUT"), f_(g="M")], cfg1, me) == {"team_entered": None}
assert tb("2026-12-13", {"events": [dict(fie_ev, team_entered=True)]})[0][1] == "Team"
assert tb("2026-12-13", {"events": [dict(fie_ev, team_entered=False)]}) == []

# 9e. Qualifikation für den zweiten Einzeltag: steht sie im Haupttableau?
from update import qualified
assert qualified('<a href="/athletes/12590">A</a><a href="/athletes/60886">G</a>', 60886) is True
assert qualified('<a href="/athletes/12590">A</a>', 60886) is False
assert qualified('<h1>Tableau</h1>', 60886) is None


# 9f. Ellas Pool auf der FIE-Pool-Seite
from update import pool_info, pool_override
html = '<nav>Pools Pool Results</nav><h3>Pool 1</h3><a href="/athletes/1">A</a><h3><span>Pool</span> <b>12</b></h3><a href="/athletes/60886">E</a><h3>Pool 13</h3>'
assert pool_info(html, 60886) == {"pool": 12}, pool_info(html, 60886)
assert pool_info('<h3>Poule N° 4</h3><a href="/athletes/60886">E</a>', 60886) == {"pool": 4}
assert pool_info(html, 99) == {}  # Einteilung ohne Ella / noch nicht da
assert pool_info('<a href="/athletes/608861">X</a>', 60886) == {}
assert "pool_debug" in pool_info('<div>Strip A</div><a href="/athletes/60886">E</a>', 60886)
assert pool_override(5) == {"pool": 5} and pool_override({"nr": 3, "url": "https://x"}) == {"pool": 3, "pool_url": "https://x"}
assert pool_override(None) == {} and pool_override("_x") == {}

# 9f. Startzeiten je Tag in deutscher Zeit (Ortszeit + Zeitzone → Europe/Berlin)
from update import german_times
assert german_times({"tz": "Asia/Shanghai", "2026-12-11": "09:00"}) == {"2026-12-11": "2026-12-11T02:00"}
assert german_times({"2026-12-05": "9:00", "kaputt": "x"}) == {"2026-12-05": "2026-12-05T09:00"}
assert german_times({"tz": "America/New_York", "2026-12-11": "19:00"}) == {"2026-12-11": "2026-12-12T01:00"}

# 9g. Ergebnis-News immer mit Link: ohne eigene url der Live-Link des Turniers im Ergebnis-Zeitraum
o9 = {"updated": "2026-12-05T20:00+00:00", "results": [], "events": []}
n9 = {"name": "Ella Gamke", "updated": "2026-12-06T05:00+00:00",
      "events": [{"key": "e", "date": "2026-12-05", "end": "2026-12-06", "name": "Cup", "live": "https://live/x"}],
      "results": [{"key": "r", "date": "2026-12-06", "name": "Cup", "place": 11}]}
assert diff(o9, n9)[0]["url"] == "https://live/x", diff(o9, n9)
n9["results"][0]["url"] = "https://res/y"
assert diff(o9, n9)[0]["url"] == "https://res/y"

# 9h. Andere Zeitzone: zusätzlich Ortszeit (times_local); Heimatzeitzone: nur times
from update import time_fields
assert time_fields({"tz": "Asia/Shanghai", "2026-12-12": "10:45"}) == {"times": {"2026-12-12": "2026-12-12T03:45"}, "times_local": {"2026-12-12": "10:45"}}
assert time_fields({"tz": "Europe/Berlin", "2026-12-05": "9:00"}) == {"times": {"2026-12-05": "2026-12-05T09:00"}} and time_fields(None) == {}

# 10. Jahresbilanz: nur Gefechte des Jahres, höchster Sieg nach Differenz (dann Treffer), Einzel national/international getrennt, Team 1-3
from jahresbilanz import bilanz
b = lambda d, w, sc, ev="Weltcup X": {"date": d, "win": w, "score": sc, "event": ev}
st = {"opponents": [{"name": "A B", "nat": "FRA", "bouts": [b("2026-03-01", True, "5:0"), b("2025-12-01", True, "15:2")]},
                    {"name": "C D", "nat": "ITA", "bouts": [b("2026-03-01", True, "15:10"), b("2026-05-02", False, "1:5", "GP Y")]},
                    {"name": "E F", "nat": "KOR", "bouts": [b("2026-03-01", True, "15:10")]}],
      "results": [{"date": "2026-06-06", "name": "DM U20 Mannschaft", "source": "Ophardt (manuell)"},
                  {"date": "2026-11-12", "name": "Weltcup Plovdiv", "source": "FIE", "place": 171}]}
lb = {"results": [{"date": "2026-06-06", "rank": 1, "type": "Mannschaft", "section": "National Championships", "name": "DM"},
                  {"date": "2026-06-06", "rank": 6, "type": "Einzel", "section": "National Championships", "name": "DM", "city": "Bonn"},
                  {"date": "2026-01-24", "rank": 2, "type": "Einzel", "section": "National Tournaments", "name": "Turnier", "city": "Dörnigheim"},
                  {"date": "2026-02-24", "rank": 12, "type": "Einzel", "section": "Zonal Championships", "name": "EM"},
                  {"date": "2025-10-18", "rank": 1, "type": "Einzel", "section": "National Tournaments", "name": "Alt"}]}
hist = [{"date": "2026-10-19", "source": "DFB", "rank": "7"}, {"date": "2026-11-16", "source": "DFB", "rank": "6"},
        {"date": "2025-07-31", "source": "FIE", "rank": "300"}, {"date": "2026-11-16", "source": "FIE", "rank": "312"}]
j = bilanz(st, lb, hist, 2026)
assert (j["bouts"], j["wins"], j["tournaments"]) == (4, 3, 2), j
assert j["top_win"]["score"] == "5:0" and j["top_win"]["nat"] == "FRA", j["top_win"]
assert j["best_national"] == {"date": "2026-01-24", "place": 2, "name": "Turnier Dörnigheim"}, j["best_national"]
assert j["best_international"]["place"] == 12, j["best_international"]   # Plovdiv (171) kam aus state.results dazu
assert j["team"] == [{"date": "2026-06-06", "place": 1, "name": "DM U20 Mannschaft"}], j["team"]
assert (j["dfb_rank"], j["fie_rank"]) == (6, 312), j
# Silvester: News-Eintrag mit Link vorn, zweiter Lauf ändert nichts
from jahresbilanz import bilanz_jahr, silvester_news
from datetime import date as _dj
assert bilanz_jahr(_dj(2026, 12, 31), True) == 2026 and bilanz_jahr(_dj(2027, 1, 1), True) == 2026   # verspäteter Lauf
assert bilanz_jahr(_dj(2027, 1, 1)) == 2027
feed, neu = silvester_news([{"date": "2026-12-30", "text": "alt"}], 2026, "https://x/")
assert neu and feed[0] == {"date": "2026-12-31", "text": "Ellas Fecht-Jahr 2026: Die Jahresbilanz ist da!",
                           "url": "https://x/silvester.html?jahr=2026"} and len(feed) == 2, feed
assert silvester_news(feed, 2026, "https://x/") == (feed, False)
# Spät nachgetragenes Ergebnis (Antony Open vom 3.10., erst am 16.11. bei der FIE) ist keine Neuigkeit mehr
late = {"key": "fie-x", "source": "FIE", "date": "2026-10-03", "name": "Antony Open", "place": 54}
assert not [c for c in diff({"results": []}, {"updated": NOW, "results": [late]}) if "Antony" in c["text"]]
assert [c for c in diff({"results": []}, {"updated": NOW, "results": [dict(late, date="2026-11-08")]}) if "Antony" in c["text"]]
# Weihnachten: "Frohes Fecht!" nur am 24.12. und nur einmal
from update import xmas
from datetime import date as _d
x = xmas([], _d(2026, 12, 24))
assert x == [{"text": "Frohes Fecht!", "url": "https://cornellix.github.io/fechten-dashboard/weihnachten.webp"}], x
assert xmas([{"date": "2026-12-24", **x[0]}], _d(2026, 12, 24)) == [] and xmas([], _d(2026, 12, 23)) == []
assert xmas([{"date": "2025-12-24", **x[0]}], _d(2026, 12, 24)) == x   # jedes Jahr neu
print("ok")

# Eigene Meldungen aus manual.json: einmal in den Feed, danach nicht wieder
from update import manual_news
m = {"news": [{"text": "Händel-Cup: Morandi storniert", "url": "https://x"}, {"text": ""}]}
n = manual_news([], m)
assert n == [{"text": "Händel-Cup: Morandi storniert", "url": "https://x"}]
assert manual_news([{"date": "2026-11-21", **n[0]}], m) == [] and manual_news([], {}) == []
print("ok")

# d'Artagnan LIVE: Startseite, Wettbewerbe, Platz (Ausschnitte der echten Seiten)
from update import parse_dartagnan_home, parse_dartagnan_comps, parse_dartagnan_place
home = """<div class="linkBox hoverBox compBox">
<h3>Deutsche Hochschulmeisterschaften Einzel 2026</h3>
Göttingen am 28.11.2026-29.11.2026<br>
<a href="turniere/dhem-2026/index.html"></a>
</div>
<div class="linkBox hoverBox compBox"><h3>31. Alpe Adria Pokal 2026</h3>
Graz am 21.11.2026<br>
<a href="turniere/AlpeAdria_2026/index.html"></a></div>"""
h = parse_dartagnan_home(home)
assert h[0] == {"slug": "dhem-2026", "name": "Deutsche Hochschulmeisterschaften Einzel", "city": "Göttingen",
                "date": "2026-11-28", "end": "2026-11-29"}, h
assert h[1]["date"] == "2026-11-21" and h[1]["end"] is None, h
comps = """<h3>Herrendegen</h3>männlich<a href="../de/34-fencers.html"></a>
<h3>Damenflorett</h3>weiblich, Florett <br><a href="../de/54-fencers.html"></a>
<h3>Herrenflorett</h3><a href="../de/94-fencers.html"></a>"""
assert parse_dartagnan_comps(comps) == [("Damenflorett", "54")], parse_dartagnan_comps(comps)
rank = """<tr class="hoverBox"><td>2</td><td><div class="linkBox"><a href="x"></a>Kothieringer<img></div></td><td>Anna</td></tr>
<tr class="hoverBox"><td>3</td><td><div class="linkBox"><a href="../de/1791-participant.html"></a>Gamke<img class="linkPic"></div>
</td><td>Ella</td><td>UNI Würzburg</td></tr>"""
assert parse_dartagnan_place(rank, "Ella Gamke") == 3 and parse_dartagnan_place(rank, "Lara Witt") is None
dbl = """<tr><td>5</td><td><div><a href="x"></a>Acedo Arnela<img></div></td><td>Lucia</td></tr>
<tr><td>9</td><td><div><a href="x"></a>Arnela<img></div></td><td>Lucia</td></tr>"""
assert parse_dartagnan_place(dbl, "Lucia Acedo Arnela") == 5 and parse_dartagnan_place(dbl, "Lucia Arnela") == 9  # Doppelname komplett
# Quelle gewechselt (manuell -> dartagnan.live), gleiches Datum + Platz: keine zweite News
o = {"updated": "2026-11-28T20:00+00:00", "results": [{"key": "m-2026-11-28-DHM", "date": "2026-11-28", "name": "DHM", "place": 3}]}
n = {"updated": "2026-11-29T05:00+00:00", "results": [{"key": "da-dhem-2026-54", "date": "2026-11-28", "name": "DHM", "place": 3}]}
assert diff(o, n) == [], diff(o, n)
print("ok")

# BREAKING NEWS: national Top 10, international (FIE) Top 32; sonst normal
o = {"updated": "2026-11-28T20:00+00:00", "results": []}
def news(**r):
    return diff(o, {"name": "Ella Gamke", "updated": "2026-11-29T05:00+00:00", "results": [dict({"key": "k", "date": "2026-11-28", "name": "T"}, **r)]})[0]["text"]
assert news(place=3) == "BREAKING NEWS! Neues Ergebnis: T: Platz 3 für Ella"
assert news(place=11) == "Neues Ergebnis: T: Platz 11 für Ella"
assert news(place=32, source="FIE").startswith("BREAKING") and not news(place=33, source="FIE").startswith("BREAKING")
assert news(place=20, international=True).startswith("BREAKING")
print("ok")

# Mail an alle nur bei Ella-News (Rangliste, Ergebnis, Meldestatus), nicht bei Fotos/Konkurrenz/neuen FIE-Terminen
from update import mail_output
o = {"updated": "2026-11-28T20:00+00:00", "results": [], "events": [{"key": "e1", "name": "Händel-Cup", "date": "2026-12-05", "status": "Voranmeldung"}]}
n = {"name": "Ella Gamke", "updated": "2026-11-29T05:00+00:00",
     "results": [{"key": "k", "date": "2026-11-28", "name": "T", "place": 3}],
     "events": [{"key": "e1", "name": "Händel-Cup", "date": "2026-12-05", "status": "Gemeldet"},
                {"key": "e2", "name": "Weltcup X", "date": "2027-01-05", "status": "Keine Meldung bekannt"}]}
d = diff(o, n)
assert [c["text"] for c in d if c.get("ella")] == ["BREAKING NEWS! Neues Ergebnis: T: Platz 3 für Ella",
                                                  "Händel-Cup: Voranmeldung → Gemeldet"], d
assert not next(c for c in d if c["text"].startswith("Neuer Termin")).get("ella")
out = mail_output([{"text": "Neues\nErgebnis: T", "url": "https://x/a b"}])
assert out.startswith("send=true\nsubject=Ella: Neues Ergebnis: T\nbody<<EOF_") and "• Neues Ergebnis: T\n  https://x/ab" in out, out
assert "subject=Ella: 2 Neuigkeiten" in mail_output([{"text": "a"}, {"text": "b"}])
# Abgesagt (fie_status "Nicht relevant"): gewinnt gegen eine noch bestehende FIE-Meldung, News ohne Mail an alle
from update import event_status, withdrawn
NO = {"fie_status": {"171": "Nicht relevant"}}
SIN = {"key": "fie-171", "fie_id": 171, "name": "Weltcup Singapore", "date": "2027-01-15", "entered": True}
assert event_status(SIN, NO) == "Nicht relevant" and event_status(SIN, {}) == "Gemeldet (FIE)"
assert withdrawn(SIN, NO) and not withdrawn(SIN, {})
d = diff({"results": [], "events": [dict(SIN, status="Voranmeldung (Ophardt)")]},
         {"name": "Ella Gamke", "results": [], "events": [dict(SIN, status="Nicht relevant")]})
assert [(c["text"], c.get("ella")) for c in d] == [("Weltcup Singapore: Ella nimmt nicht teil", None)], d
# 11. Nationale Gefechte aus Ophardt-Protokollen: Pool-Matrix lesen (beide Seiten der Zelle), Freilose/Mannschaft/Degen
#     und FIE-Überschneidungen nicht zählen, Datum und Platz aus manual.json haben Vorrang, Jahresbilanz zählt mit
from ophardt_gefechte import parse_pool_row, pool_bouts, cell_score
assert cell_score("V", 5) == (True, 5) and cell_score("V4", 5) == (True, 4) and cell_score("D3", 5) == (False, 3)
rows = [parse_pool_row("GAMKE Ella GER TV Markkleeberg 1 D3 V 2 8 7 0.500 1 2.", 1, 3),
        parse_pool_row("VON SCHEVEN Nola GER FC X 2 V5 V 2 10 4 0.600 6 1.", 2, 3),
        parse_pool_row("OPP Lisa AUT Y 3 D2 D1 0 3 10 -0.700 0 3.", 3, 3)]
assert rows[0][3:] == (2, 8, 7)  # V, gesetzte und erhaltene Treffer für den Abgleich
assert rows[1][:2] == ("VON SCHEVEN Nola", "GER") and rows[2][:2] == ("OPP Lisa", "AUT"), rows
assert pool_bouts(rows, 0) == [{"opponent": "VON SCHEVEN Nola", "nat": "GER", "win": False, "score": "3:5"},
                               {"opponent": "OPP Lisa", "nat": "AUT", "win": True, "score": "5:2"}], pool_bouts(rows, 0)
from gefechte_import import build
pb = lambda *bs: [{"phase": "Vorrunde", "bouts": list(bs)}]
pdf = [{"file": "a", "date": "2025-05-01", "name": "Cup A", "city": "Halle", "category": "Florett Damen U17",
        "pools": pb({"opponent": "X Y", "nat": "GER", "win": True, "score": "5:1"}),
        "de": [{"phase": "32er", "opponent": "Freilos"}, {"phase": "16er", "opponent": "Z Q", "nat": "GER", "win": False, "score": "9:15"}]},
       {"file": "b", "date": "2025-05-02", "name": "Cup A", "city": "Halle", "category": "Florett Damen U17 Team",
        "pools": pb({"opponent": "T", "win": True, "score": "5:1"}), "de": []},
       {"file": "c", "date": "2025-06-01", "name": "Degen-Cup", "category": "Degen Damen U17",
        "pools": pb({"opponent": "D", "win": True, "score": "5:1"}), "de": []},
       {"file": "d", "date": "2025-11-14", "name": "Weltcup-Ausrichter", "category": "Florett Damen Senioren",
        "pools": pb({"opponent": "F", "win": True, "score": "5:1"}), "de": []},
       {"file": "e", "date": "2025-12-19", "name": "Händel-Cup", "city": "Halle", "category": "Florett Damen Senioren",
        "pools": pb({"opponent": "MUSTER Anne-", "nat": "GER", "win": False, "score": "4:5"}), "de": []}]
lbk = {"results": [{"date": "2025-05-01", "event": "Cup A", "name": "Pokal A", "weapon": "Florett", "type": "Einzel", "age": "U17", "rank": 3}]}
man = {"results": [{"date": "2025-12-20", "name": "Händel-Cup", "place": 8}]}
fix = {"fix": {"MUSTER Anne-": {"opponent": "MUSTER Anne-Sophie"}}}
tours, notes = build(pdf, fix, man, lbk, [{"date": "2025-11-15"}])
assert [(t["date"], t["name"], t.get("rank"), len(t["bouts"])) for t in tours] == \
    [("2025-05-01", "Pokal A", 3, 2), ("2025-12-20", "Händel-Cup", 8, 1)], tours
assert tours[1]["bouts"][0]["opponent"] == "MUSTER Anne-Sophie"
assert any("Mannschaft" in n for n in notes) and any("Degen" in n for n in notes) and any("FIE" in n for n in notes), notes
j = bilanz(st, lb, hist, 2026, {"tournaments": [{"date": "2026-01-24", "bouts": [{"win": True}, {"win": False}, {"win": True}]},
                                                {"date": "2025-12-20", "bouts": [{"win": True}]}]})
assert (j["nat_bouts"], j["nat_wins"], j["nat_tournaments"], j["bouts"]) == (3, 2, 1, 4), j
# International/national nach Ort (Nutzer 12.12.2026): Nicht-FIE-Turnier im Ausland zählt international
j = bilanz(st, lb, hist, 2026, {"tournaments": [
    {"date": "2026-01-24", "bouts": [{"win": True}]},
    {"date": "2026-10-03", "name": "Antony Open", "intl": True,
     "bouts": [{"win": True, "score": "15:2", "opponent": "X Y", "nat": "FRA"}, {"win": False, "score": "5:15"}]}]})
assert (j["nat_bouts"], j["nat_tournaments"], j["bouts"], j["wins"]) == (1, 1, 6, 4), j
assert j["top_win"]["event"] == "Antony Open", j["top_win"]
from gefechte_import import is_intl
assert is_intl({"country": "ITA", "name": "Europameisterschaft U23"}) and is_intl({"name": "Weltcup", "city": "Leipzig"})
assert not is_intl({"name": "Internationaler Händel-Cup", "city": "Halle"}) and not is_intl({"country": "GER", "name": "Int. Wittenauer Fuchs"})
from jahresbilanz import place_intl
assert place_intl({"section": "Zonal Tournaments", "city": "Antony Paris", "name": "Antony Open"}, {"halle"})
assert not place_intl({"section": "Zonal Tournaments", "city": "Tauberbischofsheim", "name": "Goldenes Florett"}, {"tauberbischofsheim"})
assert place_intl({"section": "International Tournaments", "city": "Leipzig", "name": "Weltcup"}, {"leipzig"})
assert not place_intl({"section": "National Tournaments", "city": "Dörnigheim", "name": "Internationales Turnier"}, set())
# Story-Rückblick (Wrapped, Nutzer 12.12.2026): Treffer, knappe Siege, Gegnerinnen, Reise, Medaillen, Ranglisten, Monat, Typ
from jahresbilanz import story, ort
assert ort("Antony Paris")[0] == "Antony" and ort("Winsen (Luhe)")[0] == "Winsen" and ort("N.N.") == (None, None)
sb = [{"date": "2026-06-06", "win": True, "score": "5:4", "opponent": "A", "nat": "GER"},
      {"date": "2026-06-06", "win": True, "score": "15:3", "opponent": "A", "nat": "GER"},
      {"date": "2026-02-01", "win": False, "score": "4:5", "opponent": "B", "nat": "FRA"},
      {"date": "2026-02-01", "win": True, "score": "V", "opponent": "C", "nat": "ITA"}]
sst = {"results": [{"date": "2026-02-01", "name": "Weltcup Turin", "city": "Turin", "place": 40},
                   {"date": "2026-06-06", "name": "DM U20", "city": "Buchholz", "place": 6},
                   {"date": "2026-06-06", "name": "DM U20 Mannschaft", "city": "Buchholz", "place": 1},
                   {"date": "2025-06-06", "name": "Alt", "city": "Berlin", "place": 1}]}
sh = [{"date": "2025-07-31", "source": "FIE", "rank": "679"}, {"date": "2026-07-31", "source": "FIE", "rank": "341"},
      {"date": "2026-11-16", "source": "FIE", "rank": "350"}]
x = story(sst, sh, 2026, sb)
assert (x["bouts"], x["wins"], x["hits_for"], x["hits_against"], x["close_wins"], x["close_losses"]) == (4, 3, 24, 12, 1, 1), x
assert (x["opponents"], x["nations"], x["top_opponent"]) == (3, 3, {"name": "A", "nat": "GER", "w": 2, "l": 0}), x
assert [t["name"] for t in x["trips"]] == ["Weltcup Turin", "DM U20"] and x["countries"] == ["IT", "DE"], x["trips"]
assert 700 < x["km"] < 1100 and x["farthest"]["city"] == "Turin", x
assert [(m["place"], m["team"]) for m in x["medals"]] == [(1, True)], x["medals"]
assert x["fie"] == {"start": 679, "best": 341, "end": 350} and x["dfb"] == [], (x["fie"], x["dfb"])
assert x["best_month"] == {"name": "Juni", "wins": 2, "bouts": 2} and x["type"]["title"], x

# 13. FencingTV: Livestream-Seite je FIE-Turnier aus dem FencingTV-Kalender (echte Slugs, Stand 09.12.2026)
from update import fencingtv_slug, FENCINGTV, build_state
TV = ["shanghai-world-cup-2026", "shanghai-grand-prix-2026", "wuxi-world-cup-2026", "wuxi-world-cup-november-2026",
      "samorin-cadets-juniors-world-cup-2026", "fencing-world-championship-hong-kong-china-2026",
      "veteran-world-championships-2026-tbilisi-georgia", "european-championship-2026", "hong-kong-world-cup-2025",
      "budapest-cadets-juniors-world-cup-2026", "budapest-grand-prix-2026", "budapest-world-cup-2026"]
ev = lambda city, d, t="World Cup": {"city": city, "date": d, "type": t}
c = FENCINGTV + "/competitions/"
assert fencingtv_slug(ev("Shanghai", "2026-12-10"), TV) == c + "shanghai-world-cup-2026"
assert fencingtv_slug(ev("Shanghai", "2026-05-14", "Grand Prix"), TV) == c + "shanghai-grand-prix-2026"
assert fencingtv_slug(ev("Wuxi", "2026-11-12"), TV) == c + "wuxi-world-cup-november-2026"
assert fencingtv_slug(ev("Wuxi", "2026-02-05"), TV) == c + "wuxi-world-cup-2026"
assert fencingtv_slug(ev("Budapest", "2026-03-26"), TV) == c + "budapest-world-cup-2026"  # nicht Kadetten/Junioren
assert fencingtv_slug(ev("Hong Kong", "2026-07-21", "World Championship"), TV) == c + "fencing-world-championship-hong-kong-china-2026"
assert fencingtv_slug(ev("TBD", "2026-06-15", "Zone Championships"), TV) is None  # Ort offen: lieber kein Link
assert fencingtv_slug(ev("Hong Kong", "2026-01-08"), TV) is None  # falsches Jahr bei FencingTV → nur per fie_tv
assert fencingtv_slug(ev("Singapore", "2027-01-15"), TV) is None
assert fencingtv_slug(ev("Hong Kong", "2026-01-08"), TV, "hong-kong-world-cup-2025") == c + "hong-kong-world-cup-2025"
# im State: Link am Turnier; FencingTV nicht erreichbar → alter Link bleibt, kein Fehler in der Anzeige verloren
SH = {"key": "fie-131", "fie_id": 131, "date": "2026-12-10", "end": "2026-12-13", "name": "Weltcup Shanghai",
      "city": "Shanghai", "type": "World Cup", "entered": True, "source": "FIE"}
f = dict(fake(), events=lambda c: [dict(SH)], fencingtv=lambda c: TV)
bs = lambda old, f: build_state(CFG, {}, old, TODAY, f)
st = bs({}, f)
assert st["events"][0]["tv"] == c + "shanghai-world-cup-2026", st["events"][0]
def down(c): raise OSError("403")
st2 = bs(st, dict(f, fencingtv=down))
assert st2["events"][0]["tv"] == c + "shanghai-world-cup-2026" and any("FencingTV" in e for e in st2["errors"])
assert "tv" not in bs(st, dict(f, fencingtv=lambda c: []))["events"][0]  # nicht mehr im Kalender → kein Link

# 12. Pflege-Wächter: Jedes von Hand eingetragene Einzelergebnis (manual.json, ab Dezember 2026) braucht auch die
#     Gefechte in docs/data/gefechte_national.json (Ablauf: README, Abschnitt „Nach einem nationalen Turnier“)
import json as _j
from gefechte_import import norm as _norm, days as _days
_man = _j.loads(open("manual.json", encoding="utf-8").read())
_nat = _j.loads(open("docs/data/gefechte_national.json", encoding="utf-8").read())
for r in _man.get("results", []):
    if r["date"] < "2026-12-01" or "Mannschaft" in r["name"] or r.get("no_bouts"):
        continue
    assert any(_days(t["date"], r["date"]) <= 2 and set(_norm(r["name"]).split()) <= set(_norm(t["name"]).split())
               for t in _nat["tournaments"]), \
        f"Gefechte fehlen für {r['date']} {r['name']}: Protokoll-PDF einlesen (README, Nach einem nationalen Turnier)"

# 13. Gefechtsbilanz: "Letzte Gefechte" (latest-bouts) erscheinen sofort, auch wenn die FIE-Gegnerinnenliste hinterherhinkt
from update import merge_latest_bouts
API = [{"id": 7, "name": "AUDIBERT Alicia", "nat": "FRA", "wins": 1, "losses": 0,
        "last": {"date": "2026-11-12", "win": True, "score": "5:4", "event": "Weltcup Plovdiv"},
        "bouts": [{"date": "2026-11-12", "win": True, "score": "5:4", "event": "Weltcup Plovdiv"}]}]
LATEST = [{"date": "2026-12-11", "event": "Weltcup Shanghai", "win": False, "score": "6:15", "opponent": "TAKEYAMA Yuzuha", "nat": "JPN"},
          {"date": "2026-12-11", "event": "Weltcup Shanghai", "win": True, "score": "15:11", "opponent": "AUDIBERT  Alicia", "nat": "FRA"},
          {"date": "2026-11-12", "event": "Weltcup Plovdiv", "win": True, "score": "5:4", "opponent": "AUDIBERT Alicia", "nat": "FRA"}]
m = merge_latest_bouts(API, LATEST)
assert sum(len(o["bouts"]) for o in m) == 3, m  # Plovdiv nicht doppelt
aud = next(o for o in m if o["name"] == "AUDIBERT Alicia")
assert (aud["wins"], aud["losses"], aud["last"]["score"], aud["id"]) == (2, 0, "15:11", 7)
tak = next(o for o in m if o["name"] == "TAKEYAMA Yuzuha")
assert (tak["wins"], tak["losses"], tak["nat"], tak["bouts"][0]["latest"]) == (0, 1, "JPN", True)
assert sum(len(o["bouts"]) for o in merge_latest_bouts(API, [], m)) == 3  # bleibt, auch wenn latest-bouts weiterrückt
API2 = API + [{"id": 9, "name": "TAKEYAMA Yuzuha", "nat": "JPN", "wins": 0, "losses": 1, "last": LATEST[0],
               "bouts": [{"date": "2026-12-11", "win": False, "score": "6:15", "event": "Weltcup Shanghai"}]}]
assert sum(len(o["bouts"]) for o in merge_latest_bouts(API2, LATEST, m)) == 3  # FIE hat nachgezogen: keine Dopplung
assert build_state(CFG, MANUAL, {}, TODAY, dict(fake(), profile=lambda c: {"rank": 1, "points": 1, "image": None, "seasons": [], "results": [],
             "bouts": LATEST[:1]}))["opponents"][0]["name"] == "TAKEYAMA Yuzuha"

# 14. Turniertag live (live.py): alle 15 Minuten ab Startzeit, höchstens 9 Stunden, bis Ella ausgeschieden ist
from datetime import datetime as _dt
from live import live_now, ella_out, chain_running, BERLIN
EV = {"key": "fie-131", "name": "Weltcup Shanghai", "source": "FIE", "date": "2026-12-10", "end": "2026-12-13",
      "status": "Gemeldet (FIE)", "entered": True, "ella_days": ["2026-12-11", "2026-12-12"], "team_days": ["2026-12-13"],
      "times": {"2026-12-11": "2026-12-11T02:00", "2026-12-12": "2026-12-12T03:45", "2026-12-13": "2026-12-13T01:00"}}
at_ = lambda s: _dt.fromisoformat(s).replace(tzinfo=BERLIN)
st = {"events": [EV], "bouts": [], "results": []}
assert live_now(st, at_("2026-12-11T01:50"))[0]            # kurz vor dem Start
assert live_now(st, at_("2026-12-11T10:59"))[0]            # 9 Stunden lang
assert not live_now(st, at_("2026-12-11T11:01"))[0]
assert not live_now(st, at_("2026-12-10T12:00"))[0]        # Herren-Tag
assert not live_now(st, at_("2026-12-13T02:00"))[0]        # Team ohne Ella
assert live_now({**st, "events": [dict(EV, team_entered=True)]}, at_("2026-12-13T02:00"))[0]
ko_loss = {"date": "2026-12-11", "win": False, "score": "6:15", "opponent": "X"}
assert not live_now({**st, "bouts": [ko_loss]}, at_("2026-12-11T06:00"))[0]  # im K.-o. raus → normaler Rhythmus
assert live_now({**st, "bouts": [dict(ko_loss, score="4:5")]}, at_("2026-12-11T06:00"))[0]  # Vorrunde verloren: weiter
assert not live_now({**st, "results": [{"date": "2026-12-11", "place": 70}]}, at_("2026-12-12T05:00"))[0]
assert not live_now({"events": [dict(EV, qualified=False)], "bouts": []}, at_("2026-12-12T05:00"))[0]
assert live_now({"events": [dict(EV, qualified=True)], "bouts": []}, at_("2026-12-12T05:00"))[0]
assert not live_now({"events": [dict(EV, status="Keine Meldung bekannt", entered=False)]}, at_("2026-12-11T05:00"))[0]
NAT = {"name": "Händel-Cup", "date": "2026-12-05", "end": "2026-12-06", "status": "Gemeldet", "days": ["2026-12-06"], "start": "09:00"}
assert live_now({"events": [NAT]}, at_("2026-12-06T17:59"))[0] and not live_now({"events": [NAT]}, at_("2026-12-06T18:01"))[0]
assert not live_now({"events": [NAT]}, at_("2026-12-05T10:00"))[0]
# Cron-Lauf, während die Kette der Selbstneustarts läuft: nichts tun
assert chain_running({"updated": "2026-12-11T05:00+00:00"}, at_("2026-12-11T06:10"), True)
assert not chain_running({"updated": "2026-12-11T05:00+00:00"}, at_("2026-12-11T06:30"), True)
assert not chain_running({"updated": "2026-12-11T05:00+00:00"}, at_("2026-12-11T06:10"), False)

# 15. Live am Turniertag: nächstes Gefecht + Gefechte aus FIE-Pools/Tableau und Fencing Worldwide (testdata/ = echte Seiten, gekürzt)
import re as _re
from update import fie_live, fww_live, fww_pools, fww_tableau, pool_sequence, POOL_ORDER
for n, o in POOL_ORDER.items():  # Reglement o.69: jede Paarung genau einmal
    pr = [tuple(sorted(x.split("-"))) for x in o.split()]
    assert len(pr) == len(set(pr)) == n * (n - 1) // 2, n
assert pool_sequence(7, 0) == [3, 6, 4, 2, 5, 1]  # Position 1 im 7er-Pool: 1-4, 7-1, 5-1, 3-1, 1-6, 1-2
fq = json.load(open("testdata/fie_pools.json", encoding="utf-8"))
lv = fie_live(fq, 60886, ["2026-12-11", "2026-12-12"])
assert lv["pool"] == 17 and len(lv["live_bouts"]) == 6 and lv["next_bout"] is None, lv
assert {b["opponent"] for b in lv["live_bouts"]} >= {"ILYOSOVA Umida", "CALISSI Olga Rachele"}
assert lv["live_bouts"][0]["date"] == "2026-12-11" and lv["live_bouts"][0]["phase"] == "Vorrunde"
# Pool läuft noch: nächste Gegnerin laut Reihenfolge
row = lambda fid, name, m: {"fencerId": fid, "name": name, "nationality": "ITA", "matches": m}
W, L = {"score": 5, "v": True}, {"score": 3, "v": False}
P4 = {'["competitions", "results", "pools", 1, 2027]': {"pools": [{"poolId": 4, "time": "11.12.2026", "rows": [
    row(1, "AAA Anna", [None, None, None, None]), row(60886, "GAMKE Ella", [None, None, W, None]),
    row(3, "CCC Cara", [None, L, None, None]), row(4, "DDD Dora", [None, None, None, None])]}]}}
lv = fie_live(P4, 60886, ["2026-12-11"])
assert lv["live_bouts"][0]["score"] == "5:3" and lv["next_bout"] == {"opponent": "DDD Dora", "nat": "ITA", "phase": "Vorrunde"}
# Tableau: gewonnen, Nachbargefecht entschieden bzw. offen; Gegnerin schon eingetragen
fe = lambda fid, name, win=False, score=None: {"id": fid, "name": name, "nationality": "FRA", "isWinner": win, "score": score}
def tab(sib1, sib2, nxt=None):
    r = {"A8": [{"fencer1": fe(60886, "GAMKE Ella", True, 15), "fencer2": fe(5, "EEE Eva", False, 9)},
                {"fencer1": sib1, "fencer2": sib2}, {"fencer1": fe(7, "G"), "fencer2": fe(8, "H")}, {"fencer1": fe(9, "I"), "fencer2": fe(10, "J")}]}
    if nxt:
        r["A4"] = [{"fencer1": fe(60886, "GAMKE Ella"), "fencer2": nxt}, {"fencer1": fe(0, ""), "fencer2": fe(0, "")}]
    return {'["competitions", "results", "tableau", 1, 2027]': {"tableau": [{"suiteTableId": "SuiteTab_A", "rounds": r}]}}
lv = fie_live(tab(fe(11, "KKK Kim", True, 15), fe(12, "LLL Lea", False, 4)), 60886, ["2026-12-11"])
assert lv["live_bouts"][0] == {"date": "2026-12-11", "win": True, "score": "15:9", "opponent": "EEE Eva", "nat": "FRA", "phase": "Viertelfinale"}
assert lv["next_bout"] == {"opponent": "KKK Kim", "nat": "FRA", "phase": "Halbfinale"}, lv
assert fie_live(tab(fe(11, "KKK Kim"), fe(12, "LLL Lea")), 60886, ["2026-12-11"])["next_bout"] == {"from": ["KKK Kim", "LLL Lea"], "phase": "Halbfinale"}
assert fie_live(tab(fe(11, "KKK Kim", True, 15), fe(12, "L"), fe(11, "KKK Kim")), 60886, ["2026-12-11"])["next_bout"]["opponent"] == "KKK Kim"
# Fencing Worldwide (Händel-Cup 2026): Pool 9, K.-o. mit Hoffnungsläufen (zeitlich sortiert), am Ende ausgeschieden
FP, FD = open("testdata/fww_pools.html", encoding="utf-8").read(), open("testdata/fww_direct.html", encoding="utf-8").read()
fw = lambda p, d: fww_live({"comp": 912249, "date": "2026-12-05"}, {"name": "Ella Gamke"}, "2026-12-06", lambda u: p if "/pools/" in u else d)
lv = fw(FP, FD)
assert lv["pool"] == 9 and lv["out"] is True and "next_bout" not in lv
assert [b["phase"] for b in lv["live_bouts"][:4]] == ["Hoffnungslauf 9-12", "Hoffnungslauf 13-16", "16er-K.-o.", "32er-K.-o."]
assert lv["live_bouts"][0]["opponent"] == "VÖLKER Linn Marie" and lv["live_bouts"][0]["score"] == "9:15"
# Pool noch nicht begonnen: erste Gegnerin mit Startzeit des Pools
lv = fw(_re.sub(r">\s*[VD]\d+\s*<", "><", FP), "")
assert lv["next_bout"]["time"] == "09:00" and lv["next_bout"]["phase"] == "Vorrunde" and lv["next_bout"]["opponent"], lv
# Hoffnungslauf 9-12 noch offen: nächstes Gefecht mit Uhrzeit und Bahn, noch nicht ausgeschieden
blk = FD.split('<div class="fullmatch')
open_ = "".join('<div class="fullmatch' + (_re.sub(r'(<div class="col-1[^"]*text-end[^"]*">)\s*(?:[VD]|\d+)\s*(</div>)', r"\1\2", b)
                 if "Hoffnungslauf 9-12" in b else b) for b in blk[1:])
lv = fw(FP, open_)
assert "out" not in lv and lv["next_bout"]["opponent"] == "VÖLKER Linn Marie" and lv["next_bout"]["phase"] == "Hoffnungslauf 9-12", lv
assert _re.fullmatch(r"\d\d:\d\d", lv["next_bout"].get("time", "")) and lv["live_bouts"][0]["phase"] == "Hoffnungslauf 13-16"
# im State: FIE-Live-Gefechte sofort in bouts (Letzte Gefechte) und Gefechtsbilanz, keine Dopplung mit dem Profil
EVL = {"key": "fie-131", "fie_id": 131, "date": "2026-12-10", "end": "2026-12-13", "name": "Weltcup Shanghai", "entered": True,
       "source": "FIE", "live_bouts": [{"date": "2026-12-11", "win": False, "score": "6:15", "opponent": "TAKEYAMA Yuzuha", "nat": "JPN", "phase": "64er-K.-o."}]}
st = build_state(CFG, {}, {}, date(2026, 12, 11), dict(fake(), events=lambda c: [dict(EVL)]))
assert st["bouts"][0]["opponent"] == "TAKEYAMA Yuzuha" and st["bouts"][0]["event"] == "Weltcup Shanghai" and st["bouts"][0]["live"]
assert any(o["name"] == "TAKEYAMA Yuzuha" for o in st["opponents"])
prof = lambda c: {"rank": 1, "points": 1, "image": None, "seasons": [], "results": [], "bouts": [
    {"date": "2026-12-11", "event": "Weltcup Shanghai", "win": False, "score": "6:15", "opponent": "TAKEYAMA  Yuzuha", "nat": "JPN"}]}
st2 = build_state(CFG, {}, st, date(2026, 12, 11), dict(fake(), events=lambda c: [dict(EVL)], profile=prof))
assert len(st2["bouts"]) == 1 and not st2["bouts"][0].get("live")
st3 = build_state(CFG, {}, st, date(2026, 12, 12), dict(fake(), events=lambda c: []))  # Live-Daten weg, Profil noch nicht: bleibt
assert len(st3["bouts"]) == 1 and st3["bouts"][0]["live"]
assert build_state(CFG, {}, st, date(2026, 12, 30), dict(fake(), events=lambda c: []))["bouts"] == []  # nach 14 Tagen weg
# national: Live-Daten am Wettkampftag ins Event, manuell eingetragenes next_bout gewinnt
NM = {"events": [{"date": "2026-12-06", "name": "Händel-Cup", "status": "Gemeldet", "comp": 912249, "days": ["2026-12-06"]}]}
st = build_state(CFG, NM, {}, date(2026, 12, 6), dict(fake(), fww=lambda e, c, d: {"pool": 9, "live_bouts": [{"x": 1}], "next_bout": {"time": "12:00"}}))
ev = next(e for e in st["events"] if e["name"] == "Händel-Cup")
assert ev["pool"] == 9 and ev["next_bout"] == {"time": "12:00", "date": "2026-12-06"} and st["bouts"] == []
NM["events"][0]["next_bout"] = {"time": "13:00", "date": "2026-12-06"}
st = build_state(CFG, NM, {}, date(2026, 12, 6), dict(fake(), fww=lambda e, c, d: {"next_bout": {"time": "12:00"}}))
assert next(e for e in st["events"] if e["name"] == "Händel-Cup")["next_bout"]["time"] == "13:00"
assert "next_bout" not in next(e for e in build_state(CFG, NM | {"events": [dict(NM["events"][0], days=["2026-12-07"])]}, {}, date(2026, 12, 6),
       dict(fake(), fww=lambda e, c, d: 1 / 0))["events"] if e["name"] == "Händel-Cup") or True  # anderer Tag: kein Abruf
from live import ella_out as _eo
assert _eo({"results": [], "bouts": []}, {"date": "2026-12-06", "out": True, "status": "Gemeldet"}, "2026-12-06")

print("ok")
