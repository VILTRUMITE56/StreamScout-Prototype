from dataclasses import dataclass


@dataclass
class ScoutError(Exception):
    code: str
    message: str
    status: int = 422
