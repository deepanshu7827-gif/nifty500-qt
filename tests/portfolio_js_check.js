const fs = require('fs'), path = require('path');
const { allocate } = require(path.join(__dirname, '..', 'web', 'portfolio.js'));
const cases = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'portfolio_cases.json'), 'utf8'));
let bad = 0;
for (const c of cases) {
  const got = allocate(c.cands, c.capital, c.risk_pct, c.lim).allocations.map(a => [a.symbol, a.qty]);
  if (JSON.stringify(got) !== JSON.stringify(c.expect)) { bad++; console.log('MISMATCH', c.name, JSON.stringify(got), 'expected', JSON.stringify(c.expect)); }
}
// random parity vs python output
const py = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'random_parity.json'), 'utf8'));
for (const c of py) {
  const got = allocate(c.cands, c.capital, c.risk_pct, c.lim);
  const a = got.allocations.map(x => [x.symbol, x.qty]);
  if (JSON.stringify(a) !== JSON.stringify(c.expect)) { bad++; console.log('RANDOM MISMATCH', c.name, JSON.stringify(a), JSON.stringify(c.expect)); }
}
console.log(`checked ${cases.length} fixed + ${py.length} random cases, mismatches: ${bad}`);
process.exit(bad ? 1 : 0);
