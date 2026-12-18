"""Discovery shim for the WS-9 acceptance battery.

unittest discovery's default pattern is test*.py, which the battery's
name - tests/acceptance_agent_web.py - does not match. This module
imports its TestCase so the standard command
`python3 -m unittest discover -s tests -t .` runs the battery as part
of the suite. The battery itself lives only in acceptance_agent_web.py;
this file contains no test logic of its own.
"""
from tests.acceptance_agent_web import TestAgentWebAcceptance  # noqa: F401
