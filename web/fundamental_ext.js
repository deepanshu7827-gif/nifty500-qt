/* OWNER-ONLY Fundamental extension (artifact build). Reads private/fund_<SYMBOL> documents from the artifact's owner-only database.
   Presentation only: shows what was collected, with source, basis and fetch time; anything missing is shown as not collected, never estimated.
   It never changes scores, ranks, entries, stops, targets or trading status. */
(function(){
const DB=window.__DBX&&window.__DBX.db;if(!DB||window.__FUND_EXT__)return;window.__FUND_EXT__=1;
const FE=s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let FALL=null;const loadAll=()=>FALL||(FALL=DB.collection('private').get().then(s=>{const o={};s.docs.forEach(d=>{if(d.id.startsWith('fund_'))o[d.id.slice(5)]=d.data()});return o}));
/* ---------- styles (scoped to .fx-*) ---------- */
const css=document.createElement('style');css.textContent=`
.fx{display:flex;flex-direction:column;gap:14px}
.fx-head{display:flex;justify-content:space-between;align-items:flex-start;flex-wrap:wrap;gap:10px 18px}
.fx-title{font-size:20px;font-weight:700;color:#0B1F44;letter-spacing:-.01em;display:flex;align-items:center;flex-wrap:wrap;gap:8px}
.fx-meta{display:flex;flex-wrap:wrap;gap:4px 18px;color:var(--tx2);font-size:12.5px;margin-top:6px}
.fx-meta b{color:var(--tx);font-weight:600}
.fx-search{width:100%;max-width:320px;padding:9px 12px;border:1px solid var(--bd);border-radius:8px;font:inherit;font-size:13.5px;background:var(--s1);color:var(--tx)}
.fx-search:focus{outline:2px solid var(--ac);outline-offset:-1px}
.fx-selbar{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:10px}
.fx-sel{display:grid;gap:8px}
.fx-sel button{border:1px solid var(--bd);background:var(--s1);color:#0B1F44;border-radius:8px;padding:8px 10px;font:inherit;font-size:13px;font-weight:700;cursor:pointer;text-align:left;line-height:1.25;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.fx-sel button:hover{background:var(--s2)}
.fx-sel button small{display:block;font-weight:500;color:var(--tx3);font-size:12px;margin-top:1px}
.fx-sel button.on{background:#0B1F44;border-color:#0B1F44;color:#fff;box-shadow:0 2px 6px rgba(11,31,68,.25)}
.fx-sel button.on small{color:rgba(255,255,255,.78)}
.fx-tabs{display:flex;gap:2px;overflow-x:auto;border-bottom:1px solid var(--bd);margin:-4px 0 0;scrollbar-width:thin}
.fx-tabs button{padding:11px 14px;border:0;background:none;font:inherit;font-size:13px;font-weight:600;color:var(--tx2);border-bottom:3px solid transparent;white-space:nowrap;cursor:pointer;margin-bottom:-1px}
.fx-tabs button:hover{color:#0B1F44}
.fx-tabs button.on{color:#0B1F44;border-bottom-color:#0B1F44}
.fx-bar{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-bottom:12px}
.fx-bar h3{margin:0}
.fx-seg{display:inline-flex;border:1px solid var(--bd);border-radius:8px;overflow:hidden;background:var(--s1)}
.fx-seg button{border:0;background:none;padding:7px 14px;font:inherit;font-size:12.5px;font-weight:600;color:var(--tx2);cursor:pointer}
.fx-seg button+button{border-left:1px solid var(--bd)}
.fx-seg button.on{background:#0B1F44;color:#fff}
.fx-seg button[disabled]{opacity:.45;cursor:not-allowed}
.fx-gh{font-size:15px;font-weight:650;letter-spacing:-.005em;text-transform:none;color:var(--tx);margin:22px 0 10px;display:flex;align-items:center;gap:10px}
.fx-gh:first-child{margin-top:0}
.fx-gh:after{content:"";flex:1;height:1px;background:var(--bd)}
.fx-kg{display:grid;grid-template-columns:repeat(auto-fit,minmax(168px,1fr));gap:12px}
.fx-k{border:1px solid var(--bd);border-radius:10px;padding:12px 14px;background:var(--s1);min-width:0}
.fx-k .l{color:var(--tx2);font-size:12.5px;letter-spacing:0;text-transform:none;font-weight:600;line-height:1.3}
.fx-k .v{font-size:22px;font-weight:650;letter-spacing:-.02em;margin:5px 0 1px;font-variant-numeric:tabular-nums;white-space:nowrap;color:var(--tx)}
.fx-k .v .u{font-size:12.5px;font-weight:500;color:var(--tx3);margin-left:3px;letter-spacing:0}
.fx-k .v.neg{color:var(--r)}
.fx-k .v.na{color:var(--tx3);font-size:15px;font-weight:500}
.fx-k .s{color:var(--tx3);font-size:12px;line-height:1.35;min-height:15px}
.fx-tw{overflow:auto;max-height:600px;border:1px solid var(--bd);border-radius:10px;background:var(--s1)}
.fx-t{width:100%;border-collapse:separate;border-spacing:0;min-width:520px}
.fx-t th{position:sticky;top:0;z-index:2;background:var(--s2);color:var(--tx2);font-size:12px;font-weight:600;padding:10px 14px;text-align:right;border-bottom:1px solid var(--bd);cursor:default;white-space:nowrap}
.fx-t th.l,.fx-t td.l{text-align:left;position:sticky;left:0;z-index:1;background:var(--s1);min-width:200px;border-right:1px solid var(--hair)}
.fx-t th.l{z-index:3;background:var(--s2)}
.fx-t td{padding:11px 14px;text-align:right;font-size:14px;border-bottom:1px solid var(--hair);font-variant-numeric:tabular-nums;white-space:nowrap}
.fx-t tr:last-child td{border-bottom:0}
.fx-t td.l{font-weight:500;color:var(--tx)}
.fx-t tr.k td{font-weight:650}
.fx-t td.lat,.fx-t th.lat{background:var(--sel)}
.fx-t th.lat{color:#0B1F44}
.fx-t td.neg{color:var(--r)}
.fx-t td .na{color:var(--tx3);font-weight:400}
.fx-t tr:hover td{background:var(--s2)}
.fx-t tr:hover td.lat{background:var(--sel)}
.fx-al{display:flex;gap:12px;padding:12px 14px;border:1px solid var(--bd);border-left:4px solid var(--tx3);border-radius:10px;background:var(--s1)}
.fx-al.red{border-left-color:var(--r)}.fx-al.amber{border-left-color:var(--yb)}.fx-al.info{border-left-color:var(--ac)}
.fx-al .ic{flex:none;width:22px;height:22px;border-radius:50%;display:grid;place-items:center;font-size:12px;font-weight:800;color:#fff;background:var(--tx3)}
.fx-al.red .ic{background:var(--r)}.fx-al.amber .ic{background:var(--yb)}.fx-al.info .ic{background:var(--ac)}
.fx-al .t{font-weight:650;font-size:13.5px;color:var(--tx)}
.fx-al .t span{font-weight:700;font-size:12px;letter-spacing:.02em;text-transform:none;margin-left:8px;color:var(--tx3)}
.fx-al .d{font-size:13px;color:var(--tx);margin-top:2px}
.fx-al .w{font-size:12px;color:var(--tx2);margin-top:3px}
.fx-als{display:grid;gap:8px;grid-template-columns:repeat(auto-fit,minmax(min(340px,100%),1fr))}
.fx-chips{display:flex;flex-wrap:wrap;gap:8px}
.fx-chip{font-size:12px;font-weight:600;padding:4px 10px;border-radius:14px;border:1px solid var(--bd);background:var(--s2);color:var(--tx2)}
.fx-chip.red{background:rgba(var(--r-rgb),.1);border-color:rgba(var(--r-rgb),.3);color:var(--r)}
.fx-chip.amber{background:rgba(233,161,22,.14);border-color:rgba(233,161,22,.4);color:var(--y)}
.fx-chip.info{background:rgba(var(--ac-rgb),.08);border-color:rgba(var(--ac-rgb),.25);color:var(--ac)}
.fx-split{display:flex;height:22px;border-radius:6px;overflow:hidden;border:1px solid var(--bd)}
.fx-split div{min-width:2px}
.fx-leg{display:flex;flex-wrap:wrap;gap:6px 18px;margin-top:8px;font-size:12.5px;color:var(--tx2)}
.fx-leg i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px;vertical-align:-1px}
.fx-empty{border:1px dashed var(--bd);border-radius:10px;padding:22px;text-align:center;color:var(--tx2);background:var(--s2);font-size:13.5px}
.fx-empty b{display:block;color:var(--tx);margin-bottom:4px;font-size:14px}
.fx-note{font-size:12px;color:var(--tx3);line-height:1.5;margin-top:12px}
.fx-todo{display:grid;gap:8px;grid-template-columns:repeat(auto-fit,minmax(230px,1fr))}
.fx-todo div{display:flex;justify-content:space-between;gap:8px;border:1px solid var(--bd);border-radius:8px;padding:9px 12px;font-size:13px;background:var(--s1)}
.fx-todo span{color:var(--tx3);font-size:12px;white-space:nowrap}
@media(max-width:700px){.fx-title{font-size:17px}.fx-als{grid-template-columns:1fr}.fx-k .v{font-size:19px}.fx-t th,.fx-t td{padding:9px 10px}.fx-t th.l,.fx-t td.l{min-width:150px}}
`;document.head.appendChild(css);
/* ---------- helpers ---------- */
const NA='<span class="na">n/a</span>';
const nv=s=>{const t=String(s==null?'':s).replace(/[^\d.\-]/g,'');const x=parseFloat(t);return isFinite(x)?x:NaN};
const ENT=Object.assign;
const rowsOf=o=>{const r={};Object.entries(o||{}).forEach(([k,v])=>{if(Array.isArray(v)&&k!=='periods')r[k]=v});return r};
const lastIdx=(arr,pred)=>{for(let i=arr.length-1;i>=0;i--)if(pred(arr[i],i))return i;return -1};
const isFY=p=>/^[A-Z][a-z]{2} \d{4}$/.test(String(p||'').trim());
const KEYROW=/^(Sales|Revenue|Net Profit|Cash from Operating|Free Cash|ROCE|Promoters)/;
function tbl(periods,rows,opts){opts=opts||{};const keys=Object.keys(rows||{});
 if(!periods||!keys.length)return `<div class="fx-empty"><b>Not available</b>${FE(opts.empty||'This table was not collected for this stock.')}</div>`;
 const lat=lastIdx(periods,p=>p!=='TTM');
 return `<div class="fx-tw"><table class="fx-t"><thead><tr><th class="l">${FE(opts.first||'')}</th>${periods.map((p,i)=>`<th class="${i===lat?'lat':''}">${FE(p)}</th>`).join('')}</tr></thead><tbody>${keys.map(k=>`<tr class="${KEYROW.test(k)?'k':''}"><td class="l">${FE(k.replace(/_/g,' '))}</td>${(rows[k]||[]).map((v,i)=>{const n=nv(v);return `<td class="${i===lat?'lat':''}${v!==''&&n<0?' neg':''}">${v==null||v===''?NA:FE(v)}</td>`}).join('')}</tr>`).join('')}</tbody></table></div>`}
/* metric cards: value + unit + period note */
function split(v){const s=String(v==null?'':v).trim();if(!s||/^[%\s]*$/.test(s)||/^(Rs|₹)?\s*Cr\.?$/.test(s))return null;
 let m=s.match(/^(?:Rs|₹)?\s*(-?[\d,]*\.?\d+)\s*(%|Cr\.?)?$/);if(!m)return {v:s,u:''};return {v:m[1],u:m[2]==='Cr.'?'Cr':(m[2]||'')+(/^(Rs|₹)/.test(s)&&m[2]!=='%'?'':'')}}
function kcard(label,val,sub,unitOverride){const p=val==null?null:(typeof val==='object'?val:split(val));
 if(!p)return `<div class="fx-k"><div class="l">${FE(label)}</div><div class="v na">Not available</div><div class="s">${FE(sub||'Not provided by the source')}</div></div>`;
 const u=unitOverride!=null?unitOverride:p.u;const neg=nv(p.v)<0;
 return `<div class="fx-k"><div class="l">${FE(label)}</div><div class="v${neg?' neg':''}">${FE(p.v)}${u?`<span class="u">${FE(u)}</span>`:''}</div><div class="s">${FE(sub||'')}</div></div>`}
const lastNonEmpty=(arr,periods)=>{const i=lastIdx(arr||[],(v,i)=>v!==''&&v!=null&&periods[i]!=='TTM'&&String(v).trim()!=='');return i<0?null:{v:arr[i],p:periods[i]}};
function derived(d){const top=d.top||{},A=d.annual||{},Q=d.quarters||{},C=d.cashflow||{};const o={};
 const sk=A.Sales?'Sales':(A.Revenue?'Revenue':null);
 const yoy=(arr,per)=>{if(!arr)return null;const idx=[];per.forEach((p,i)=>{if(isFY(p)&&String(arr[i]||'').trim()!=='')idx.push(i)});if(idx.length<2)return null;const a=nv(arr[idx[idx.length-1]]),b=nv(arr[idx[idx.length-2]]);if(!isFinite(a)||!isFinite(b)||b<=0||a<0)return null;return {v:((a/b-1)*100).toFixed(1),u:'%',per:per[idx[idx.length-1]]+' vs '+per[idx[idx.length-2]]}};
 o.salesYoY=sk?yoy(A[sk],A.periods||[]):null;o.profYoY=yoy(A['Net Profit'],A.periods||[]);o.epsYoY=yoy(A['EPS in Rs'],A.periods||[]);
 o.opm=(Q['OPM %']&&Q.periods)?lastNonEmpty(Q['OPM %'],Q.periods):null;
 o.ocf=C['Cash from Operating Activity']?lastNonEmpty(C['Cash from Operating Activity'],C.periods||[]):null;
 o.fcf=C['Free Cash Flow']?lastNonEmpty(C['Free Cash Flow'],C.periods||[]):null;return o}
function kpis(d){const t=d.top||{},x=derived(d);const g=(title,cards)=>`<div class="fx-gh">${title}</div><div class="fx-kg">${cards.join('')}</div>`;
 const yo=o=>o?{v:o.v,u:o.u}:null;
 return g('Valuation',[kcard('Market cap',t['Market Cap'],'Latest, Screener','Rs Cr'),kcard('P/E',t['Stock P/E'],'Trailing','x'),kcard('Industry P/E',t['Industry PE'],'Screener industry median','x'),kcard('Price / book',t['Price to book value'],'Latest','x'),kcard('PEG ratio',t['PEG Ratio'],'Source-calculated','x')])
 +g('Profitability',[kcard('ROE',t['ROE'],'Latest'),kcard('ROCE',t['ROCE'],'Latest'),kcard('ROA',t['Return on assets'],'Latest'),kcard('Operating margin',x.opm?{v:String(x.opm.v).replace('%',''),u:'%'}:null,x.opm?'Quarter '+x.opm.p:''),kcard('ROE, 3-yr avg',t['ROE 3Yr'],'3-year'),kcard('ROCE, 3-yr avg',t['ROCE 3Yr'],'3-year')])
 +g('Financial health',[kcard('Debt / equity',t['Debt to equity'],'Latest','x'),kcard('Interest coverage',t['Int Coverage'],'Latest','x'),kcard('Operating cash flow',x.ocf?{v:x.ocf.v,u:'Rs Cr'}:null,x.ocf?'FY '+x.ocf.p:''),kcard('Free cash flow',x.fcf?{v:x.fcf.v,u:'Rs Cr'}:null,x.fcf?'FY '+x.fcf.p:'')])
 +g('Growth',[kcard('Revenue growth, last FY',yo(x.salesYoY),x.salesYoY?x.salesYoY.per+' (derived)':'Needs two positive years'),kcard('Profit growth, last FY',yo(x.profYoY),x.profYoY?x.profYoY.per+' (derived)':'Needs two positive years'),kcard('EPS growth, last FY',yo(x.epsYoY),x.epsYoY?x.epsYoY.per+' (derived)':'Needs two positive years'),kcard('Sales growth, 3-yr',t['Sales growth 3Years'],'Compounded, Screener'),kcard('EPS growth, 3-yr',t['EPS growth 3Years'],'Compounded, Screener')])}
function snapshot(d){const t=d.top||{},x=derived(d),yo=o=>o?{v:o.v,u:o.u}:null;
 return `<div class="fx-gh">Key financial snapshot</div><div class="fx-kg six">${[kcard('Revenue growth',yo(x.salesYoY),x.salesYoY?x.salesYoY.per:'Needs two positive years'),kcard('Profit growth (PAT)',yo(x.profYoY),x.profYoY?x.profYoY.per:'Needs two positive years'),kcard('ROE',t['ROE'],'Latest'),kcard('ROCE',t['ROCE'],'Latest'),kcard('Debt / equity',t['Debt to equity'],'Latest','x'),kcard('P/E',t['Stock P/E'],'Trailing','x')].join('')}</div>`}
/* ---------- flags -> research alerts ---------- */
const RULES=[
 [/P\/E .*above|PEG/i,'High valuation','amber','Valuation','The share price is high compared with earnings relative to its industry, so the stock has less room for disappointment.'],
 [/interest coverage|debt to equity|elevated debt/i,'Elevated debt or thin interest cover','amber','Financial health','Profits cover interest payments only thinly, or borrowing is large relative to equity.'],
 [/net loss|loss-making|every one of the last/i,'Weak profitability','amber','Profitability','Reported losses in the period shown mean there is no earnings base yet to value the business on.'],
 [/cash flow|free cash/i,'Cash flow','amber','Financial health','Cash generated from operations (or after capital spending) was negative or small, so growth may need outside funding.'],
 [/promoter holding.*(fell|decl)/i,'Falling promoter holding','amber','Governance','A falling promoter stake can mean selling or dilution; the reason has not been checked.'],
 [/promoter holding/i,'Promoter holding change','info','Governance','The promoter stake moved over the period shown. The reason has not been checked.'],
 [/FII holding|institution/i,'Institutional holding shift','info','Ownership','Foreign institutional ownership changed noticeably, which can add to price swings.'],
 [/margin/i,'Margin movement','info','Profitability','Operating margin moved noticeably across recent quarters.'],
 [/not cross-checked|unverified|blank|not collected|unavailable|not provided|missing|not comparable|short history|skips|EPS shown only/i,'Missing or unverified data','grey','Data quality','The figure or check is incomplete, so treat related numbers as unverified.']
];
function classify(f){const s=String(f);let r=RULES.find(x=>x[0].test(s));if(!r)r=[null,'Observation','info','Note','A fact worth knowing from the collected figures; it is not a recommendation.'];
 let sev=r[2];if(sev==='amber'&&/every|-\d|below 2|negative in every/i.test(s)&&/(net loss|interest coverage|operating cash flow|loss)/i.test(s)&&/every one|in every|-5\.|below 2/i.test(s))sev='red';
 return {title:r[1],sev,cat:r[3],text:s,why:r[4]}}
const ICON={red:'!',amber:'!',info:'i',grey:'?'},SEVLBL={red:'Needs attention',amber:'Caution',info:'For information',grey:'Data'};
function alerts(d,max){const all=(d.flags||[]).map(classify);const ord={red:0,amber:1,info:2,grey:3};all.sort((a,b)=>ord[a.sev]-ord[b.sev]);const list=max?all.slice(0,max):all;
 if(!all.length)return '<div class="fx-empty"><b>No automatic flags</b>None of the automatic checks fired on the collected figures. This is not a recommendation.</div>';
 const cnt={};all.forEach(a=>cnt[a.sev]=(cnt[a.sev]||0)+1);
 const chips=['red','amber','info','grey'].filter(k=>cnt[k]).map(k=>`<span class="fx-chip ${k}">${cnt[k]} ${SEVLBL[k].toLowerCase()}</span>`).join('');
 return `<div class="fx-chips" style="margin-bottom:10px">${chips}</div><div class="fx-als">${list.map(a=>`<div class="fx-al ${a.sev}"><div class="ic">${ICON[a.sev]}</div><div><div class="t">${FE(a.title)}<span>${FE(a.cat)}</span></div><div class="d">${FE(a.text)}</div><div class="w">Why it is shown: ${FE(a.why)}</div></div></div>`).join('')}</div>`+(max&&all.length>max?`<div class="fx-note">+ ${all.length-max} more on the Governance &amp; flags tab.</div>`:'')}
/* ---------- section bodies ---------- */
const NOTE='<div class="fx-note">Collected from your Screener subscription for the periods shown. <b>Not yet cross-checked against NSE/BSE filings</b>, so treat figures as unverified. Consolidated unless stated. Missing figures are shown as n/a and never estimated.</div>';
function seg(opts,cur,fn){return `<div class="fx-seg">${opts.map(o=>`<button class="${o[0]===cur?'on':''}" ${o[2]?'disabled title="'+FE(o[2])+'"':''} onclick="${o[2]?'':fn+"('"+o[0]+"')"}">${FE(o[1])}</button>`).join('')}</div>`}
const BASIS=(d)=>seg([['c','Consolidated'+(String(d.basis).toLowerCase()==='consolidated'?'':' (not available)'),String(d.basis).toLowerCase()==='consolidated'?'':'Consolidated not collected'],['s','Standalone','Standalone not collected yet']],'c','void');
function sharePanel(d){const s=d.shareholding||{},P=s.periods||[];if(!P.length)return '<div class="fx-empty"><b>Not available</b>Shareholding was not collected for this stock.</div>';
 const li=P.length-1,cols={Promoters:'#0B1F44',FIIs:'#1F6FE5',DIIs:'#5B9BD5',Public:'#B8C4D6'};
 const parts=Object.keys(cols).filter(k=>s[k]).map(k=>({k,v:nv(s[k][li]),c:cols[k]})).filter(x=>isFinite(x.v));
 return `<div class="fx-gh">Latest split · ${FE(P[li])}</div><div class="fx-split">${parts.map(x=>`<div style="width:${x.v}%;background:${x.c}" title="${FE(x.k)} ${x.v}%"></div>`).join('')}</div><div class="fx-leg">${parts.map(x=>`<span><i style="background:${x.c}"></i>${FE(x.k)} <b>${x.v.toFixed(2)}%</b></span>`).join('')}</div><div class="fx-gh">Last ${P.length} reported periods</div>${tbl(P,rowsOf(s),{first:'Holder'})}`}
function growthRows(d){const A=d.annual||{},P=A.periods||[],out={};const sk=A.Sales?'Sales':(A.Revenue?'Revenue':null);
 const yoy=arr=>P.map((p,i)=>{if(!isFY(p)||i===0)return '';let j=i-1;while(j>=0&&!isFY(P[j]))j--;if(j<0)return '';const a=nv(arr[i]),b=nv(arr[j]);return isFinite(a)&&isFinite(b)&&b>0&&a>=0?((a/b-1)*100).toFixed(1)+'%':'n/m'});
 if(sk)out[sk+' growth, YoY (derived)']=yoy(A[sk]);if(A['Net Profit'])out['Net profit growth, YoY (derived)']=yoy(A['Net Profit']);if(A['EPS in Rs'])out['EPS growth, YoY (derived)']=yoy(A['EPS in Rs']);return out}
const TABSET=[['ov','Overview'],['an','Annual'],['qt','Quarterly'],['rg','Profitability & growth'],['cf','Cash flow & debt'],['sh','Shareholding'],['sg','Segments'],['pe','Peers'],['gv','Governance & risks']];
function section(d,id){const A=d.annual||{},Q=d.quarters||{};
 const bar=(t,extra)=>`<div class="fx-bar"><h3 class="sec">${t}</h3><div style="display:flex;gap:10px;flex-wrap:wrap">${extra||''}</div></div>`;
 const fin=(cur)=>seg([['an','Annual'],['qt','Quarterly']],cur,'FXsub');
 if(id==='ov')return `${snapshot(d)}<div class="fx-gh" style="margin-top:32px">Top alerts</div>${alerts(d,3)}<div class="fx-note">Explore the other sections above for the full statements, ratios, cash flow, shareholding and risks.</div>${NOTE}`;
 if(id==='an')return bar('Annual financial statements (March year-end)',BASIS(d)+fin('an'))+tbl(A.periods,rowsOf(A),{first:'Rs Cr unless stated',empty:'Annual figures were not collected.'})+'<div class="fx-note">TTM = trailing twelve months. The highlighted column is the latest full financial year.</div>'+NOTE;
 if(id==='qt')return bar('Quarterly financial statements',BASIS(d)+fin('qt'))+tbl(Q.periods,rowsOf(Q),{first:'Rs Cr unless stated',empty:'Quarterly figures were not collected.'})+'<div class="fx-note">Only the last 4 reported quarters are collected so far; 12 to 16 quarters are planned.</div>'+NOTE;
 if(id==='rg'){const r=Object.assign({},d.returns?rowsOf(d.returns):{});const P=(d.returns||{}).periods;const oa=A['OPM %']?{'OPM % (annual)':A['OPM %']}:{};
  return bar('Profitability and growth',BASIS(d))+kpis(d)+`<div class="fx-gh" style="margin-top:28px">Returns</div>`+tbl(P,r,{first:'Ratio',empty:'Return ratios were not collected.'})+`<div class="fx-gh">Margins</div>`+tbl(A.periods,oa,{first:'Ratio',empty:'Margins were not collected.'})+`<div class="fx-gh">Growth (year on year, derived from the annual table)</div>`+tbl(A.periods,growthRows(d),{first:'Growth',empty:'Growth could not be derived.'})+'<div class="fx-note">n/m = not meaningful (a base year that is zero or negative). Growth rows are simple year-on-year changes of the collected figures, not forecasts.</div>'}
 if(id==='cf'){const t=d.top||{};const C=d.cashflow||{};return bar('Cash flow and debt analysis',BASIS(d))+`<div class="fx-kg" style="margin-bottom:14px">${kcard('Debt / equity',t['Debt to equity'],'Latest','x')}${kcard('Interest coverage',t['Int Coverage'],'Latest','x')}${kcard('Return on assets',t['Return on assets'],'Latest')}</div><div class="fx-gh">Annual cash flow</div>`+tbl(C.periods,rowsOf(C),{first:'Rs Cr',empty:'Cash flow was not collected.'})+'<div class="fx-note">Free cash flow is operating cash flow less capital spending as reported by the source. A blank means the source had not published that year. Total debt and net debt are not collected yet.</div>'}
 if(id==='sh')return bar('Shareholding pattern',BASIS(d))+sharePanel(d)+'<div class="fx-note">Promoter pledging is not collected yet.</div>';
 if(id==='sg')return bar('Segment performance')+'<div class="fx-empty"><b>Segment performance not collected yet</b>Revenue and profit by business segment need the segment note in the filings. It will be added with the NSE/BSE cross-check; nothing is estimated in the meantime.</div>';
 if(id==='pe')return bar('Peer comparison')+'<div class="fx-empty"><b>Peer comparison not collected yet</b>Peers will be taken from the same Screener industry group and compared on valuation, margins, returns and growth once collected.</div>';
 if(id==='gv'){const todo=[['Promoter pledging','Not collected'],['Auditor and audit opinion','Not collected'],['Related-party transactions','Not collected'],['Credit ratings','Not collected'],['Corporate actions','Not collected'],['NSE/BSE cross-check','Not done yet']];
  return bar('Governance and risk flags')+alerts(d)+`<div class="fx-gh" style="margin-top:22px">Governance checks still to be collected</div><div class="fx-todo">${todo.map(x=>`<div>${FE(x[0])}<span>${FE(x[1])}</span></div>`).join('')}</div>`+NOTE}
 return ''}
/* ---------- page ---------- */
let ST={sym:null,sub:'ov',q:''};let ALL={};
const colsFor=(n,w)=>{const maxC=Math.max(2,Math.floor((w+8)/128));if(maxC>=n)return n;for(let c=maxC;c>=2;c--){const l=n%c;if(l===0||l>=c-1)return c}return 2};
function fitSel(){const g=document.getElementById('fxsel');if(!g)return;const n=[...g.children].filter(b=>b.style.display!=='none').length;g.style.gridTemplateColumns=ST.q?'repeat(auto-fill,minmax(120px,1fr))':`repeat(${colsFor(n,g.clientWidth||600)},minmax(0,1fr))`}
function header(d){const t=d.top||{};return `<div class="fx-head"><div><div class="fx-title">${FE(d.symbol)} <span class="badge b-no">PRIVATE</span> <span class="badge b-mg">${FE(d.status||'RESEARCH')}</span></div><div class="fx-meta"><span>Basis <b>${FE(d.basis)}</b></span><span>Market cap <b>${FE((t['Market Cap']||'n/a').replace(/^₹\s*/,'Rs '))}</b></span><span>Latest reported period <b>${FE(d.latest_reported_period||'n/a')}</b></span><span>Source <b>${FE(d.source)}</b></span><span>Fetched <b>${FE(String(d.fetched_utc||'').replace('T',' ').replace('Z',' UTC'))}</b></span></div><div class="fx-meta"><span>Company name, sector and business description: not collected yet</span></div></div></div>`}
function render(){const syms=Object.keys(ALL).sort();if(!ST.sym||!ALL[ST.sym])ST.sym=syms[0];const d=ALL[ST.sym];
 const q=ST.q.trim().toUpperCase();
 const tag=s=>{const t=(ALL[s].top||{})['Market Cap'];return t?String(t).replace(/^₹\s*/,'Rs ').replace(/\.$/,''):'—'};
 $('#main').innerHTML=`<div class="fx"><div class="card"><div class="fx-selbar"><div><b style="color:#0B1F44;font-size:15px">Fundamentals</b> <span class="badge b-no">PRIVATE · owner only</span><div class="sub" style="margin-top:3px">${syms.length} companies collected. Shown only to you. Nothing here changes any trading rank, entry, stop or target.</div></div><input id="fxq" class="fx-search" placeholder="Search a stock symbol…" value="${FE(ST.q)}" autocomplete="off"></div><div class="fx-sel" id="fxsel">${syms.map(x=>`<button data-s="${FE(x)}" class="${x===ST.sym?'on':''}" onclick="FXpick('${FE(x)}')" style="${q&&!x.includes(q)?'display:none':''}">${FE(x)}<small>${FE(tag(x))}</small></button>`).join('')}</div></div>
 <div class="card">${header(d)}<div class="fx-tabs" style="margin-top:14px">${TABSET.map(t=>`<button class="${t[0]===ST.sub?'on':''}" onclick="FXsub('${t[0]}')">${t[1]}</button>`).join('')}</div><div style="margin-top:16px" id="fxbody">${section(d,ST.sub)}</div></div></div>`;
 const inp=$('#fxq');inp.oninput=()=>{ST.q=inp.value;const qq=ST.q.trim().toUpperCase();document.querySelectorAll('#fxsel button').forEach(b=>{b.style.display=!qq||b.dataset.s.includes(qq)?'':'none'});fitSel()};
 inp.onkeydown=e=>{if(e.key==='Enter'){const f=[...document.querySelectorAll('#fxsel button')].find(b=>b.style.display!=='none');f&&FXpick(f.dataset.s)}};
 fitSel()}
window.FXpick=s=>{ST.sym=s;ST.q='';render();scrollTo(0,0)};
window.FXsub=t=>{ST.sub=t;render()};window.FXvoid=()=>{};
if(window.ResizeObserver)new ResizeObserver(()=>fitSel()).observe(document.body);else addEventListener('resize',fitSel);
/* compact panel on the individual stock page */
const compact=d=>`${header(d)}<div style="margin-top:6px">${snapshot(d)}</div><div class="fx-gh" style="margin-top:22px">Top alerts</div>${alerts(d,3)}<div style="margin-top:14px"><button class="fx-seg" style="padding:8px 16px;font:inherit;font-size:13px;font-weight:600;cursor:pointer;background:#0B1F44;color:#fff;border-color:#0B1F44" onclick="go('Fundamentals','${FE(d.symbol)}')">Open full Fundamentals →</button></div>${NOTE}`;
const _SF=Stock;
Stock=async function(){const r=await _SF.apply(this,arguments);try{const sym=sel;const all=await loadAll();if(sel!==sym||cur!=='Individual Stock Research')return r;const old=document.getElementById('fundpanel');old&&old.remove();
 const d=all[sym];$('#main').insertAdjacentHTML('beforeend',`<div class="card" id="fundpanel" style="margin-top:14px">${d?compact(d):`<b>Fundamentals · ${FE(sym)}</b> <span class="badge b-no">PRIVATE</span><div class="fx-empty" style="margin-top:8px"><b>Not collected yet for this stock</b>Coverage is being widened from the current Top 3 and Top 10 towards all 500; nothing is estimated.</div>`}</div>`)}catch(e){}return r};
/* tab */
const TAB='Fundamentals';
if(!TABS.includes(TAB)){TABS.splice(TABS.indexOf('Individual Stock Research')+1,0,TAB)}
ICO[TAB]='<path d="M4 20V10M10 20V4M16 20v-8M22 20H2"/>';
const draw=()=>{$('#nav').innerHTML=TABS.map(t=>`<button data-t="${t}" title="${t}"><svg viewBox="0 0 24 24">${ICO[t]||''}</svg><span>${t}</span></button>`).join('');document.querySelectorAll('nav button').forEach(b=>b.classList.toggle('on',b.dataset.t==cur))};draw();
const _gf=go;
go=function(t,s){if(t!==TAB)return _gf(t,s);cur=TAB;charts=[];document.querySelectorAll('nav button').forEach(b=>b.classList.toggle('on',b.dataset.t==TAB));$('#pt').textContent=TAB;document.body.classList.remove('drawer','srch');scrollTo(0,0);
 loadAll().then(all=>{ALL=all;if(s&&all[s]){ST.sym=s;ST.q='';ST.sub='ov'}if(!Object.keys(all).length){$('#main').innerHTML='<div class="card"><div class="fx-empty"><b>Nothing collected yet</b>No fundamentals are stored.</div></div>';return}render()}).catch(e=>{$('#main').innerHTML='<div class="card verdict"><div class="big">FUNDAMENTALS NOT AVAILABLE</div><div class="sub">Owner-only data could not be read (are you signed in as the owner?).</div></div>'})};
})();
