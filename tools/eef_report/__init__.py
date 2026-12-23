"""Derived EEF reports: publication-quality figures, tables and HTML from preserved evidence.

The shared EEF kit (eef/core, contracts, templates) is not changed. This package reads the original
evidence of a campaign, verifies its checksums, and writes derived files to a separate directory.
Original files are never modified. No cloud call and no network. See README.md.
"""

VERSION = "1.0.0"
NAME = "pdr-eef-derived-report"
