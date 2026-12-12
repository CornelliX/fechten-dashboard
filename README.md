# Ellas Fecht-Dashboard

Statische Seite (`docs/`), die ein GitHub-Workflow jeden Morgen neu befüllt:

- **Automatisch von fie.org:** Weltranglistenplatz und Punkte, Ergebnisse mit FIE-Punkten, Einzelgefechte, Saisonkalender Damen-Florett Senior, Meldestatus in den FIE-Meldelisten, deutsche Konkurrenz in der Weltrangliste.
- **Automatisch von dartagnan.live:** Ellas Platz im Damenflorett bei Turnieren, die dort laufen (z. B. Deutsche Hochschulmeisterschaften). Geprüft werden Turniere der letzten 14 Tage.
- **Von Hand in `manual.json`:** DFB-Rangliste, nationale Turniere und Meldestatus bei Ophardt. Ophardt sperrt automatische Abrufe per Cloudflare-Bot-Schutz, deshalb dieser Weg.

Jede Änderung (Platz, Punkte, neues Ergebnis, neuer Termin, Meldestatus, Terminverschiebung) landet im Feed „Letzte News“ und in `docs/data/history.csv`. Mails an alle Adressen in `MAIL_TO` gibt es bei Ella-News (neuer Meldestatus, neues oder geändertes Ergebnis, neuer Ranglistenplatz), an Turnier-Tagen, zum Weihnachtsgruß (24.12., 10 Uhr), zur Silvester-Bilanz und bei neuen News-Fotos (Foto im Anhang, Workflow `news-foto.yml`). Archiv-Fotos, Konkurrenz-News und neue FIE-Termine stehen nur im Dashboard. Von fechten.org erscheint nur die neueste Meldung zu Damenflorett oder zu Ella (Säbel, Degen, Herrenflorett nicht).

## Einrichtung (einmalig, ca. 10 Minuten)

1. Auf github.com ein neues Repository anlegen, z. B. `fechten-dashboard` (öffentlich, sonst kostet Pages Geld). Den Inhalt dieses Ordners hochladen (ohne `.claude/`).
2. **Settings → Pages:** Source „Deploy from a branch“, Branch `main`, Ordner `/docs`. Die Seite liegt danach unter `https://<dein-name>.github.io/fechten-dashboard/`.
3. **Settings → Secrets and variables → Actions → New repository secret**, für die Mail:

   | Secret | Gmail | iCloud |
   |---|---|---|
   | `MAIL_SERVER` | `smtp.gmail.com` | `smtp.mail.me.com` |
   | `MAIL_PORT` | `465` | `587` |
   | `MAIL_USER` | deine Gmail-Adresse | deine iCloud-Adresse |
   | `MAIL_PASS` | App-Passwort (Google-Konto → Sicherheit) | app-spezifisches Passwort (appleid.apple.com) |
   | `MAIL_TO` | Empfänger, mehrere mit Komma | |

   Ohne Secrets läuft alles, nur ohne Mail.
4. **Actions → „Täglich aktualisieren“ → Run workflow**, einmal von Hand starten und prüfen.

## Ophardt-Daten pflegen

`manual.json` direkt auf GitHub bearbeiten (Stift-Symbol) und speichern. Der Workflow läuft dann sofort und übernimmt die Änderung.

- `dfb`: Platz, Punkte, Berechnungsdatum und Top 10 der DFB-Rangliste.
- `fie_status`: Ophardt-Status für FIE-Turniere, Schlüssel ist die FIE-Turnier-ID aus der URL (`fie.org/tournaments/2027/131` → `"131"`). Steht Ella in der FIE-Meldeliste, zeigt das Dashboard automatisch „Gemeldet (FIE)“.
- `events` / `results`: nationale Turniere und Ergebnisse. Ein internationales Ergebnis bekommt `"international": true`. Neue Ergebnisse in den Top 10 (national) bzw. Top 32 (international, FIE automatisch) erscheinen als „BREAKING NEWS!“.
- **Nationale Turniere (Regel für alle Einträge in `events`):** `url` = Turnier-Übersicht bei Ophardt (`https://fencing.ophardt.online/de/widget/event/<ID>`, Button „i“ (Details)), `live` = Live-Ergebnisse bei Fencing Worldwide (`https://www.fencingworldwide.com/de/<ID>-<Jahr>/tournament/`, Fallback-Button „Live-Ergebnisse“), `comp` = Fencing-Worldwide-Wettbewerbs-ID von Ellas Einzel (Link „Damen Einzel“ auf der Turnierseite, z. B. `912249` aus `…/de/912249-2026/global/`): während des Turniers erscheinen dann statt „Live-Ergebnisse“ die Direktlinks „Pools“ (`…/pools/1`) und „Tableau“ (`…/direct/2`, bei Zwischenrunde `tableau_url` setzen). FIE-Turniere bekommen „Pools“/„Tableau“ automatisch auf FencingTV (`https://fencingtv.com/competitions/<slug>/pools` bzw. `/tableau`; dort „Women's Foil“ im Dropdown wählen, die Adresse bleibt gleich). Ohne FencingTV-Seite fie.org `…/event/<Wettbewerb>/pools` (direkt Damen). `ella_url` = Ellas Ergebnisseite (Knopf „Ella“ neben Pools/Tableau; FIE: `fie_ella` {Turnier-ID: FencingTV-Fechterseite}), `pool` + `pool_url` = Ellas Pool-Nummer und Link (FIE: `fie_pool`), `days` = Ellas Einzel-Tag(e), `team_days` + `team` (z. B. `"FC TBB"`) wenn sie im Team gemeldet ist, `program` = was an welchem Tag läuft, z. B. `{"2026-12-05": "Herren-Einzel", "2026-12-06": "Damen-Einzel"}`. `times` = Startzeit je Tag in deutscher Zeit, z. B. `{"2026-12-05": "09:00"}` (aus der Ophardt-Einladung bzw. Meldeübersicht; im Ausland zusätzlich `tz`, dann wird umgerechnet). Bei FIE-Turnieren: `fie_times` = {Turnier-ID: {"tz": "Asia/Shanghai", Datum: "HH:MM" Ortszeit}}, das Update rechnet in deutsche Zeit um. Bei anderer Zeitzone (Weltcups, `fie_times`/`tz`) steht immer die Ortszeit als Anmerkung und dahinter in Klammern die deutsche Zeit mit deutschem Datum: „ab 9 Uhr Ortszeit (deutsche Zeit: 2 Uhr, 11.12.)“. Die Karte zeigt dann „Heute: Herren-Einzel, ab 9 Uhr. Ella startet morgen, ab 9 Uhr“, „Ella startet heute, ab 9 Uhr!“ und vorher „Ella ficht am Sonntag, 06.12., ab 9 Uhr“. `venue` = Halle mit Adresse (Ophardt-Einladung, Abschnitt „Veranstaltung“ → Ort), z. B. `"Sporthalle Brandberge, Kreuzvorwerk, Halle (Saale)"`: dann erscheint rechts neben dem Kalender-Symbol ein Karten-Symbol, das in Google Maps die Autoroute vom aktuellen Standort dorthin öffnet.
- `news`: eigene Meldungen für „Letzte News“, z. B. Neuigkeiten von direkten Konkurrentinnen (`{"text": "…", "url": "…"}`). Jede erscheint einmal, am Tag des nächsten Laufs. Mit `#:~:text=NAME` am Ende der URL springt die verlinkte Seite direkt zu dieser Stelle (ohne Treffer: Seitenanfang). Ranglisten-News bekommen das automatisch.

Die Startwerte stammen aus dem Grok-Dashboard vom 13.11.2026. Einige ältere Ergebnisse haben dort kein genaues Datum.

## Nach einem nationalen Turnier: Ergebnis und Gefechte nachtragen

Ergebnis und Gefechte gehören zusammen. Wer das Ergebnis in `manual.json` → `results` einträgt, liest auch die Gefechte ein, sonst schlägt Test 12 in `test_update.py` an.

1. Ophardt-Turnierprotokoll (PDF) herunterladen und unter `Fechten/<Jahr>/` ablegen. Der Dateiname folgt dem Schema `JJJJ-MM-TT Ort - Turnier - Florett Damen <Klasse> Einzel.pdf`, zum Beispiel `2026-12-05 Halle - International Händel-Cup - Florett Damen Senior Einzel.pdf`.
2. `python ophardt_gefechte.py "<PDF>" quellen/gefechte/ophardt_pdf.json` ausführen. Das ergänzt nur diese Datei. In der Ausgabe muss `OK` stehen.
3. Steht dort `!!` (Scan, Engarde oder fehlende Vorrunde), die Gefechte von Hand in `quellen/gefechte/manuell.json` eintragen (gleicher Dateiname unter `file`). Hat ein Turnier gar keine Gefechte, bekommt das Ergebnis `"no_bouts": true`.
4. `python gefechte_import.py` ausführen (schreibt `docs/data/gefechte_national.json`), dann `python test_update.py` und committen.

Gefechtsbilanz, „Letzte Gefechte“, „Gefechte je Jahr“ und Jahresbilanz zeigen die neuen Gefechte danach sofort. Schreibvarianten von Gegnerinnen werden über `fix` in `manuell.json` vereinheitlicht.

## Lokal

```bash
python test_update.py
python update.py
python -m http.server 8765 -d docs
```

Nur Python-Standardbibliothek, nichts zu installieren.

## Wenn etwas nicht stimmt

## Karte „Nächstes Turnier“

- Dieselbe Beendet-Regel gilt für die Rubrik „Nächste Termine“: Das Turnier verschwindet dort aus der Anzeige (Daten in `manual.json`/`state.json` bleiben), sobald Ellas Platzierung in `results` steht und kein Einzel- oder Team-Tag mehr aussteht (`turnierBeendet()` in `docs/index.html`, Test: `node test_termine.js`, läuft auch im Workflow).
- Ist ein Turnier beendet, steht also Ellas Platzierung schon in `results` (Datum im Turnierzeitraum) und steht kein Start von ihr mehr aus (auch kein Team-Tag), zeigt die Karte sofort das folgende Turnier.
- Ergebnis-News („Neues Ergebnis: …“) verlinken immer direkt auf die Ergebnisliste: bei Hand-Einträgen in `results` das Feld `url` setzen (Fencing Worldwide: `https://www.fencingworldwide.com/de/<Wettbewerbs-ID>-<Jahr>/results/`; die Wettbewerbs-ID steht im Ophardt-Link „Medaillenliste“, z. B. 912249). Fehlt `url`, nimmt update.py den Live-Link des Turniers, bei FIE Ellas FIE-Profil.
- Vor dem Turnier steht unter dem Titel groß und klar „Ella ficht am Freitag, 11.12., ab 9 Uhr Ortszeit (deutsche Zeit: 2 Uhr, 11.12.).“ (Startzeit aus `times`/`fie_times`). Einen Countdown gibt es nicht mehr (Nutzer 06.12.).
- Während des Turniers steht dort statt „läuft gerade“, in einer Zeile, was heute läuft und wann Ellas Einzel beginnt: „Heute: Herren-Einzel. Ella startet morgen“ (bzw. „in X Tagen“), am Starttag nur „Ella startet heute!“. Ist Ella fürs Team gemeldet (Verein oder Nationalteam), heißt es an Team-Tagen „Ella startet heute im Team …“ bzw. vorher „… Ella startet morgen im Team“. Bei FIE-Turnieren prüft das Update selbst die FIE-Teamlisten (für Turniere in den nächsten 45 Tagen, an denen Ella im Einzel gemeldet ist): steht sie drin, gilt sie als Team-Starterin; hat ihre Nation ein Team ohne sie, heißt es an Team-Tagen „Ella nicht dabei“; gibt es noch keine Teamliste, zeigt die Karte „Team: noch keine Teamliste …“ mit Link zur Team-Meldeseite. Von Hand überschreiben: `fie_team` in `manual.json` (Turnier-ID → Team). Am zweiten Einzeltag schaut das Update ins Haupttableau (T64) auf fie.org: steht Ella drin, heißt es wieder „Ella startet heute!“, sonst „Ella hat sich für heute nicht qualifiziert“; solange das Tableau noch leer ist, „Noch offen, ob Ella sich qualifiziert hat“. Bei eigenen Terminen lässt sich das mit `"qualified": true/false` von Hand setzen. Die Turnier-Tag-Mail kommt an Team-Tagen nur, wenn Ella fürs Team gemeldet ist. Wird es eng, verkleinert sich die Schrift. Quelle: `days`/`program` aus `manual.json`, bei FIE-Turnieren automatisch aus dem FIE-Wettkampfplan (`program`, `ella_days`, `team_days`; Team-Tage nur mit „Team“/„Mannschaft“ im Status).
- Die Kalender-Optionen stecken hinter dem Kalender-Symbol.
- FIE-Turniere haben ein Fernseher-Symbol: „FencingTV-Livestream“ (Turnierseite auf fencingtv.com, der FIE-Streamingplattform) und „FencingTV-Login“. Anmeldung nötig; beides öffnet in der Homescreen-App in Safari, damit der Login dort gespeichert bleibt. Zugangsdaten liegen nirgends im Repo. Die Turnierseite findet das Update selbst im FencingTV-Kalender (Ort + Turnierart + Jahr im Slug); liegt es daneben oder vergibt FencingTV ein falsches Jahr, in `manual.json` unter `fie_tv` eintragen (FIE-Turnier-ID → Slug oder URL).
- „Live-Ergebnisse“ führt zu `live` (national: Fencing Worldwide, FIE: Live-Seite von Ellas Einzel), „Details“ zu `url`.

## Turniertag live (alle 15 Minuten)

An Ellas Wettkampftagen aktualisiert der Workflow `live.yml` („Turnier live“, Regeln in `live.py`) das Dashboard alle 15 Minuten: ab Startzeit (`times`, sonst `start`, sonst 8 Uhr) höchstens 9 Stunden lang, an Team-Tagen nur, wenn Ella im Team gemeldet ist. An Einzeltagen hört er auf, sobald Ella ausgeschieden ist (Platzierung liegt vor, K.-o.-Gefecht verloren oder für Tag 2 nicht qualifiziert); danach gilt wieder der normale Rhythmus. Weil GitHub-Cron unzuverlässig ist, startet der Cron nur eine Kette: Jeder Live-Lauf wartet knapp 15 Minuten und startet den Workflow selbst neu. Automatisch kommen so nur FIE-Daten (Gefechte, Platzierung, Tableau); nationale Ergebnisse bleiben Handarbeit in `manual.json`.

Karte während des Turniers: Überschrift „Aktuelles Turnier“, solange es läuft und Ella gemeldet ist. Darunter „Ella hat das letzte Gefecht gegen … X:X gewonnen/verloren.“ und, falls bekannt, „Nächstes Gefecht um XX Uhr gegen …“ Am Turniertag kommt das nächste Gefecht automatisch: bei FIE-Turnieren aus der Wettbewerbsseite auf fie.org (Pools und Tableau; die FIE nennt keine Uhrzeiten, daher nur Gegnerin und Runde; in der Vorrunde nach der Gefechtsreihenfolge des Reglements o.69), bei nationalen Turnieren von Fencing Worldwide (Event-Feld `comp`; K.-o. mit Uhrzeit und Bahn, Vorrunde mit Pool-Beginn für das erste Gefecht, Hoffnungsläufe berücksichtigt). Dieselben Seiten liefern Ellas Gefechte sofort; FIE-Gefechte stehen damit gleich in „Letzte Gefechte“ und in der Gefechtsbilanz (`live: true`, bis das FIE-Profil sie führt, höchstens 14 Tage). Von Hand überschreiben: national `next_bout` im Event, FIE `fie_next` in `manual.json`, jeweils `{"date": "JJJJ-MM-TT", "time": "14:30", "opponent": "NAME Vorname", "nat": "ITA"}`. Ist Ella ausgeschieden, zeigt die Karte bis zum Ende des Tages ihre Platzierung („Ella belegt Platz 70 von 237!“ bzw. „Platzierung folgt“), erst am nächsten Tag das nächste Turnier. „Letzte Gefechte“ zählen sofort in der Gefechtsbilanz mit, auch wenn die FIE-Gegnerinnenliste noch hinterherhinkt (`merge_latest_bouts` in `update.py`).

## Turnier-Tag-Mail

An Wettkampftagen, für die Ella gemeldet ist, kommt ab 9 Uhr (GitHub startet geplante Läufe manchmal stark verspätet, spätestens bis 21 Uhr) eine Mail „Turnier-Tag! Let's go, Ella!“ mit Direktlink (Workflow `turniertag.yml`, Skript `turniertag.py`).

- **FIE-Turniere** mit Status „Gemeldet …“ oder Eintrag in der FIE-Meldeliste: am ersten Tag des Einzels, Link zur Live-Seite des Wettbewerbs auf fie.org. Den Team-Tag gibt es nur, wenn im Status `fie_status` in `manual.json` „Team“ oder „Mannschaft“ steht, z. B. `"Gemeldet (Einzel + Team)"`.
- **Eigene Termine** in `manual.json` mit Status „Gemeldet …“: jeden Tag von `date` bis `end`. Optional `"days": ["2026-12-05"]` für nur bestimmte Tage und `"live": "https://…"` als Direktlink (sonst `url`).
- **Testmail:** Actions → „Turnier-Tag“ → Run workflow, Datum eines Turniertags eintragen.
- **Banner aufs Handy:** zusätzlich als Push über [ntfy](https://ntfy.sh). App „ntfy“ installieren, ein schwer zu erratendes Thema abonnieren (z. B. `ella-turnier-` plus Zufallszeichen) und denselben Namen als Repo-Secret `NTFY_TOPIC` eintragen. Ohne Secret entfällt der Push, die Mail kommt trotzdem. Das Thema ist das einzige Schloss: nicht veröffentlichen.

## Silvester-Bilanz

Jedes Jahr am 31.12. um 10 Uhr erscheint Ellas Fecht-Jahresbilanz auf `silvester.html` als Story im Wrapped-Stil (vorher Countdown, Vorschau mit `?vorschau`). Beim ersten Öffnen des Dashboards danach (bis 6.1.) startet sie auf jedem Gerät einmal von selbst, später nur über die farbige Bilanz-News (Vorschau der News: `index.html?silvester`). Workflow `silvester.yml` rechnet sie mit `jahresbilanz.py --silvester` aus, setzt einen Eintrag mit Link in „Letzte News“ und schickt Mail und ntfy-Push (gleiche Secrets wie oben). Danach steht jedes Jahr zugeklappt unter Statistik → Jahresbilanzen. Gefechte zählen nur von FIE-Turnieren; der beste DFB-Rang stammt aus `history.csv` (seit Oktober 2026).

Fällt fie.org aus oder ändert die Seitenstruktur, bleibt der letzte Stand stehen und die Seite zeigt oben einen gelben Hinweis mit der Fehlermeldung. GitHub pausiert geplante Workflows nach 60 Tagen ohne Commits; der tägliche Commit (Zeitstempel in `state.json`) verhindert das. Falls die Mails trotzdem ausbleiben: unter Actions nachsehen, ob der Workflow deaktiviert wurde.

## News-Fotos

Zu jeder Meldung in „Letzte News“ lässt sich ein Foto hochladen (kleines Kamera-Symbol neben der Meldung). Das Symbol erscheint nur auf Geräten, auf denen einmalig ein GitHub-Token hinterlegt wurde:

1. github.com → Settings → Developer settings → Fine-grained tokens → Generate new token. Repository access: nur `fechten-dashboard`. Permissions: Contents „Read and write“. Ablaufdatum nach Wunsch.
2. Auf dem Handy in Safari das Dashboard mit `?upload` am Ende öffnen (`…/fechten-dashboard/?upload`) und den Token einfügen. In der Homescreen-App (eigener Speicher, keine Adresszeile): 5× schnell auf „Letzte News“ tippen. Der Token bleibt nur auf diesem Gerät gespeichert. Leer abschicken schaltet den Upload dort wieder ab.

Das Foto wird auf 1200 px verkleinert und als `docs/news-img/<id>.jpg` committet; alle sehen es nach etwa einer Minute. Nochmal hochladen ersetzt es. Ändert sich der Text einer Meldung, ist das Foto nicht mehr zugeordnet.
