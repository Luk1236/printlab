"""Lager: gemeinsame Bausteine der Katalog-Routen.

Ausgelagert aus ``inventory.py``.
"""

import logging

from pydantic import BaseModel

logger = logging.getLogger("backend.app.api.routes.inventory")


class BulkDeleteIdsRequest(BaseModel):
    ids: list[int]


_HEX_COLOR_PATTERN = r"^#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?$"
