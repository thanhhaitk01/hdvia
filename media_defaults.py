"""No pre-approved representative destination photos are currently enabled.

Previous curated photographs included known mismatches (for example, the Hue
and Hanoi images reported by HDVs). Keep the registry empty until each new
candidate has explicit pixel-level verification against its destination.
Unverified local illustrations are UI placeholders, not documentary photos.
"""
from __future__ import annotations

# Deliberately empty: never ship legacy representative photographs by default.
REPRESENTATIVE_MEDIA: dict[str, dict] = {}


def media_for_slug(slug: str) -> dict:
    """Return media only after a destination is explicitly curated and verified."""
    return {}
