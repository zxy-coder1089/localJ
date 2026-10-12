# -*- coding: utf-8 -*-
"""Compatibility entry point for the isolated publication regression suite.

Both reference validation and submitted-code execution are stubbed explicitly in
that suite. Real Docker checks are separate integration runs.
"""
import unittest

if __name__ == "__main__":
    unittest.main(module="local.tests.test_publication")
