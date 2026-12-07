"""Time zone names browsers send must work in the slim production images.

Debian 13 moved legacy names such as Asia/Calcutta (still sent by Chrome on Windows in India)
out of its tzdata package, in the API image and in the Postgres image. ``zone`` resolves them
from the ``tzdata`` Python package and returns the current name, which both sides know.
"""

import zoneinfo
from collections.abc import Iterator

import pytest

from forge_core.activity.service import zone
from forge_core.errors import InvalidError


@pytest.fixture
def package_zones_only() -> Iterator[None]:
    """Ignore the system zone database, as on an image without legacy names."""
    zoneinfo.reset_tzpath(to=[])
    zoneinfo.ZoneInfo.clear_cache()
    try:
        yield
    finally:
        zoneinfo.reset_tzpath()
        zoneinfo.ZoneInfo.clear_cache()


@pytest.mark.parametrize(
    ("sent", "current"),
    [
        ("Asia/Calcutta", "Asia/Kolkata"),
        ("Asia/Kolkata", "Asia/Kolkata"),
        ("US/Eastern", "America/New_York"),
        ("Europe/Kiev", "Europe/Kyiv"),
        ("America/New_York", "America/New_York"),
        ("Etc/GMT+5", "Etc/GMT+5"),
    ],
)
def test_names_resolve_to_their_current_name_without_system_zones(
    package_zones_only: None, sent: str, current: str
) -> None:
    assert zone(sent).key == current


def test_utc_resolves_to_its_canonical_zone() -> None:
    assert zone("UTC").key == "Etc/UTC"


@pytest.mark.parametrize("name", ["Mars/Olympus_Mons", "", "../etc/passwd"])
def test_unknown_zone_is_rejected(name: str) -> None:
    with pytest.raises(InvalidError, match="Unknown time zone"):
        zone(name)
