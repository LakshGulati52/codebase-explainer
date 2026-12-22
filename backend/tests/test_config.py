import pytest

from app.config import Settings


@pytest.mark.parametrize("scheme", ["postgres", "postgresql", "postgresql+psycopg"])
def test_url_gets_the_psycopg_driver(scheme):
    settings = Settings(database_url=f"{scheme}://u:p@host/db?sslmode=require")
    assert settings.sqlalchemy_url == "postgresql+psycopg://u:p@host/db?sslmode=require"


def test_password_is_not_printed():
    settings = Settings(database_url="postgresql://u:topsecret@host/db")
    assert "topsecret" not in repr(settings)
