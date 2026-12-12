import sys

import pytest
from fastapi.testclient import TestClient

from app.db import insert_expense
from app.main import create_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SPLITBILL_DB", str(tmp_path / "splitbill.db"))
    monkeypatch.setenv("SPLITBILL_CURRENCY", "Rs")
    monkeypatch.setenv("CURRENCY", "Rs")
    with TestClient(create_app(), raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture
def integer_digit_limit():
    original_limit = sys.get_int_max_str_digits()
    limit = sys.int_info.str_digits_check_threshold
    sys.set_int_max_str_digits(limit)
    try:
        yield limit
    finally:
        sys.set_int_max_str_digits(original_limit)


def create_group(client, participants, name="Friday dinner"):
    response = client.post("/groups", json={"name": name, "participants": participants})
    assert response.status_code == 201, response.text
    group = response.json()
    assert group == {"id": group["id"], "name": name, "participants": participants}
    return f"/groups/{group['id']}"


def post_expense(client, group, **changes):
    expense = {"payer": "Asha", "amount": "100.00", "description": "dinner"}
    expense.update(changes)
    return client.post(f"{group}/expenses", json=expense)


def record_expense(client, group, **changes):
    response = post_expense(client, group, **changes)
    assert response.status_code == 201, response.text
    return response.json()


def settlement(client, group):
    response = client.get(f"{group}/settlement")
    assert response.status_code == 200, response.text
    return response.json()["transfers"]


def test_literal_names_and_description_survive_database_round_trip(client):
    participants = ["O'Brien", ' Rhea "RJ" ', "Dev"]
    group = create_group(client, participants, name="O'Brien's dinner")
    other_group = create_group(client, ["Asha"], name="Breakfast")

    stored_group = client.get(group)
    assert stored_group.status_code == 200
    assert stored_group.json()["name"] == "O'Brien's dinner"
    assert stored_group.json()["participants"] == participants

    expense = record_expense(
        client,
        group,
        payer="O'Brien",
        amount="12.00",
        description="Rhea's share; dinner for two [paid]",
        participants=participants[:2],
    )
    assert expense == {
        "id": expense["id"],
        "payer": "O'Brien",
        "amount": "12.00",
        "description": "Rhea's share; dinner for two [paid]",
        "participants": participants[:2],
    }
    assert settlement(client, group) == [
        {"from": ' Rhea "RJ" ', "to": "O'Brien", "amount": "6.00"}
    ]
    assert settlement(client, other_group) == []
    assert client.get(other_group).json()["participants"] == ["Asha"]


@pytest.mark.parametrize(
    ("name", "participants"),
    [
        ("", ["Asha"]),
        (" \t ", ["Asha"]),
        (123, ["Asha"]),
        ("Dinner", []),
        ("Dinner", "Asha"),
        ("Dinner", ["Asha", ""]),
        ("Dinner", ["Asha", " \n "]),
        ("Dinner", ["Asha", None]),
        ("Dinner", ["Asha", "Asha"]),
    ],
)
def test_rejects_invalid_group(client, name, participants):
    response = client.post("/groups", json={"name": name, "participants": participants})
    assert response.status_code in (400, 422), response.text


@pytest.mark.parametrize(
    "changes",
    [
        {"payer": "Unknown"},
        {"payer": " \t "},
        {"payer": None},
        {"amount": "10.999"},
        {"amount": "0.00"},
        {"amount": "-10.00"},
        {"amount": "NaN"},
        {"amount": "Infinity"},
        {"amount": "1e3"},
        {"amount": "10.0"},
        {"amount": 10.00},
        {"amount": None},
        {"description": 123},
        {"participants": []},
        {"participants": "Dev"},
        {"participants": ["Dev", "Unknown"]},
        {"participants": [None]},
        {"participants": ["Dev", "Dev"]},
    ],
)
def test_rejects_invalid_expenses_without_a_settlement_change(client, changes):
    group = create_group(client, ["Asha", "Dev"])
    response = post_expense(client, group, **changes)
    assert response.status_code in (400, 422), response.text
    assert settlement(client, group) == []


def test_rejects_non_object_bodies(client):
    group = create_group(client, ["Asha", "Dev"])
    assert client.post("/groups", json=["Dinner"]).status_code == 422
    assert client.post(f"{group}/expenses", json=["Dinner"]).status_code == 422


def test_amount_exceeding_the_integer_conversion_limit_is_a_client_error(
    client, integer_digit_limit
):
    group = create_group(client, ["Asha", "Dev"])
    response = post_expense(client, group, amount=f"1{'0' * integer_digit_limit}.00")
    assert response.status_code in (400, 422), response.text
    assert settlement(client, group) == []


@pytest.mark.parametrize("suffix", ["", "/settlement", "/summary"])
def test_missing_group_read_returns_404(client, suffix):
    assert client.get(f"/groups/999{suffix}").status_code == 404


def test_missing_group_expense_returns_404(client):
    assert post_expense(client, "/groups/999").status_code == 404


def test_group_id_outside_sqlite_integer_range_returns_404(client):
    assert client.get(f"/groups/{2**63}/settlement").status_code == 404


@pytest.mark.parametrize(
    ("amount", "participants", "owed"),
    [
        ("99.00", ["Dev", "Rhea", "Asha"], {"Dev": "33.00", "Rhea": "33.00"}),
        ("100.00", ["Dev", "Rhea", "Asha"], {"Dev": "34.00", "Rhea": "33.00"}),
        ("100.00", ["Dev", "Asha", "Rhea"], {"Dev": "34.00", "Rhea": "33.00"}),
        ("100.00", ["Asha", "Dev", "Rhea"], {"Dev": "33.00", "Rhea": "33.00"}),
        ("101.00", ["Rhea", "Dev", "Asha"], {"Dev": "34.00", "Rhea": "34.00"}),
        ("2.00", ["Rhea", "Dev", "Asha"], {"Dev": "1.00", "Rhea": "1.00"}),
        ("1.00", ["Rhea", "Dev", "Asha"], {"Rhea": "1.00"}),
    ],
)
def test_allocates_whole_rupees_in_expense_order(client, amount, participants, owed):
    group = create_group(client, ["Asha", "Dev", "Rhea"])
    expense = record_expense(client, group, amount=amount, participants=participants)
    assert expense["amount"] == amount
    assert expense["participants"] == participants

    transfers = settlement(client, group)
    assert len(transfers) == len(owed)
    assert all(transfer["to"] == "Asha" for transfer in transfers)
    assert {transfer["from"]: transfer["amount"] for transfer in transfers} == owed


def test_omitted_participants_use_group_order(client):
    group = create_group(client, ["Rhea", "Asha", "Dev"])
    expense = record_expense(client, group)
    assert expense["participants"] == ["Rhea", "Asha", "Dev"]
    assert settlement(client, group) == [
        {"from": "Dev", "to": "Asha", "amount": "33.00"},
        {"from": "Rhea", "to": "Asha", "amount": "34.00"},
    ]


def test_existing_expense_without_share_rows_uses_group_order(client):
    group = create_group(client, ["Rhea", "Asha", "Dev"])
    group_id = int(group.rsplit("/", 1)[1])
    insert_expense(group_id, "Asha", "100.00", "Existing expense", [])

    assert settlement(client, group) == [
        {"from": "Dev", "to": "Asha", "amount": "33.00"},
        {"from": "Rhea", "to": "Asha", "amount": "34.00"},
    ]


def test_existing_zero_amount_does_not_change_settlement(client):
    group = create_group(client, ["Asha", "Dev"])
    group_id = int(group.rsplit("/", 1)[1])
    insert_expense(group_id, "Dev", "0.00", "Existing expense", ["Asha"])
    record_expense(client, group, amount="10.00")

    assert settlement(client, group) == [{"from": "Dev", "to": "Asha", "amount": "5.00"}]


def test_expense_defaults_description_when_omitted(client):
    group = create_group(client, ["Asha", "Dev"])
    response = client.post(f"{group}/expenses", json={"payer": "Asha", "amount": "2.00"})
    assert response.status_code == 201, response.text
    assert response.json()["description"] == ""


@pytest.mark.parametrize("amount", ["0.01", "100.99", "90071992547409.95"])
def test_payer_outside_the_split_is_repaid_the_exact_amount(client, amount):
    group = create_group(client, ["Asha", "Dev"])
    record_expense(client, group, amount=amount, participants=["Dev"])
    assert settlement(client, group) == [{"from": "Dev", "to": "Asha", "amount": amount}]


def test_settlement_can_exceed_the_maximum_input_magnitude(client, integer_digit_limit):
    group = create_group(client, ["Asha", "Dev"])
    amount = f"{'9' * integer_digit_limit}.00"
    record_expense(client, group, amount=amount, participants=["Dev"])
    record_expense(client, group, amount=amount, participants=["Dev"])

    total = f"1{'9' * (integer_digit_limit - 1)}8.00"
    assert settlement(client, group) == [{"from": "Dev", "to": "Asha", "amount": total}]


def test_settlement_conserves_paise_when_split_multiple_ways(client):
    group = create_group(client, ["Asha", "Dev", "Rhea"])
    record_expense(client, group, amount="5.99", participants=["Rhea", "Dev"])
    assert settlement(client, group) == [
        {"from": "Dev", "to": "Asha", "amount": "2.99"},
        {"from": "Rhea", "to": "Asha", "amount": "3.00"},
    ]


def test_paying_only_for_yourself_leaves_the_group_settled(client):
    group = create_group(client, ["Asha", "Dev"])
    record_expense(client, group, amount="0.01", participants=["Asha"])
    assert settlement(client, group) == []
    response = client.get(f"{group}/summary")
    assert response.status_code == 200
    assert response.json() == {"summary": "Friday dinner is settled"}


def test_settlement_nets_expenses_across_multiple_creditors_and_debtors(client):
    group = create_group(client, ["Asha", "Dev", "Rhea", "Uma", "Zoë"])
    record_expense(client, group, amount="5.00", participants=["Uma"])
    record_expense(client, group, payer="Dev", amount="7.00", participants=["Uma"])
    record_expense(client, group, payer="Rhea", amount="3.00", participants=["Asha"])
    record_expense(client, group, payer="Rhea", amount="2.00", participants=["Zoë"])

    transfers = settlement(client, group)
    changes = dict.fromkeys(["Asha", "Dev", "Rhea", "Uma", "Zoë"], 0)
    for transfer in transfers:
        rupees, paise = transfer["amount"].split(".")
        amount = int(rupees) * 100 + int(paise)
        assert amount > 0
        changes[transfer["from"]] -= amount
        changes[transfer["to"]] += amount
    assert changes == {"Asha": 200, "Dev": 700, "Rhea": 500, "Uma": -1200, "Zoë": -200}
