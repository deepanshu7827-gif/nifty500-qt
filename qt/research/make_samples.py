"""SYNTHETIC sample files for testing the importers. Every number is invented; broker 'SampleBroker Securities' does not exist. Never real subscriber data.
python -m qt.research.make_samples [outdir]"""
import sys, pathlib, pandas as pd
CANARY = "SAMPLE-MARKER"           # the separation tests pass a fresh random marker per run, so the marker can never be in committed files
SYMS = [("DLF", "INE271C01023"), ("LTTS", "INE010V01017"), ("360ONE", "INE466L01038"), ("ABB", "INE117A01022")]

def make(out, canary=CANARY):
    out = pathlib.Path(out); out.mkdir(parents=True, exist_ok=True)
    scr = pd.DataFrame({"Name": ["DLF Ltd.", "L&T Technology Services Ltd.", "360 ONE WAM Ltd.", "ABB India Ltd.", "Unknown Co Ltd."], "NSE Code": ["DLF", "LTTS", "360ONE", "ABB", "ZZZNOPE"],
        "ISIN": [i for _, i in SYMS] + [""], "Current Price": [777, 4538, 1268, 5100, 10], "Price to Earning": [38.5, 33.0, 42.1, 70.2, 5], "Price to book value": [4.1, 7.2, 8.9, 14.0, 1],
        "EV / EBITDA": [30.1, 22.4, None, 45.3, 3], "Industry PE": [35.0, 28.0, 30.0, 40.0, 10], "Sales growth 3Years": [22.5, 14.1, 18.0, 17.5, 1], "Sales growth 5Years": [15.0, 12.0, 15.0, 13.0, 1],
        "Profit growth 3Years": [28.0, 11.0, 24.0, 40.0, 1], "Profit growth 5Years": [20.0, 10.0, 22.0, 22.0, 1], "EPS growth 3Years": [27.0, 10.0, 23.0, 39.0, 1], "QoQ Profits Var": [-14.0, 9.0, 12.0, 25.0, 0],
        "Return on equity": [9.8, 22.5, 17.0, 29.0, 3], "Return on capital employed": [11.0, 27.0, 18.0, 36.0, 3], "Debt to equity": [0.1, 0.0, 0.2, 0.0, 2.0], "Interest Coverage Ratio": [12.0, 40.0, 5.0, 90.0, 1.0],
        "OPM": [28.0, 18.5, 40.0, 17.0, 5], "NPM": [24.0, 14.0, 30.0, 12.0, 1], "Cash from operations": [1500, 900, 400, 1100, -10], "Free cash flow": [900, 600, 300, 700, -20],
        "Promoter holding": [74.1, 73.7, 0.0, 75.0, 50], "Pledged percentage": [0.0, 0.0, 0.0, 0.0, 30], "FII holding": [14.0, 9.0, 40.0, 8.0, 1], "DII holding": [8.0, 12.0, 30.0, 9.0, 1],
        "Change in promoter holding": [0.0, -0.1, 0.0, 0.0, -5], "Change in FII holding": [0.4, -0.3, 1.2, 0.2, 0], "Change in DII holding": [0.6, 0.8, -0.2, 0.3, 0],
        "Last result date": ["2026-10-30", "2026-10-22", "2026-10-28", "2026-11-05", "2025-01-01"]})
    scr.to_csv(out / "sample_screener_export.csv", index=False)
    tl = pd.DataFrame({"Stock Name": ["DLF Ltd.", "L&T Technology Services Ltd.", "360 ONE WAM Ltd."], "NSE Code": ["DLF", "LTTS", "360ONE"], "ISIN": [i for _, i in SYMS[:3]],
        "Trendlyne Durability Score": [58.0, 71.0, 66.0], "Trendlyne Valuation Score": [41.0, 49.0, 38.0], "Trendlyne Momentum Score": [63.0, 55.0, 72.0], "DVM Classification": ["Expensive Star", "Good Company", "Expensive Star"],
        "Consensus Target Price": [880.0, 5200.0, 1400.0], "No. of Analysts": [14, 22, 11], "Consensus Recommendation": ["Buy", "Buy", "Hold"], "Promoter Holding Change QoQ": [0.0, -0.1, 0.0], "FII Holding Change QoQ": [0.5, -0.4, 1.1], "DII Holding Change QoQ": [0.7, 0.9, -0.1]})
    tl.to_excel(out / "sample_trendlyne_export.xlsx", index=False)
    pd.DataFrame({"Date": ["2026-12-15", "2026-12-16"], "Stock": ["DLF Ltd.", "LTTS"], "NSE Code": ["DLF", "LTTS"], "Client Name": ["Sample Fund A", f"{canary} Capital"], "Buy/Sell": ["BUY", "SELL"], "Quantity": [1200000, 800000], "Price": [770.5, 4510.0]}).to_excel(out / "sample_bulk_deals.xlsx", index=False)
    html = f"""<html><body><h1>SampleBroker Securities - DLF Ltd. (NSE: DLF)</h1><p>Report date: 18 Dec 2026</p><p>Rating: BUY | Target price: Rs 880 (12-month horizon) | CMP: Rs 777</p>
<h2>Executive summary</h2><p>{canary} Synthetic summary: sample demand and launches remain strong in this invented report.</p><h2>Investment thesis</h2><p>Synthetic thesis text for testing only.</p>
<h2>Valuation</h2><p>We value the business on a sum-of-the-parts basis (synthetic).</p><h2>Key growth drivers</h2><p>Synthetic launch pipeline.</p><h2>Key risks</h2><p>Synthetic regulatory and demand risks.</p></body></html>"""
    (out / "sample_broker_report.html").write_text(html)
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(out / "sample_broker_report.pdf"), pagesize=A4)
    pages = [["SampleBroker Securities", "L&T Technology Services Ltd. (LTTS IN)  ISIN INE010V01017", "Report date: 12 Aug 2026", "Rating: HOLD   Target price: Rs 4,900 (12-month target)   CMP: Rs 4,400", "Executive summary", f"{canary} Synthetic page one summary for a stale call."],
             ["Investment thesis", "Synthetic thesis page two.", "Valuation", "We use 30x FY28E EPS (synthetic)."], ["Key risks", "Synthetic risks page three.", "Key growth drivers", "Synthetic drivers."]]
    for lines in pages:
        y = 800
        for l in lines: c.drawString(50, y, l); y -= 22
        c.showPage()
    c.save(); return out

if __name__ == "__main__": print(make(sys.argv[1] if len(sys.argv) > 1 else "tests/samples"))
