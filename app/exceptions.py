from functools import wraps

from fastapi.responses import JSONResponse


class InvalidInput(ValueError):
    """A request value violates the API contract."""


class GroupNotFound(LookupError):
    """The requested group does not exist."""


def swallow(fn):
    @wraps(fn)
    def inner(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except InvalidInput as exc:
            return JSONResponse(status_code=400, content={"detail": str(exc)})
        except GroupNotFound as exc:
            return JSONResponse(status_code=404, content={"detail": str(exc)})
        except Exception:
            return JSONResponse(status_code=500, content={"detail": "something broke"})

    return inner
