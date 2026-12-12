import sqlite3
from contextlib import closing

import pytest

from app import config, db
from app.exceptions import swallow
from app.notifications import format_summary


@pytest.mark.parametrize(
    ("setting", "preferred", "legacy", "default"),
    [
        (config.database_path, "SPLITBILL_DB", "DB_PATH", "splitbill.db"),
        (config.currency_label, "SPLITBILL_CURRENCY", "CURRENCY", "Rs"),
    ],
)
def test_configuration_precedence(monkeypatch, setting, preferred, legacy, default):
    monkeypatch.delenv(preferred, raising=False)
    monkeypatch.delenv(legacy, raising=False)
    assert setting() == default

    monkeypatch.setenv(legacy, "legacy")
    assert setting() == "legacy"

    monkeypatch.setenv(preferred, "preferred")
    assert setting() == "preferred"


def test_notification_renders_every_transfer_with_configured_currency(monkeypatch):
    monkeypatch.setenv("SPLITBILL_CURRENCY", "₹")
    transfers = [
        {"from": "Dev", "to": "O'Brien", "amount": "34.00"},
        {"from": "Rhea", "to": "O'Brien", "amount": "33.00"},
    ]
    assert format_summary("Dinner", transfers) == (
        "Dinner | Dev pays O'Brien ₹ 34.00 | Rhea pays O'Brien ₹ 33.00"
    )
    assert format_summary("Dinner", []) == "Dinner is settled"


def test_unexpected_database_error_returns_a_generic_server_error():
    @swallow
    def endpoint():
        raise sqlite3.OperationalError("failed to open an internal database path")

    response = endpoint()
    assert response.status_code == 500
    assert response.body == b'{"detail":"something broke"}'


def test_schema_failure_closes_connection(tmp_path, monkeypatch):
    path = tmp_path / "corrupt.db"
    path.write_bytes(b"This file is not a SQLite database.")
    connection = sqlite3.connect(path)
    monkeypatch.setattr(db.sqlite3, "connect", lambda _: connection)

    with pytest.raises(sqlite3.DatabaseError, match="file is not a database"):
        db.get_conn()

    with pytest.raises(sqlite3.ProgrammingError, match="closed database"):
        connection.execute("SELECT 1")


@pytest.fixture
def database_path(tmp_path, monkeypatch):
    path = tmp_path / "splitbill.db"
    monkeypatch.setenv("SPLITBILL_DB", str(path))
    return path


def test_group_insert_rolls_back_parent_and_members(database_path):
    with pytest.raises(sqlite3.ProgrammingError, match="not supported"):
        db.insert_group("Trip", ["Dev", object()])

    with closing(sqlite3.connect(database_path)) as connection:
        assert connection.execute("SELECT name FROM groups").fetchall() == []
        assert connection.execute("SELECT name FROM members").fetchall() == []
    group_id = db.insert_group("Trip", ["Dev", "Asha"])
    assert db.get_group(group_id)["participants"] == ["Dev", "Asha"]


def test_expense_insert_rolls_back_parent_and_shares(database_path):
    group_id = db.insert_group("Trip", ["Dev", "Asha"])

    with pytest.raises(sqlite3.ProgrammingError, match="not supported"):
        db.insert_expense(group_id, "Dev", "20.00", "Cab", ["Dev", object()])

    assert db.list_expenses(group_id) == []
    with closing(sqlite3.connect(database_path)) as connection:
        assert connection.execute("SELECT name FROM expense_shares").fetchall() == []
    expense_id = db.insert_expense(group_id, "Dev", "20.00", "Cab", ["Asha", "Dev"])
    assert db.list_expenses(group_id) == [
        {
            "id": expense_id,
            "payer": "Dev",
            "amount": "20.00",
            "description": "Cab",
            "participants": ["Asha", "Dev"],
        }
    ]
