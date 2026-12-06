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
console.log('ok');
