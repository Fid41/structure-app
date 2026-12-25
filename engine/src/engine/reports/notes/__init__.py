"""Structural Notes (spec 24): the printable book about the designed structure."""

from engine.reports.notes.book import MODULES, Module, NotesHeader, build_notes
from engine.reports.notes.coverage import Entry

__all__ = ["MODULES", "Entry", "Module", "NotesHeader", "build_notes"]
