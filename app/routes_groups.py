from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.db import get_group, insert_group
from app.exceptions import GroupNotFound, InvalidInput, swallow
from app.models import group_payload

router = APIRouter()


def _require_name(payload):
    name = payload.get("name")
    if not isinstance(name, str) or not name.strip():
        raise InvalidInput("name")
    people = payload.get("participants")
    if not isinstance(people, list) or not people:
        raise InvalidInput("participants")
    seen = set()
    for person in people:
        if not isinstance(person, str) or not person.strip():
            raise InvalidInput("participant")
        if person in seen:
            raise InvalidInput("duplicate")
        seen.add(person)
    return name, people


@router.post("/groups")
@swallow
def post_group(payload: dict):
    name, participants = _require_name(payload)
    group_id = insert_group(name, participants)
    return JSONResponse(status_code=201, content=group_payload(group_id, name, participants))


@router.get("/groups/{group_id}")
@swallow
def read_group(group_id: int):
    group = get_group(group_id)
    if group is None:
        raise GroupNotFound("missing")
    return JSONResponse(content=group)
