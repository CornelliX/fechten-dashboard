// Test der Regel „Turnier beendet“ aus docs/index.html (Node, ohne Abhängigkeiten): node test_termine.js
const fs = require('fs'), assert = require('assert');
const src = fs.readFileSync(__dirname + '/docs/index.html', 'utf8');
const cut = (a, b) => src.slice(src.indexOf(a), src.indexOf(b));
const code = cut('function ellaPlan(e) {', '// Team-Meldung offen') + cut('// BEGIN turnierBeendet', '// END turnierBeendet');
const make = today => new Function('today', code + '; return turnierBeendet;')(today);

const handel = { date: '2026-12-05', end: '2026-12-06', status: 'Gemeldet', days: ['2026-12-06'], name: 'Händel' };
const res = { results: [{ date: '2026-12-06', name: 'Händel-Cup', place: 11 }] };
assert.strictEqual(make('2026-12-06')(res, handel), true, 'Ergebnis da, kein Start offen: beendet (noch am Turniertag)');
assert.strictEqual(make('2026-12-06')({ results: [] }, handel), false, 'ohne Ergebnis nicht beendet');
assert.strictEqual(make('2026-12-05')(res, handel), false, 'Ellas Einzeltag steht noch aus');
// Team-Tag danach: nicht beendet, solange sie im Team gemeldet ist; ohne Team-Meldung beendet
const shanghai = { source: 'FIE', date: '2026-12-10', end: '2026-12-13', status: 'Gemeldet (FIE)', entered: true,
  ella_days: ['2026-12-11', '2026-12-12'], team_days: ['2026-12-13'] };
const sRes = { results: [{ date: '2026-12-12', name: 'Weltcup Shanghai', place: 40 }] };
assert.strictEqual(make('2026-12-12')(sRes, { ...shanghai, team_entered: true }), false, 'Team-Tag steht noch aus');
assert.strictEqual(make('2026-12-12')(sRes, { ...shanghai, team_entered: false }), true, 'Ella nicht im Team: beendet');
assert.strictEqual(make('2026-12-12')(sRes, { ...shanghai, team: 'Deutschland' }), false, 'per fie_team im Team');
assert.strictEqual(make('2026-12-13')(sRes, { ...shanghai, team_entered: true }), true, 'Team-Tag heute, Ergebnis da');
assert.strictEqual(make('2026-12-11')({ results: [] }, shanghai), false, 'mehrtägig, noch kein Ergebnis');
// Ergebnis eines anderen Turniers (außerhalb des Zeitraums) zählt nicht
assert.strictEqual(make('2026-12-11')({ results: [{ date: '2026-11-28', place: 3 }] }, shanghai), false);

// Aktuelles Turnier: ausgeschieden, Platzierung bis Tagesende, letztes/nächstes Gefecht
const code2 = 'const esc = s => String(s ?? "");const int = n => String(Math.trunc(Number(n)));'
  + cut('function ellaPlan(e) {', '// Text in einer Zeile halten') + cut('// BEGIN turnierBeendet', '// END turnierBeendet')
  + cut('// "TAKEYAMA Yuzuha"', '// Direktlinks zu Pools');
const live = today => new Function('today', code2 + '; return { turnierBeendet, ellaOut, outDay, lastBout, niceName, boutNote, runningText };')(today);
const SH = { ...shanghai, team_entered: false, times: {} };
const pool = [{ date: '2026-12-11', win: true, score: '5:4', opponent: 'CONWAY Josephina', nat: 'USA' },
  { date: '2026-12-11', win: false, score: '4:5', opponent: 'CALISSI Olga Rachele', nat: 'CAM' }];
const ko = [{ date: '2026-12-11', win: false, score: '6:15', opponent: 'TAKEYAMA Yuzuha', nat: 'JPN' },
  { date: '2026-12-11', win: true, score: '15:11', opponent: 'ANDREYENKA Hanna', nat: 'BLR' }];
let L = live('2026-12-11');
assert.strictEqual(L.ellaOut({ bouts: pool }, SH), false, 'nur Vorrunde: noch dabei');
assert.strictEqual(L.ellaOut({ bouts: [...pool, ko[1]] }, SH), false, 'K.-o. gewonnen: noch dabei');
assert.strictEqual(L.ellaOut({ bouts: [...pool, ...ko] }, SH), true, 'K.-o. verloren: raus');
assert.strictEqual(L.runningText(SH, { bouts: [...pool, ...ko] }), 'Ella ist ausgeschieden, die Platzierung folgt');
const withRes = { bouts: [...pool, ...ko], results: [{ date: '2026-12-11', place: 70, field: 237 }] };
assert.strictEqual(L.runningText(SH, withRes), 'Ella belegt Platz 70 von 237!');
// Platzierung bis Tagesende zeigen, am nächsten Tag weiter zum nächsten Turnier
assert.strictEqual(L.turnierBeendet(withRes, SH), true);
assert.strictEqual(L.outDay(withRes, SH), '2026-12-11');
assert.strictEqual(L.turnierBeendet({ bouts: [...pool, ...ko] }, SH), true, 'raus ohne Platzierung: Einzel-Tag 2 steht nicht mehr aus');
assert.strictEqual(live('2026-12-12').turnierBeendet({ bouts: pool }, { ...SH, qualified: false }), true, 'nicht qualifiziert');
assert.strictEqual(live('2026-12-12').outDay({ bouts: [] }, { ...SH, qualified: false }), '2026-12-11');
// letztes Gefecht: verlorenes K.-o.-Gefecht ist das letzte, Namen lesbar
assert.strictEqual(L.lastBout({ bouts: [pool[0], ko[0], ko[1], pool[1]] }, SH).opponent, 'TAKEYAMA Yuzuha');
assert.strictEqual(L.lastBout({ bouts: [pool[0], ko[1], pool[1]] }, SH).opponent, 'ANDREYENKA Hanna');
assert.strictEqual(L.niceName('CALISSI Olga Rachele'), 'Olga Rachele Calissi');
assert.strictEqual(L.niceName('DI FRANCISCA Elisa'), 'Elisa Di Francisca');
assert.strictEqual(L.niceName('Lena Müller'), 'Lena Müller');
assert.strictEqual(L.boutNote({ bouts: [...pool, ...ko] }, SH),
  '<div class="next-bout">Ella hat das letzte Gefecht gegen Yuzuha Takeyama (JPN) 6:15 verloren.</div>');
const nb = { ...SH, next_bout: { date: '2026-12-11', time: '14:30', opponent: 'KUS Natasza', nat: 'POL' } };
assert.strictEqual(L.boutNote({ bouts: pool }, nb), '<div class="next-bout">Ella hat das letzte Gefecht gegen Josephina Conway (USA) 5:4 gewonnen. '
  + 'Nächstes Gefecht um 14:30 Uhr gegen Natasza Kus (POL).</div>');
assert.strictEqual(L.boutNote({ bouts: [...pool, ...ko] }, nb).includes('Nächstes'), false, 'raus: kein nächstes Gefecht');
assert.strictEqual(live('2026-12-12').boutNote({ bouts: [] }, nb), '', 'nächstes Gefecht von gestern: nicht zeigen');
// Team-Tag nach dem Einzel: Team-Start geht vor
assert.strictEqual(live('2026-12-13').runningText({ ...SH, team_entered: true, program: {} }, withRes).startsWith('Ella startet heute im Team'), true);
// Live-Daten: letztes Gefecht aus e.live_bouts (neueste zuerst), nächstes Gefecht mit/ohne Uhrzeit, national "out"
const LB = { ...SH, live_bouts: [{ win: true, score: '15:9', opponent: 'MAHUTKA Malin Ava', nat: 'GER', phase: '32er-K.-o.' }] };
assert.strictEqual(L.lastBout({ bouts: [...pool, ...ko] }, LB).opponent, 'MAHUTKA Malin Ava');
assert.strictEqual(L.boutNote({ bouts: [] }, { ...LB, next_bout: { date: '2026-12-11', time: '12:55', opponent: 'DAMMROFF Lotte', nat: 'NED', phase: '16er-K.-o.', piste: '2' } }),
  '<div class="next-bout">Ella hat das letzte Gefecht gegen Malin Ava Mahutka (GER) 15:9 gewonnen. Nächstes Gefecht um 12:55 Uhr gegen Lotte Dammroff (NED), 16er-K.-o., Bahn 2.</div>');
assert.strictEqual(L.boutNote({ bouts: [] }, { ...SH, next_bout: { date: '2026-12-11', opponent: 'KUS Natasza', nat: 'POL', phase: 'Vorrunde' } }),
  '<div class="next-bout">Nächstes Gefecht gegen Natasza Kus (POL), Vorrunde.</div>');
assert.strictEqual(L.boutNote({ bouts: [] }, { ...SH, next_bout: { date: '2026-12-11', time: '09:00', from: ['KIM Hoyeon', 'TIE Zhihe'], phase: 'Halbfinale' } }),
  '<div class="next-bout">Nächstes Gefecht um 9 Uhr gegen die Siegerin aus Hoyeon Kim – Zhihe Tie, Halbfinale.</div>');
assert.strictEqual(L.boutNote({ bouts: [] }, { ...SH, next_bout: { date: '2026-12-11', phase: 'Haupttableau' } }), '');
const nat = { ...handel, out: true };
assert.strictEqual(live('2026-12-06').ellaOut({ results: [] }, nat), true, 'national ausgeschieden (Fencing Worldwide)');
assert.strictEqual(live('2026-12-06').ellaOut({ bouts: [{ date: '2026-12-06', win: false, score: '9:15' }] }, handel), false, 'national: K.-o.-Niederlage allein ist kein Aus (Hoffnungslauf)');
console.log('ok');
