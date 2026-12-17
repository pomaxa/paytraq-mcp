#!/usr/bin/env python3
"""Run the server straight from a checkout: python3 server.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from paytraq_mcp.server import main  # noqa: E402

if __name__ == "__main__":
    main()
