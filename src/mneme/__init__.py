"""Mneme: the common data model of Daedalus.

Plots (and later other items) are stored as data + description + record in one file, and
indexed in a searchable catalogue. See docs/format.md for the format.
"""

from .canon import canonical_json, content_id
from .catalogue import Catalogue, CatalogueError
from .item import Item, ItemError, plot_item, read, save, write
from .plot import Axis, Panel, PlotDescription, PlotError, Series
from .record import LEVELS, METHODS, STAGES, RecordError

__version__ = "0.1.0"

__all__ = [
    "Axis", "Catalogue", "CatalogueError", "Item", "ItemError", "LEVELS", "METHODS", "Panel",
    "PlotDescription", "PlotError", "RecordError", "STAGES", "Series", "canonical_json",
    "content_id", "plot_item", "read", "save", "write", "__version__",
]
