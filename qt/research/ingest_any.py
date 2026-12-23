import pathlib
from . import tabular, broker

def import_any(path, symbol=None, as_of=None, kind=None, provider=None, mapper=None, today=None):
    ext = pathlib.Path(path).suffix.lower()
    if ext in (".pdf", ".html", ".htm"): return broker.import_report(path, symbol=symbol, mapper=mapper, today=today)
    if ext in (".csv", ".xlsx", ".xlsm", ".xls"): return tabular.import_table(path, provider=provider, as_of=as_of, kind_hint=kind, mapper=mapper, today=today)
    return dict(file=pathlib.Path(path).name, status="REJECTED", errors=[f"unsupported file type {ext or '(none)'}: use Screener CSV/Excel, Trendlyne Excel, or broker PDF/HTML"])
