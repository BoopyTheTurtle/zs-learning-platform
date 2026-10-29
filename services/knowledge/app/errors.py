"""The error body every route returns: a stable code for programs and a message for people."""

from fastapi import HTTPException


def error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})
