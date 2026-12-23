// Parity: browser selectTop()/sizeTop() must reproduce the lists and sizing the Python refresh wrote to docs/data/top3.json (default settings).
const fs = require('fs'), path = require('path');
const { selectTop, sizeTop } = require(path.join(__dirname, '..', 'web', 'portfolio.js'));
const T = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'docs', 'data', 'top3.json'), 'utf8'));
let bad = 0;
const key = x => x.symbol + '|' + x.setup;
for (const [status, listName] of [['VALIDATED', 'top_trading_opportunities'], ['RESEARCH', 'research_candidates']]) {
  const js = selectTop(T.pool, status, T.settings.max_stop_pct, T.rules, T.regime_on, 3, T.settings.max_gap_stress_pct).map(key), py = T[listName].map(key);
  if (JSON.stringify(js) !== JSON.stringify(py)) { bad++; console.log('SELECTION MISMATCH', status, js, py); }
}
const cases = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'sizing_cases.json'), 'utf8'));
for (const c of cases) {
  const got = sizeTop(c.picks, c.capital, c.settings).positions.map(p => [p.symbol, p.qty]);
  if (JSON.stringify(got) !== JSON.stringify(c.expect)) { bad++; console.log('SIZING MISMATCH', JSON.stringify(got), JSON.stringify(c.expect)); }
}
console.log(`selection + ${cases.length} sizing cases checked, mismatches: ${bad}`); process.exit(bad ? 1 : 0);
