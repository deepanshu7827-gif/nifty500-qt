/* Browser/Node mirror of qt/portfolio.py (hard limits). Parity with Python is enforced by tests/fixtures/portfolio_cases.json. */
(function (root) {
  const DEFAULT_LIMITS = { max_positions: 8, max_pos_pct: 10.0, sector_cap_pct: 30.0, max_gross_pct: 100.0, adv_cap_pct: 1.0, min_fill: 0.5 };
  function clipWeight(wRisk, sectorUsed, grossUsed, nOpen, lim, advW) {
    if (nOpen >= lim.max_positions) return [0, 'max_positions', `max positions (${lim.max_positions}) already reached`];
    const intended = Math.min(wRisk, lim.max_pos_pct);
    const room = { sector: lim.sector_cap_pct - sectorUsed, gross: lim.max_gross_pct - grossUsed };
    if (advW != null) room.liquidity = advW;
    let w = intended, binding = wRisk > lim.max_pos_pct ? 'position' : null;
    for (const k of Object.keys(room)) { if (room[k] < w) { w = Math.max(room[k], 0); binding = k; } }
    if (w <= 1e-9 || w < lim.min_fill * intended) return [0, binding, `${binding} limit leaves ${Math.max(w, 0).toFixed(2)}% vs intended ${intended.toFixed(2)}%`];
    return [w, binding, null];
  }
  function allocate(cands, capital, riskPct, limIn) {
    const lim = Object.assign({}, DEFAULT_LIMITS, limIn || {});
    const usedSector = {}; let gross = 0; const out = [], skipped = [];
    const sorted = cands.map((c, i) => [c, i]).sort((a, b) => ((b[0].score || 0) - (a[0].score || 0)) || (a[1] - b[1])).map(x => x[0]);
    for (const c of sorted) {
      const sd = (c.entry - c.stop) / c.entry;
      if (sd <= 0) { skipped.push({ symbol: c.symbol, reason: 'stop is not below entry' }); continue; }
      const wRisk = riskPct / sd;
      const advW = c.turnover_cr ? lim.adv_cap_pct / 100 * c.turnover_cr * 1e7 / capital * 100 : null;
      const [w, binding, why] = clipWeight(wRisk, usedSector[c.sector] || 0, gross, out.length, lim, advW);
      if (why) { skipped.push({ symbol: c.symbol, reason: why }); continue; }
      const qty = Math.floor(w / 100 * capital / c.entry);
      if (qty < 1) { skipped.push({ symbol: c.symbol, reason: 'allowed size is below one share' }); continue; }
      const wAct = qty * c.entry / capital * 100;
      usedSector[c.sector] = (usedSector[c.sector] || 0) + wAct; gross += wAct;
      out.push({ symbol: c.symbol, sector: c.sector, entry: c.entry, stop: c.stop, qty, value: qty * c.entry, weight_pct: wAct,
                 risk_amt: qty * (c.entry - c.stop), risk_pct_of_capital: qty * (c.entry - c.stop) / capital * 100, binding });
    }
    return { allocations: out, skipped, limits: lim, totals: { gross_pct: gross, risk_amt: out.reduce((s, a) => s + a.risk_amt, 0), sector_pct: usedSector, n: out.length } };
  }
  /* Mirror of qt/top3.py sizing() (selection-v2, gap-aware): per-share risk = max(entry - stop, entry x gap_stress% / 100);
     quantity = floor(permitted risk / per-share risk), position <= max_position_pct, aggregate STRESSED risk <= max_aggregate_risk_pct. */
  function sizeTop(picks, capital, s) {
    s = Object.assign({ risk_per_trade_pct: 0.5, max_aggregate_risk_pct: 1.5, max_position_pct: 10 }, s || {});
    const out = []; let agg = 0, aggStop = 0, used = 0;
    for (const p of picks) {
      const normal = p.entry - p.stop; if (normal <= 0) continue;
      const stress = p.gap_risk ? p.gap_risk.stressed_loss_pct : null, per = stress != null ? Math.max(normal, p.entry * stress / 100) : normal;
      let q = Math.floor(capital * s.risk_per_trade_pct / 100 / per); q = Math.min(q, Math.floor(capital * s.max_position_pct / 100 / p.entry));
      const room = capital * s.max_aggregate_risk_pct / 100 - agg; if (q * per > room) q = Math.floor(Math.max(room, 0) / per);
      if (q < 1) { out.push({ symbol: p.symbol, qty: 0 }); continue; }
      const val = q * p.entry, loss = q * per, sl = q * normal; agg += loss; aggStop += sl; used += val;
      out.push({ symbol: p.symbol, qty: q, entry_value: val, stop_loss_amount: sl, stressed_loss: loss, max_planned_loss: loss, risk_basis: per > normal ? 'STRESSED' : 'STOP',
                 risk_pct_of_capital: loss / capital * 100, stop_risk_pct_of_capital: sl / capital * 100 });
    }
    return { positions: out, portfolio_risk_pct: agg / capital * 100, portfolio_stop_risk_pct: aggStop / capital * 100, capital_allocated: used, remaining_capital: capital - used };
  }
  /* Mirror of qt/selection.pick over top3.json "pool" so the max-stop setting can be changed in the browser. */
  function selectTop(pool, status, limit, rules, regimeOn, nmax, gapLimit) {
    if (gapLimit == null) gapLimit = 5;
    const clip = x => Math.min(Math.max(x, 0), 1), w = rules.weights.stop_quality;
    let c = pool.filter(p => p.status === status && p.other_fails.length === 0 && p.downside_pct <= limit && p.gap_risk.stressed_loss_pct <= gapLimit && (status !== 'VALIDATED' || regimeOn));
    c = c.map(p => Object.assign({}, p, { sc: p.score_wo_stop + w * clip(1 - p.downside_pct / limit) })).sort((a, b) => b.sc - a.sc);
    const ch = [];
    for (const p of c) {
      if (ch.length >= nmax) break; if (p.sc < rules.min_score) continue;
      if (ch.some(x => x.sector === p.sector) && rules.max_per_sector <= 1) continue;
      if (ch.some(x => (p.corr[x.symbol] != null && p.corr[x.symbol] > rules.max_pair_corr))) continue;
      ch.push(p);
    }
    return ch;
  }
  const api = { DEFAULT_LIMITS, clipWeight, allocate, sizeTop, selectTop };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.Portfolio = api;
})(typeof window !== 'undefined' ? window : globalThis);
