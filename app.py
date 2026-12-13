"""Vercel Python FastAPI entrypoint (exports `app` from c-gpt.py)."""

import importlib

_mod = importlib.import_module("c-gpt")
app = _mod.app
