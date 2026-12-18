"""Guard battery for WS-1 (Accounts & the Door).

These are grep-style guards over the repository tree, enforcing house law:

* No hardcoded address: no IPv4 literal in any Python source under
  ``runrit/`` or ``tests/`` (addresses live in config, named hosts only).
* No default credential: no well-known placeholder credential strings and
  no string-literal credential assignment in ``runrit/`` source.
* The user-data guard: a root ``.gitignore`` covering secrets/credentials
  and the live data directory.
* No personal mail addresses baked into code or tests.

Run from the repo root::

    python3 -m unittest discover -s tests

This battery is standalone: it passes on a tree that contains only the
base commit plus these tests, and keeps passing (or reports a real
finding) once the sibling WS-1 slices land.
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Built from parts so this file does not itself contain the literal it
# hunts for (the pattern must never match its own source).
IPV4_RE = re.compile(
    r"\b(?:" + r"\d{1,3}" + r"[.]){3}" + r"\d{1,3}" + r"\b"
)

# Placeholder / default credential words, assembled from parts for the
# same reason: listing them literally would plant the very strings the
# battery forbids in the tree it scans.
BANNED_CREDENTIAL_WORDS = [
    "admin" + "123",
    "change" + "me",
    "let" + "mein",
    "pass" + "word123",
    "default" + "_" + "password",
    "default" + "password",
]

# A credential assigned a string literal, e.g. an equals sign followed by
# a quoted value of 3+ characters after the word for the credential.
# Form-field reads (bracket access) and comparisons (double equals) do
# not match: the pattern requires a single equals then a quote.
_CRED = "pass" + "word"
LITERAL_CRED_ASSIGN_RE = re.compile(
    _CRED + r"\s*=\s*\"[^\"]{3,}\"" + "|" + _CRED + r"\s*=\s*'[^']{3,}'",
    re.IGNORECASE,
)

# Personal mail markers, assembled from parts so this file stays clean
# under its own scan.
PERSONAL_MAIL_MARKERS = [
    "@" + "g" + "mail",
    "@" + "proton" + "mail",
]


def _iter_files(base, suffixes=None):
    if not base.is_dir():
        return
    for path in sorted(base.rglob("*")):
        if not path.is_file():
            continue
        parts = set(path.parts)
        if ".git" in parts or "__pycache__" in parts:
            continue
        if suffixes is not None and path.suffix not in suffixes:
            continue
        yield path


def _read(path):
    return path.read_text(encoding="utf-8", errors="ignore")


class TestNoHardcodedAddress(unittest.TestCase):
    def test_no_ipv4_literal_in_python_sources(self):
        offenders = []
        for base in (ROOT / "runrit", ROOT / "tests"):
            for path in _iter_files(base, suffixes={".py"}):
                for lineno, line in enumerate(_read(path).splitlines(), 1):
                    if IPV4_RE.search(line):
                        offenders.append(
                            "%s:%d: %s" % (path.relative_to(ROOT), lineno, line.strip())
                        )
        self.assertEqual([], offenders)


class TestNoDefaultCredential(unittest.TestCase):
    def test_no_banned_credential_words_in_app_source(self):
        offenders = []
        for path in _iter_files(ROOT / "runrit", suffixes={".py"}):
            text = _read(path).lower()
            for word in BANNED_CREDENTIAL_WORDS:
                if word in text:
                    offenders.append(
                        "%s contains banned credential word %r"
                        % (path.relative_to(ROOT), word)
                    )
        self.assertEqual([], offenders)

    def test_no_literal_credential_assignment_in_app_source(self):
        offenders = []
        for path in _iter_files(ROOT / "runrit", suffixes={".py"}):
            for lineno, line in enumerate(_read(path).splitlines(), 1):
                if LITERAL_CRED_ASSIGN_RE.search(line):
                    offenders.append(
                        "%s:%d: %s" % (path.relative_to(ROOT), lineno, line.strip())
                    )
        self.assertEqual([], offenders)


class TestUserDataGuard(unittest.TestCase):
    def test_gitignore_covers_secrets_credentials_and_data(self):
        gitignore = ROOT / ".gitignore"
        self.assertTrue(gitignore.is_file(), ".gitignore missing at repo root")
        text = _read(gitignore)
        for needle in (".env", "*secret*", "*credential*", "/data/"):
            self.assertIn(needle, text, ".gitignore lacks an entry covering %r" % needle)


class TestNoPersonalAddressesInCode(unittest.TestCase):
    def test_no_personal_mail_markers_in_app_or_tests(self):
        offenders = []
        for base in (ROOT / "runrit", ROOT / "tests"):
            for path in _iter_files(base):
                text = _read(path)
                for marker in PERSONAL_MAIL_MARKERS:
                    if marker in text:
                        offenders.append(
                            "%s contains personal mail marker %r"
                            % (path.relative_to(ROOT), marker)
                        )
        self.assertEqual([], offenders)


if __name__ == "__main__":
    unittest.main()
