"""Everything this package raises. Connection failures also come through from httpx, as ``httpx.TransportError``."""

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .bulk import BulkOperation


class ShopifyClientError(Exception):
    """Base for every error in this package."""


class ResponseError(ShopifyClientError):
    """Shopify answered with an HTTP error."""

    def __init__(self, message: str, *, status_code: int, body: str = "") -> None:
        super().__init__(message)
        self.status_code = status_code
        self.body = body


class ShopUnavailableError(ResponseError):
    """The shop is frozen (402), locked (423) or doesn't exist (404). This can be temporary."""


class ForbiddenError(ResponseError):
    """Shopify refused the request with a 403, for instance because of an app's IP allowlist."""


class TokenExpiredError(ShopifyClientError):
    """Shopify no longer accepts the access token, so refresh it or ask the store to authorize the app again."""


class TokenGrantError(ResponseError):
    """Shopify refused to issue a token."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int,
        body: str = "",
        error_code: str | None = None,
        error_description: str | None = None,
    ) -> None:
        super().__init__(message, status_code=status_code, body=body)
        self.error_code = error_code
        self.error_description = error_description

    @property
    def needs_authorization(self) -> bool:
        """Whether a refresh token is spent for good, so the store has to authorize the app again.

        When this is False, keep the stored tokens: a wrong client secret is refused too, for every store.
        """
        return self.error_code in ("invalid_request", "invalid_grant") and (
            "requires an active refresh_token" in (self.error_description or "")
        )


class QueryError(ShopifyClientError):
    """Shopify answered with GraphQL errors.

    ``errors`` is what it reported, and ``data`` is whatever it returned alongside them.
    """

    def __init__(self, message: str, *, errors: list[dict[str, Any]], data: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.errors = errors
        self.data = data

    @property
    def codes(self) -> set[str]:
        return {code for error in self.errors if (code := (error.get("extensions") or {}).get("code"))}


class AccessDeniedError(QueryError):
    """The app may not read or change something, because of a missing scope or an approval it doesn't have."""

    @property
    def required_access(self) -> list[str]:
        """What Shopify says is needed, in its own words."""
        found = [(error.get("extensions") or {}).get("requiredAccess") for error in self.errors]
        return [access for access in found if access]


class UserError(ShopifyClientError):
    """A mutation was refused. ``user_errors`` is what it returned."""

    def __init__(self, message: str, *, user_errors: list[dict[str, Any]]) -> None:
        super().__init__(message)
        self.user_errors = user_errors

    @property
    def codes(self) -> set[str]:
        """The errors' codes, where the mutation has them."""
        return {error["code"] for error in self.user_errors if error.get("code")}


class RetryableError(ShopifyClientError):
    """Something temporary. The client has already retried by the time you see this."""

    retry_after: float | None = None


class ThrottledError(RetryableError):
    """The app has used up its rate limit on this shop. ``retry_after`` is how many seconds to wait, if known."""

    def __init__(self, message: str, *, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class ServerError(RetryableError):
    """Shopify failed or timed out."""


class OutcomeUnknownError(ShopifyClientError):
    """The connection failed after a mutation was sent, so Shopify may or may not have run it.

    Check before sending it again, or pass ``idempotent=True`` when running it twice does no harm.
    """


class BulkLimitError(ShopifyClientError):
    """The app is already running as many bulk operations of this type on the shop as Shopify allows.

    ``running_bulk_operations`` lists them.
    """


class BulkOperationError(ShopifyClientError):
    """A bulk operation failed, was canceled or ran out of time. ``operation`` is its last known state."""

    def __init__(self, message: str, *, operation: "BulkOperation | None" = None) -> None:
        super().__init__(message)
        self.operation = operation


class InvalidRequestError(ShopifyClientError):
    """A request or a token that claims to come from Shopify doesn't check out."""
