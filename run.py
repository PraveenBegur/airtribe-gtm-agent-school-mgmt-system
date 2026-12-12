#!/usr/bin/env python
"""
Entry point. Run with:
  uvicorn run:app --reload
"""
from app.api.main import app  # noqa: F401
