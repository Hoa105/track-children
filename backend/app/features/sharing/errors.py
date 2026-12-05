from enum import Enum


class SharingErrorKind(Enum):
    INVALID_REQUEST = "invalid_request"
    NOT_FOUND = "not_found"
    CONFLICT = "conflict"


class SharingError(Exception):
    def __init__(self, kind: SharingErrorKind, message: str):
        super().__init__(message)
        self.kind = kind
