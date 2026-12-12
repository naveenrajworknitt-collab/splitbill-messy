from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.currency_utils import format_paise, parse_paise
from app.db import get_group, insert_expense, list_expenses
from app.exceptions import GroupNotFound, InvalidInput, swallow
from app.models import expense_payload
from app.notifications import format_summary
from app.settlement_engine import settle

router = APIRouter()


def _check_amount(raw_amount):
    amount = parse_paise(raw_amount)
    if amount <= 0:
        raise InvalidInput("amount must be positive")
    return format_paise(amount)


def _check_description(description):
    if description is None:
        return ""
    if not isinstance(description, str):
        raise InvalidInput("description")
    return description.strip()


def _check_participants(participants, members):
    if participants is None:
        return list(members)
    if not isinstance(participants, list) or not participants:
        raise InvalidInput("participants")
    seen = set()
    for person in participants:
        if not isinstance(person, str) or person not in members:
            raise InvalidInput("participant")
        if person in seen:
            raise InvalidInput("duplicate")
        seen.add(person)
    return participants


def _check_expense(payload, members):
    payer = payload.get("payer")
    if not isinstance(payer, str) or payer not in members:
        raise InvalidInput("payer")
    amount = _check_amount(payload.get("amount"))
    description = _check_description(payload.get("description"))
    participants = _check_participants(payload.get("participants"), members)
    return payer, amount, description, participants


@router.post("/groups/{group_id}/expenses")
@swallow
def post_expense(group_id: int, payload: dict):
    group = get_group(group_id)
    if group is None:
        raise GroupNotFound("missing")
    payer, amount, description, participants = _check_expense(payload, group["participants"])
    expense_id = insert_expense(group_id, payer, amount, description, participants)
    return JSONResponse(
        status_code=201,
        content=expense_payload(expense_id, payer, amount, description, participants),
    )


@router.get("/groups/{group_id}/settlement")
@swallow
def read_settlement(group_id: int):
    group = get_group(group_id)
    if group is None:
        raise GroupNotFound("missing")
    expenses = list_expenses(group_id)
    return JSONResponse(content={"transfers": settle(expenses, group["participants"])})


@router.get("/groups/{group_id}/summary")
@swallow
def read_summary(group_id: int):
    group = get_group(group_id)
    if group is None:
        raise GroupNotFound("missing")
    transfers = settle(list_expenses(group_id), group["participants"])
    return JSONResponse(content={"summary": format_summary(group["name"], transfers)})
