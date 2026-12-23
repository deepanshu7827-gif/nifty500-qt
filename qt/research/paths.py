import os, pathlib
from .. import config as C

PERMITTED_PRIVATE = "PRIVATE_PERSONAL_RESEARCH_ONLY - no redistribution (subscription terms; no written redistribution licence held)"

def private_dir() -> pathlib.Path:
    p = pathlib.Path(os.environ.get("QT_PRIVATE_DIR") or (C.ROOT / "private")); p.mkdir(parents=True, exist_ok=True); (p / "raw").mkdir(exist_ok=True); return p

def public_data_dir() -> pathlib.Path:
    return pathlib.Path(os.environ.get("QT_PUBLIC_DATA_DIR") or (C.ROOT / "docs" / "data"))
