import pytest
from pydantic import ValidationError

from forge_app.settings import Settings


def test_rejects_a_database_url_without_the_async_driver() -> None:
    with pytest.raises(ValidationError, match="postgresql\\+asyncpg"):
        Settings(database_url="postgresql://user:pw@localhost/db")


def test_accepts_an_asyncpg_url() -> None:
    url = "postgresql+asyncpg://user:pw@localhost/db"

    assert Settings(database_url=url).database_url == url
