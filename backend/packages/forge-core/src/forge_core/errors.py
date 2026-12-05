"""Domain errors shared by FORGE CORE and products.

They carry no HTTP knowledge. The application layer maps them to status codes
(NotFoundError -> 404, ForbiddenError -> 403, ConflictError -> 409, InvalidError -> 422).
"""


class DomainError(Exception):
    code = "domain_error"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class NotFoundError(DomainError):
    code = "not_found"


class ConflictError(DomainError):
    code = "conflict"


class InvalidError(DomainError):
    """The request is well-formed but breaks a domain rule."""

    code = "invalid"


class ForbiddenError(DomainError):
    """The caller can see the resource but may not perform this action on it."""

    code = "forbidden"
