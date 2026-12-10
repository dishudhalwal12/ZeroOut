"""Vercel Python Function entrypoint for ZeroOut.

Vercel invokes this module as the ASGI application for every ``/api/*``
(and ``/health``) request rewritten in ``vercel.json``. The FastAPI app
itself lives under ``backend/app`` (shared unchanged with the Render /
Docker deployment, whose entrypoint remains ``app.main:app``), so this
shim only puts ``backend/`` on ``sys.path`` and re-exports ``app``.
"""

import sys
from pathlib import Path

_BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.main import app  # noqa: E402

__all__ = ["app"]
