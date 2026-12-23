"""RETIRED. The separate private dashboard on port 8810 no longer exists: the private broker research is part of the one existing dashboard.
Start it with   python -m qt.server --private   and open   http://127.0.0.1:8765/   (routes: qt/research/private_api.py; page extension: web/private_ext.js)."""
import sys

if __name__ == "__main__":
    sys.exit("The separate private server (port 8810) was retired.\nUse:  python -m qt.server --private   then open  http://127.0.0.1:8765/")
