#!/usr/bin/env python3
"""Run Agent Wrapped from this folder, with no install: python wrapped.py [command]."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from agent_wrapped.cli import main  # noqa: E402

raise SystemExit(main())
