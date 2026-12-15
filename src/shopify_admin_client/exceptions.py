from typing import Any


class ShopifyClientError(Exception):
    """Base for all shopify-client custom exceptions."""


class QueryError(ShopifyClientError):
    """Shopify rejected the query, or returned errors instead of data."""


class UserError(QueryError, ValueError):
    """A mutation returned ``userErrors``: the input was understood but refused."""


class BulkOperationError(ShopifyClientError, ValueError):
    """A bulk operation failed, vanished, or didn't finish in time."""


class RetriableException(ShopifyClientError):
    pass


class BulkQueryInProgress(ShopifyClientError):
    pass


class BulkMutationInProgress(BulkQueryInProgress):
    pass


class ThrottledException(RetriableException):
    pass


class ShopUnavailableException(ShopifyClientError):
    pass


class InternalServerErrorException(RetriableException):
    pass


class TokenExpiredException(ShopifyClientError):
    pass


class TokenGrantRejected(TokenExpiredException):
    """Shopify's token endpoint refused the grant, so the store has to authorize the app again."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        error_code: str | None = None,
        error_description: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code
        self.error_description = error_description


class ForbiddenException(ShopifyClientError):
    pass


class MissingScopeError(ShopifyClientError):
    """Raised when the store's OAuth token lacks a scope required by the call.

    For example, `run_shopifyql` requires `read_reports`; if the store has an
    older token, Shopify returns an ACCESS_DENIED extension code and we raise
    this so callers can prompt the merchant to reconnect with the new scope.
    """

    def __init__(self, required_scope: str, message: str | None = None) -> None:
        self.required_scope = required_scope
        super().__init__(message or f"Missing required Shopify scope: {required_scope}")


class ShopifyQLUnavailableError(ShopifyClientError):
    """Raised when Shopify denies a ShopifyQL call for an app-level reason the
    merchant cannot fix (e.g. the app is not approved for Level 2 protected
    customer data access).

    This is distinct from ``MissingScopeError``: prompting the merchant to
    reinstall does nothing here — approval is granted via Shopify Partners.
    """

    def __init__(self, message: str) -> None:
        super().__init__(message)


class ShopifyTimeoutException(RetriableException):
    pass


class InvalidRequest(ShopifyClientError):
    """
    Exception raised for invalid requests (e.g. OAuth param validation).
    """

    pass


class MetafieldUserError(UserError):
    """Raised when a ``metafieldsSet`` mutation returns userErrors."""


class ReorderOutcomeUnknownError(ShopifyClientError):
    """Shopify may have accepted the reorder before the failure. Its moves are positional,
    so resubmitting them while the first Job may still run can corrupt the order."""


class CollectionReorderUserError(UserError):
    """
    Exception raised for Shopify collectionReorderProducts user errors.
    """

    def __init__(self, code: str | None, user_errors: list[dict[str, Any]]) -> None:
        self.code = code
        self.user_errors = user_errors
        super().__init__(f"collectionReorderProducts user error: code={code}, errors={user_errors}")
