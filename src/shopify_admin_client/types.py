from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Literal, NotRequired, TypedDict


class ShopifyWebhookTopic(StrEnum):
    APP_PURCHASES_ONE_TIME_UPDATE = "APP_PURCHASES_ONE_TIME_UPDATE"
    APP_SCOPES_UPDATE = "APP_SCOPES_UPDATE"
    APP_SUBSCRIPTIONS_APPROACHING_CAPPED_AMOUNT = "APP_SUBSCRIPTIONS_APPROACHING_CAPPED_AMOUNT"
    APP_SUBSCRIPTIONS_UPDATE = "APP_SUBSCRIPTIONS_UPDATE"
    APP_UNINSTALLED = "APP_UNINSTALLED"
    AUDIT_EVENTS_ADMIN_API_ACTIVITY = "AUDIT_EVENTS_ADMIN_API_ACTIVITY"
    BULK_OPERATIONS_FINISH = "BULK_OPERATIONS_FINISH"
    CARTS_CREATE = "CARTS_CREATE"
    CARTS_UPDATE = "CARTS_UPDATE"
    CHANNELS_DELETE = "CHANNELS_DELETE"
    CHECKOUTS_CREATE = "CHECKOUTS_CREATE"
    CHECKOUTS_DELETE = "CHECKOUTS_DELETE"
    CHECKOUTS_UPDATE = "CHECKOUTS_UPDATE"
    CHECKOUT_AND_ACCOUNTS_CONFIGURATIONS_UPDATE = "CHECKOUT_AND_ACCOUNTS_CONFIGURATIONS_UPDATE"
    COLLECTIONS_CREATE = "COLLECTIONS_CREATE"
    COLLECTIONS_DELETE = "COLLECTIONS_DELETE"
    COLLECTIONS_UPDATE = "COLLECTIONS_UPDATE"
    COLLECTION_LISTINGS_ADD = "COLLECTION_LISTINGS_ADD"
    COLLECTION_LISTINGS_REMOVE = "COLLECTION_LISTINGS_REMOVE"
    COLLECTION_LISTINGS_UPDATE = "COLLECTION_LISTINGS_UPDATE"
    COLLECTION_PUBLICATIONS_CREATE = "COLLECTION_PUBLICATIONS_CREATE"
    COLLECTION_PUBLICATIONS_DELETE = "COLLECTION_PUBLICATIONS_DELETE"
    COLLECTION_PUBLICATIONS_UPDATE = "COLLECTION_PUBLICATIONS_UPDATE"
    COMPANIES_CREATE = "COMPANIES_CREATE"
    COMPANIES_DELETE = "COMPANIES_DELETE"
    COMPANIES_UPDATE = "COMPANIES_UPDATE"
    COMPANY_CONTACTS_CREATE = "COMPANY_CONTACTS_CREATE"
    COMPANY_CONTACTS_DELETE = "COMPANY_CONTACTS_DELETE"
    COMPANY_CONTACTS_UPDATE = "COMPANY_CONTACTS_UPDATE"
    COMPANY_CONTACT_ROLES_ASSIGN = "COMPANY_CONTACT_ROLES_ASSIGN"
    COMPANY_CONTACT_ROLES_REVOKE = "COMPANY_CONTACT_ROLES_REVOKE"
    COMPANY_LOCATIONS_CREATE = "COMPANY_LOCATIONS_CREATE"
    COMPANY_LOCATIONS_DELETE = "COMPANY_LOCATIONS_DELETE"
    COMPANY_LOCATIONS_UPDATE = "COMPANY_LOCATIONS_UPDATE"
    CUSTOMERS_CREATE = "CUSTOMERS_CREATE"
    CUSTOMERS_DELETE = "CUSTOMERS_DELETE"
    CUSTOMERS_DISABLE = "CUSTOMERS_DISABLE"
    CUSTOMERS_EMAIL_MARKETING_CONSENT_UPDATE = "CUSTOMERS_EMAIL_MARKETING_CONSENT_UPDATE"
    CUSTOMERS_ENABLE = "CUSTOMERS_ENABLE"
    CUSTOMERS_MARKETING_CONSENT_UPDATE = "CUSTOMERS_MARKETING_CONSENT_UPDATE"
    CUSTOMERS_MERGE = "CUSTOMERS_MERGE"
    CUSTOMERS_PURCHASING_SUMMARY = "CUSTOMERS_PURCHASING_SUMMARY"
    CUSTOMERS_UPDATE = "CUSTOMERS_UPDATE"
    CUSTOMERS_WHATS_APP_MARKETING_CONSENT_UPDATE = "CUSTOMERS_WHATS_APP_MARKETING_CONSENT_UPDATE"
    CUSTOMER_ACCOUNT_SETTINGS_UPDATE = "CUSTOMER_ACCOUNT_SETTINGS_UPDATE"
    CUSTOMER_GROUPS_CREATE = "CUSTOMER_GROUPS_CREATE"
    CUSTOMER_GROUPS_DELETE = "CUSTOMER_GROUPS_DELETE"
    CUSTOMER_GROUPS_UPDATE = "CUSTOMER_GROUPS_UPDATE"
    CUSTOMER_JOINED_SEGMENT = "CUSTOMER_JOINED_SEGMENT"
    CUSTOMER_LEFT_SEGMENT = "CUSTOMER_LEFT_SEGMENT"
    CUSTOMER_PAYMENT_METHODS_CREATE = "CUSTOMER_PAYMENT_METHODS_CREATE"
    CUSTOMER_PAYMENT_METHODS_REVOKE = "CUSTOMER_PAYMENT_METHODS_REVOKE"
    CUSTOMER_PAYMENT_METHODS_UPDATE = "CUSTOMER_PAYMENT_METHODS_UPDATE"
    CUSTOMER_TAGS_ADDED = "CUSTOMER_TAGS_ADDED"
    CUSTOMER_TAGS_REMOVED = "CUSTOMER_TAGS_REMOVED"
    DELIVERY_PROMISE_SETTINGS_UPDATE = "DELIVERY_PROMISE_SETTINGS_UPDATE"
    DISCOUNTS_CREATE = "DISCOUNTS_CREATE"
    DISCOUNTS_DELETE = "DISCOUNTS_DELETE"
    DISCOUNTS_REDEEMCODE_ADDED = "DISCOUNTS_REDEEMCODE_ADDED"
    DISCOUNTS_REDEEMCODE_REMOVED = "DISCOUNTS_REDEEMCODE_REMOVED"
    DISCOUNTS_UPDATE = "DISCOUNTS_UPDATE"
    DISPUTES_CREATE = "DISPUTES_CREATE"
    DISPUTES_UPDATE = "DISPUTES_UPDATE"
    DOMAINS_CREATE = "DOMAINS_CREATE"
    DOMAINS_DESTROY = "DOMAINS_DESTROY"
    DOMAINS_UPDATE = "DOMAINS_UPDATE"
    DRAFT_ORDERS_CREATE = "DRAFT_ORDERS_CREATE"
    DRAFT_ORDERS_DELETE = "DRAFT_ORDERS_DELETE"
    DRAFT_ORDERS_UPDATE = "DRAFT_ORDERS_UPDATE"
    FINANCE_APP_STAFF_MEMBER_DELETE = "FINANCE_APP_STAFF_MEMBER_DELETE"
    FINANCE_APP_STAFF_MEMBER_GRANT = "FINANCE_APP_STAFF_MEMBER_GRANT"
    FINANCE_APP_STAFF_MEMBER_REVOKE = "FINANCE_APP_STAFF_MEMBER_REVOKE"
    FINANCE_APP_STAFF_MEMBER_UPDATE = "FINANCE_APP_STAFF_MEMBER_UPDATE"
    FINANCE_KYC_INFORMATION_UPDATE = "FINANCE_KYC_INFORMATION_UPDATE"
    FULFILLMENTS_CREATE = "FULFILLMENTS_CREATE"
    FULFILLMENTS_UPDATE = "FULFILLMENTS_UPDATE"
    FULFILLMENT_EVENTS_CREATE = "FULFILLMENT_EVENTS_CREATE"
    FULFILLMENT_EVENTS_DELETE = "FULFILLMENT_EVENTS_DELETE"
    FULFILLMENT_HOLDS_ADDED = "FULFILLMENT_HOLDS_ADDED"
    FULFILLMENT_HOLDS_RELEASED = "FULFILLMENT_HOLDS_RELEASED"
    FULFILLMENT_ORDERS_CANCELLATION_REQUEST_ACCEPTED = "FULFILLMENT_ORDERS_CANCELLATION_REQUEST_ACCEPTED"
    FULFILLMENT_ORDERS_CANCELLATION_REQUEST_REJECTED = "FULFILLMENT_ORDERS_CANCELLATION_REQUEST_REJECTED"
    FULFILLMENT_ORDERS_CANCELLATION_REQUEST_SUBMITTED = "FULFILLMENT_ORDERS_CANCELLATION_REQUEST_SUBMITTED"
    FULFILLMENT_ORDERS_CANCELLED = "FULFILLMENT_ORDERS_CANCELLED"
    FULFILLMENT_ORDERS_FULFILLMENT_REQUEST_ACCEPTED = "FULFILLMENT_ORDERS_FULFILLMENT_REQUEST_ACCEPTED"
    FULFILLMENT_ORDERS_FULFILLMENT_REQUEST_REJECTED = "FULFILLMENT_ORDERS_FULFILLMENT_REQUEST_REJECTED"
    FULFILLMENT_ORDERS_FULFILLMENT_REQUEST_SUBMITTED = "FULFILLMENT_ORDERS_FULFILLMENT_REQUEST_SUBMITTED"
    FULFILLMENT_ORDERS_FULFILLMENT_SERVICE_FAILED_TO_COMPLETE = (
        "FULFILLMENT_ORDERS_FULFILLMENT_SERVICE_FAILED_TO_COMPLETE"
    )
    FULFILLMENT_ORDERS_HOLD_RELEASED = "FULFILLMENT_ORDERS_HOLD_RELEASED"
    FULFILLMENT_ORDERS_LINE_ITEMS_PREPARED_FOR_LOCAL_DELIVERY = (
        "FULFILLMENT_ORDERS_LINE_ITEMS_PREPARED_FOR_LOCAL_DELIVERY"
    )
    FULFILLMENT_ORDERS_LINE_ITEMS_PREPARED_FOR_PICKUP = "FULFILLMENT_ORDERS_LINE_ITEMS_PREPARED_FOR_PICKUP"
    FULFILLMENT_ORDERS_MANUALLY_REPORTED_PROGRESS_STOPPED = "FULFILLMENT_ORDERS_MANUALLY_REPORTED_PROGRESS_STOPPED"
    FULFILLMENT_ORDERS_MERGED = "FULFILLMENT_ORDERS_MERGED"
    FULFILLMENT_ORDERS_MOVED = "FULFILLMENT_ORDERS_MOVED"
    FULFILLMENT_ORDERS_ORDER_ROUTING_COMPLETE = "FULFILLMENT_ORDERS_ORDER_ROUTING_COMPLETE"
    FULFILLMENT_ORDERS_PLACED_ON_HOLD = "FULFILLMENT_ORDERS_PLACED_ON_HOLD"
    FULFILLMENT_ORDERS_PROGRESS_REPORTED = "FULFILLMENT_ORDERS_PROGRESS_REPORTED"
    FULFILLMENT_ORDERS_RESCHEDULED = "FULFILLMENT_ORDERS_RESCHEDULED"
    FULFILLMENT_ORDERS_SCHEDULED_FULFILLMENT_ORDER_READY = "FULFILLMENT_ORDERS_SCHEDULED_FULFILLMENT_ORDER_READY"
    FULFILLMENT_ORDERS_SPLIT = "FULFILLMENT_ORDERS_SPLIT"
    INVENTORY_ITEMS_CREATE = "INVENTORY_ITEMS_CREATE"
    INVENTORY_ITEMS_DELETE = "INVENTORY_ITEMS_DELETE"
    INVENTORY_ITEMS_UPDATE = "INVENTORY_ITEMS_UPDATE"
    INVENTORY_LEVELS_CONNECT = "INVENTORY_LEVELS_CONNECT"
    INVENTORY_LEVELS_DISCONNECT = "INVENTORY_LEVELS_DISCONNECT"
    INVENTORY_LEVELS_UPDATE = "INVENTORY_LEVELS_UPDATE"
    INVENTORY_SHIPMENTS_ADD_ITEMS = "INVENTORY_SHIPMENTS_ADD_ITEMS"
    INVENTORY_SHIPMENTS_CREATE = "INVENTORY_SHIPMENTS_CREATE"
    INVENTORY_SHIPMENTS_DELETE = "INVENTORY_SHIPMENTS_DELETE"
    INVENTORY_SHIPMENTS_MARK_IN_TRANSIT = "INVENTORY_SHIPMENTS_MARK_IN_TRANSIT"
    INVENTORY_SHIPMENTS_RECEIVE_ITEMS = "INVENTORY_SHIPMENTS_RECEIVE_ITEMS"
    INVENTORY_SHIPMENTS_REMOVE_ITEMS = "INVENTORY_SHIPMENTS_REMOVE_ITEMS"
    INVENTORY_SHIPMENTS_UPDATE_ITEM_QUANTITIES = "INVENTORY_SHIPMENTS_UPDATE_ITEM_QUANTITIES"
    INVENTORY_SHIPMENTS_UPDATE_TRACKING = "INVENTORY_SHIPMENTS_UPDATE_TRACKING"
    INVENTORY_TRANSFERS_ADD_ITEMS = "INVENTORY_TRANSFERS_ADD_ITEMS"
    INVENTORY_TRANSFERS_CANCEL = "INVENTORY_TRANSFERS_CANCEL"
    INVENTORY_TRANSFERS_COMPLETE = "INVENTORY_TRANSFERS_COMPLETE"
    INVENTORY_TRANSFERS_READY_TO_SHIP = "INVENTORY_TRANSFERS_READY_TO_SHIP"
    INVENTORY_TRANSFERS_REMOVE_ITEMS = "INVENTORY_TRANSFERS_REMOVE_ITEMS"
    INVENTORY_TRANSFERS_UPDATED = "INVENTORY_TRANSFERS_UPDATED"
    INVENTORY_TRANSFERS_UPDATE_ITEM_QUANTITIES = "INVENTORY_TRANSFERS_UPDATE_ITEM_QUANTITIES"
    LOCALES_CREATE = "LOCALES_CREATE"
    LOCALES_DESTROY = "LOCALES_DESTROY"
    LOCALES_UPDATE = "LOCALES_UPDATE"
    LOCATIONS_ACTIVATE = "LOCATIONS_ACTIVATE"
    LOCATIONS_CREATE = "LOCATIONS_CREATE"
    LOCATIONS_DEACTIVATE = "LOCATIONS_DEACTIVATE"
    LOCATIONS_DELETE = "LOCATIONS_DELETE"
    LOCATIONS_UPDATE = "LOCATIONS_UPDATE"
    MACHINE_TRANSLATION_BATCH_COMPLETED = "MACHINE_TRANSLATION_BATCH_COMPLETED"
    MARKETS_BACKUP_REGION_UPDATE = "MARKETS_BACKUP_REGION_UPDATE"
    MARKETS_CREATE = "MARKETS_CREATE"
    MARKETS_DELETE = "MARKETS_DELETE"
    MARKETS_UPDATE = "MARKETS_UPDATE"
    METAFIELD_DEFINITIONS_CREATE = "METAFIELD_DEFINITIONS_CREATE"
    METAFIELD_DEFINITIONS_DELETE = "METAFIELD_DEFINITIONS_DELETE"
    METAFIELD_DEFINITIONS_UPDATE = "METAFIELD_DEFINITIONS_UPDATE"
    METAOBJECTS_CREATE = "METAOBJECTS_CREATE"
    METAOBJECTS_DELETE = "METAOBJECTS_DELETE"
    METAOBJECTS_UPDATE = "METAOBJECTS_UPDATE"
    ORDERS_CANCELLED = "ORDERS_CANCELLED"
    ORDERS_CREATE = "ORDERS_CREATE"
    ORDERS_DELETE = "ORDERS_DELETE"
    ORDERS_EDITED = "ORDERS_EDITED"
    ORDERS_FULFILLED = "ORDERS_FULFILLED"
    ORDERS_LINK_REQUESTED = "ORDERS_LINK_REQUESTED"
    ORDERS_PAID = "ORDERS_PAID"
    ORDERS_PARTIALLY_FULFILLED = "ORDERS_PARTIALLY_FULFILLED"
    ORDERS_RISK_ASSESSMENT_CHANGED = "ORDERS_RISK_ASSESSMENT_CHANGED"
    ORDERS_SHOPIFY_PROTECT_ELIGIBILITY_CHANGED = "ORDERS_SHOPIFY_PROTECT_ELIGIBILITY_CHANGED"
    ORDERS_UPDATED = "ORDERS_UPDATED"
    ORDER_TRANSACTIONS_CREATE = "ORDER_TRANSACTIONS_CREATE"
    PAYMENT_SCHEDULES_DUE = "PAYMENT_SCHEDULES_DUE"
    PAYMENT_TERMS_CREATE = "PAYMENT_TERMS_CREATE"
    PAYMENT_TERMS_DELETE = "PAYMENT_TERMS_DELETE"
    PAYMENT_TERMS_UPDATE = "PAYMENT_TERMS_UPDATE"
    PRODUCTS_CREATE = "PRODUCTS_CREATE"
    PRODUCTS_DELETE = "PRODUCTS_DELETE"
    PRODUCTS_UPDATE = "PRODUCTS_UPDATE"
    PRODUCT_FEEDS_CREATE = "PRODUCT_FEEDS_CREATE"
    PRODUCT_FEEDS_FULL_SYNC = "PRODUCT_FEEDS_FULL_SYNC"
    PRODUCT_FEEDS_FULL_SYNC_FINISH = "PRODUCT_FEEDS_FULL_SYNC_FINISH"
    PRODUCT_FEEDS_INCREMENTAL_SYNC = "PRODUCT_FEEDS_INCREMENTAL_SYNC"
    PRODUCT_FEEDS_UPDATE = "PRODUCT_FEEDS_UPDATE"
    PRODUCT_LISTINGS_ADD = "PRODUCT_LISTINGS_ADD"
    PRODUCT_LISTINGS_REMOVE = "PRODUCT_LISTINGS_REMOVE"
    PRODUCT_LISTINGS_UPDATE = "PRODUCT_LISTINGS_UPDATE"
    PRODUCT_PUBLICATIONS_CREATE = "PRODUCT_PUBLICATIONS_CREATE"
    PRODUCT_PUBLICATIONS_DELETE = "PRODUCT_PUBLICATIONS_DELETE"
    PRODUCT_PUBLICATIONS_UPDATE = "PRODUCT_PUBLICATIONS_UPDATE"
    PROFILES_CREATE = "PROFILES_CREATE"
    PROFILES_DELETE = "PROFILES_DELETE"
    PROFILES_UPDATE = "PROFILES_UPDATE"
    PUBLICATIONS_DELETE = "PUBLICATIONS_DELETE"
    REFUNDS_CREATE = "REFUNDS_CREATE"
    REQUESTED_ORDER_EDIT_CREATED = "REQUESTED_ORDER_EDIT_CREATED"
    REQUESTED_ORDER_EDIT_DECLINED = "REQUESTED_ORDER_EDIT_DECLINED"
    REQUESTED_ORDER_EDIT_RESOLVED = "REQUESTED_ORDER_EDIT_RESOLVED"
    RETURNS_APPROVE = "RETURNS_APPROVE"
    RETURNS_CANCEL = "RETURNS_CANCEL"
    RETURNS_CLOSE = "RETURNS_CLOSE"
    RETURNS_DECLINE = "RETURNS_DECLINE"
    RETURNS_PROCESS = "RETURNS_PROCESS"
    RETURNS_REOPEN = "RETURNS_REOPEN"
    RETURNS_REQUEST = "RETURNS_REQUEST"
    RETURNS_UPDATE = "RETURNS_UPDATE"
    REVERSE_DELIVERIES_ATTACH_DELIVERABLE = "REVERSE_DELIVERIES_ATTACH_DELIVERABLE"
    REVERSE_FULFILLMENT_ORDERS_DISPOSE = "REVERSE_FULFILLMENT_ORDERS_DISPOSE"
    ROLLOUTS_CREATE = "ROLLOUTS_CREATE"
    ROLLOUTS_DELETE = "ROLLOUTS_DELETE"
    ROLLOUTS_RESOURCE_CHANGE_ADDED = "ROLLOUTS_RESOURCE_CHANGE_ADDED"
    ROLLOUTS_RESOURCE_CHANGE_REMOVED = "ROLLOUTS_RESOURCE_CHANGE_REMOVED"
    ROLLOUTS_RESOURCE_CHANGE_UPDATED = "ROLLOUTS_RESOURCE_CHANGE_UPDATED"
    ROLLOUTS_UPDATE = "ROLLOUTS_UPDATE"
    SCHEDULED_PRODUCT_LISTINGS_ADD = "SCHEDULED_PRODUCT_LISTINGS_ADD"
    SCHEDULED_PRODUCT_LISTINGS_REMOVE = "SCHEDULED_PRODUCT_LISTINGS_REMOVE"
    SCHEDULED_PRODUCT_LISTINGS_UPDATE = "SCHEDULED_PRODUCT_LISTINGS_UPDATE"
    SEGMENTS_CREATE = "SEGMENTS_CREATE"
    SEGMENTS_DELETE = "SEGMENTS_DELETE"
    SEGMENTS_UPDATE = "SEGMENTS_UPDATE"
    SELLING_PLAN_GROUPS_CREATE = "SELLING_PLAN_GROUPS_CREATE"
    SELLING_PLAN_GROUPS_DELETE = "SELLING_PLAN_GROUPS_DELETE"
    SELLING_PLAN_GROUPS_UPDATE = "SELLING_PLAN_GROUPS_UPDATE"
    SHIPPING_ADDRESSES_CREATE = "SHIPPING_ADDRESSES_CREATE"
    SHIPPING_ADDRESSES_UPDATE = "SHIPPING_ADDRESSES_UPDATE"
    SHOP_UPDATE = "SHOP_UPDATE"
    SUBSCRIPTION_BILLING_ATTEMPTS_CHALLENGED = "SUBSCRIPTION_BILLING_ATTEMPTS_CHALLENGED"
    SUBSCRIPTION_BILLING_ATTEMPTS_FAILURE = "SUBSCRIPTION_BILLING_ATTEMPTS_FAILURE"
    SUBSCRIPTION_BILLING_ATTEMPTS_SUCCESS = "SUBSCRIPTION_BILLING_ATTEMPTS_SUCCESS"
    SUBSCRIPTION_BILLING_CYCLES_SKIP = "SUBSCRIPTION_BILLING_CYCLES_SKIP"
    SUBSCRIPTION_BILLING_CYCLES_UNSKIP = "SUBSCRIPTION_BILLING_CYCLES_UNSKIP"
    SUBSCRIPTION_BILLING_CYCLE_EDITS_CREATE = "SUBSCRIPTION_BILLING_CYCLE_EDITS_CREATE"
    SUBSCRIPTION_BILLING_CYCLE_EDITS_DELETE = "SUBSCRIPTION_BILLING_CYCLE_EDITS_DELETE"
    SUBSCRIPTION_BILLING_CYCLE_EDITS_UPDATE = "SUBSCRIPTION_BILLING_CYCLE_EDITS_UPDATE"
    SUBSCRIPTION_CONTRACTS_ACTIVATE = "SUBSCRIPTION_CONTRACTS_ACTIVATE"
    SUBSCRIPTION_CONTRACTS_CANCEL = "SUBSCRIPTION_CONTRACTS_CANCEL"
    SUBSCRIPTION_CONTRACTS_CREATE = "SUBSCRIPTION_CONTRACTS_CREATE"
    SUBSCRIPTION_CONTRACTS_EXPIRE = "SUBSCRIPTION_CONTRACTS_EXPIRE"
    SUBSCRIPTION_CONTRACTS_FAIL = "SUBSCRIPTION_CONTRACTS_FAIL"
    SUBSCRIPTION_CONTRACTS_PAUSE = "SUBSCRIPTION_CONTRACTS_PAUSE"
    SUBSCRIPTION_CONTRACTS_UPDATE = "SUBSCRIPTION_CONTRACTS_UPDATE"
    SUBSCRIPTION_CONTRACT_CALCULATIONS_FAIL = "SUBSCRIPTION_CONTRACT_CALCULATIONS_FAIL"
    SUBSCRIPTION_CONTRACT_CALCULATIONS_SUCCEED = "SUBSCRIPTION_CONTRACT_CALCULATIONS_SUCCEED"
    TAX_PARTNERS_UPDATE = "TAX_PARTNERS_UPDATE"
    TAX_SERVICES_CREATE = "TAX_SERVICES_CREATE"
    TAX_SERVICES_UPDATE = "TAX_SERVICES_UPDATE"
    TAX_SUMMARIES_CREATE = "TAX_SUMMARIES_CREATE"
    TENDER_TRANSACTIONS_CREATE = "TENDER_TRANSACTIONS_CREATE"
    THEMES_CREATE = "THEMES_CREATE"
    THEMES_DELETE = "THEMES_DELETE"
    THEMES_PUBLISH = "THEMES_PUBLISH"
    THEMES_UPDATE = "THEMES_UPDATE"
    VARIANTS_IN_STOCK = "VARIANTS_IN_STOCK"
    VARIANTS_OUT_OF_STOCK = "VARIANTS_OUT_OF_STOCK"


class ShopifyEntityCounts(StrEnum):
    abandonedCheckoutsCount = "abandonedCheckoutsCount"
    blogsCount = "blogsCount"
    catalogsCount = "catalogsCount"
    collectionsCount = "collectionsCount"
    companiesCount = "companiesCount"
    customersCount = "customersCount"
    discountCodesCount = "discountCodesCount"
    discountNodesCount = "discountNodesCount"
    draftOrdersCount = "draftOrdersCount"
    eventsCount = "eventsCount"
    giftCardsCount = "giftCardsCount"
    locationsCount = "locationsCount"
    ordersCount = "ordersCount"
    pagesCount = "pagesCount"
    pendingOrdersCount = "pendingOrdersCount"
    productsCount = "productsCount"
    productVariantsCount = "productVariantsCount"
    publicationsCount = "publicationsCount"
    segmentsCount = "segmentsCount"
    urlRedirectsCount = "urlRedirectsCount"
    webhookSubscriptionsCount = "webhookSubscriptionsCount"


MetafieldOwnerType = Literal[
    "API_PERMISSION",
    "ARTICLE",
    "BLOG",
    "CARTTRANSFORM",
    "COLLECTION",
    "COMPANY",
    "COMPANY_LOCATION",
    "CUSTOMER",
    "DELIVERY_CUSTOMIZATION",
    "DISCOUNT",
    "DRAFTORDER",
    "FULFILLMENT_CONSTRAINT_RULE",
    "GIFT_CARD_TRANSACTION",
    "LOCATION",
    "MARKET",
    "MEDIA_IMAGE",
    "ORDER",
    "ORDER_ROUTING_LOCATION_RULE",
    "PAGE",
    "PAYMENT_CUSTOMIZATION",
    "PRODUCT",
    "PRODUCTVARIANT",
    "SELLING_PLAN",
    "SHOP",
    "TRANSFER",
    "VALIDATION",
]


UploadResource = Literal[
    "BULK_MUTATION_VARIABLES",
    "COLLECTION_IMAGE",
    "DISPUTE_FILE_UPLOAD",
    "FILE",
    "IMAGE",
    "MODEL_3D",
    "PRODUCT_IMAGE",
    "RETURN_LABEL",
    "SHOP_IMAGE",
    "URL_REDIRECT_IMPORT",
    "VIDEO",
]


@dataclass(frozen=True)
class StagedUpload:
    """A file uploaded for Shopify to read.

    ``resource_url`` is what mutations such as ``fileCreate`` take as ``originalSource``. ``path`` is what
    ``bulkOperationRunMutation`` takes as ``stagedUploadPath``.
    """

    resource_url: str
    path: str


class SubscriptionCreated(TypedDict):
    """Send the merchant to ``confirmationUrl``. The subscription starts once they approve it."""

    id: str
    confirmationUrl: str


class WebhookSubscriptionResult(TypedDict):
    id: str
    topic: str
    uri: str


class MetafieldAdminFilterable(TypedDict, total=False):
    enabled: bool
    eligible: bool


class MetafieldCapabilities(TypedDict, total=False):
    adminFilterable: MetafieldAdminFilterable


class MetafieldDefinitionType(TypedDict):
    name: str


class MetafieldDefinitionResult(TypedDict):
    id: str
    name: str
    namespace: str
    key: str
    ownerType: str
    type: MetafieldDefinitionType
    capabilities: MetafieldCapabilities


class MetafieldResult(TypedDict):
    namespace: str
    key: str
    value: str
    type: str
    compareDigest: str


class DeletedMetafield(TypedDict):
    ownerId: str
    namespace: str
    key: str


class CompareAndSetResult(TypedDict):
    """``metafields`` is null when Shopify refused the write, and ``userErrors`` says why."""

    metafields: list[MetafieldResult] | None
    userErrors: list[dict[str, Any]]


class MetaobjectField(TypedDict):
    key: str
    value: str


class MetaobjectResult(TypedDict):
    id: str
    handle: str
    fields: list[MetaobjectField]


class JobResult(TypedDict, total=False):
    id: str
    done: bool


class ShopifyqlColumn(TypedDict):
    """Column metadata from a ShopifyQL query response."""

    name: str
    dataType: str
    displayName: str


class ShopifyqlResult(TypedDict):
    """Tabular result from ``ShopifyClient.run_shopifyql``.

    ``rows`` is a list of row dicts keyed by column name (e.g. ``{"day": "2026-04-01",
    "total_sales": "123.45"}``). Numeric metrics come back as strings, so convert
    them yourself.
    """

    columns: list[ShopifyqlColumn]
    rows: list[dict[str, Any]]


##########
# Inputs #
##########
# These have the names and fields of Shopify's own input types, and make schema checks that they still do. A field
# is required here when the mutation needs it, which is more often than Shopify's schema says. The few nested
# inputs without a type are left as dicts.
CollectionSortOrder = Literal[
    "ALPHA_ASC",
    "ALPHA_DESC",
    "BEST_SELLING",
    "CREATED",
    "CREATED_DESC",
    "MANUAL",
    "MOST_RELEVANT",
    "PRICE_ASC",
    "PRICE_DESC",
]
ProductStatus = Literal["ACTIVE", "ARCHIVED", "DRAFT", "UNLISTED"]


class SEOInput(TypedDict, total=False):
    title: str | None
    description: str | None


class ImageInput(TypedDict, total=False):
    id: str
    altText: str | None
    src: str


class MetafieldInput(TypedDict, total=False):
    """A metafield set along with the product, variant or collection it belongs to."""

    id: str
    namespace: str
    key: str
    value: str
    type: str


class MetafieldsSetInput(TypedDict):
    """``type`` is needed when the metafield has no definition.

    Leave ``compareDigest`` out to overwrite whatever is there. Set it to the digest you read to write only
    if nothing has changed since, or to None to write only if there is no value yet.
    """

    ownerId: str
    namespace: str
    key: str
    value: str
    type: NotRequired[str]
    compareDigest: NotRequired[str | None]


class MetafieldIdentifierInput(TypedDict):
    ownerId: str
    namespace: str
    key: str


class MetafieldDefinitionValidationInput(TypedDict):
    name: str
    value: str


class MetafieldDefinitionInput(TypedDict):
    name: str
    namespace: NotRequired[str]
    key: str
    type: str
    ownerType: MetafieldOwnerType
    description: NotRequired[str | None]
    pin: NotRequired[bool]
    validations: NotRequired[list[MetafieldDefinitionValidationInput]]
    access: NotRequired[dict[str, Any]]
    capabilities: NotRequired[dict[str, Any]]
    constraints: NotRequired[dict[str, Any]]


class MetaobjectFieldInput(TypedDict):
    key: str
    value: str


class WebhookSubscriptionInput(TypedDict):
    """``uri`` is an HTTPS URL, an EventBridge event source ARN, or ``pubsub://{project}:{topic}``."""

    uri: str
    format: NotRequired[Literal["JSON", "XML"]]
    filter: NotRequired[str]
    includeFields: NotRequired[list[str]]
    metafieldNamespaces: NotRequired[list[str]]
    metafields: NotRequired[list[dict[str, Any]]]
    name: NotRequired[str]


class ProductUpdateInput(TypedDict):
    id: str
    title: NotRequired[str]
    descriptionHtml: NotRequired[str]
    handle: NotRequired[str]
    redirectNewHandle: NotRequired[bool]
    status: NotRequired[ProductStatus]
    vendor: NotRequired[str]
    productType: NotRequired[str]
    category: NotRequired[str | None]
    tags: NotRequired[list[str]]
    seo: NotRequired[SEOInput]
    collectionsToJoin: NotRequired[list[str]]
    collectionsToLeave: NotRequired[list[str]]
    metafields: NotRequired[list[MetafieldInput]]
    deleteConflictingConstrainedMetafields: NotRequired[bool]
    requiresSellingPlan: NotRequired[bool]
    templateSuffix: NotRequired[str | None]
    giftCardTemplateSuffix: NotRequired[str | None]


class WeightInput(TypedDict):
    value: float
    unit: Literal["GRAMS", "KILOGRAMS", "OUNCES", "POUNDS"]


class InventoryItemMeasurementInput(TypedDict, total=False):
    weight: WeightInput
    shippingPackageId: str


class InventoryItemInput(TypedDict, total=False):
    sku: str | None
    cost: str | float | None
    tracked: bool
    requiresShipping: bool
    measurement: InventoryItemMeasurementInput
    countryCodeOfOrigin: str | None
    provinceCodeOfOrigin: str | None
    harmonizedSystemCode: str | None
    countryHarmonizedSystemCodes: list[dict[str, Any]]


class VariantOptionValueInput(TypedDict, total=False):
    id: str
    name: str
    linkedMetafieldValue: str
    optionId: str
    optionName: str


class ProductVariantsBulkInput(TypedDict):
    """A change to one variant. Send prices as text, such as ``"9.99"``, so they aren't rounded."""

    id: str
    price: NotRequired[str | float]
    compareAtPrice: NotRequired[str | float | None]
    barcodes: NotRequired[list[dict[str, Any]]]
    inventoryItem: NotRequired[InventoryItemInput]
    inventoryPolicy: NotRequired[Literal["CONTINUE", "DENY"]]
    inventoryQuantities: NotRequired[list[dict[str, Any]]]
    quantityAdjustments: NotRequired[list[dict[str, Any]]]
    optionValues: NotRequired[list[VariantOptionValueInput]]
    metafields: NotRequired[list[MetafieldInput]]
    mediaId: NotRequired[str | None]
    mediaSrc: NotRequired[list[str]]
    published: NotRequired[bool]
    requiresComponents: NotRequired[bool]
    showUnitPrice: NotRequired[bool | None]
    taxable: NotRequired[bool]
    taxCode: NotRequired[str | None]
    unitPriceMeasurement: NotRequired[dict[str, Any]]


class ProductVariantPositionInput(TypedDict):
    id: str
    position: int


class PublicationInput(TypedDict):
    """``publishDate`` is an ISO 8601 time to publish at, which only the online store takes."""

    publicationId: str
    publishDate: NotRequired[str]


class CollectionCreateInput(TypedDict):
    title: str
    descriptionHtml: NotRequired[str]
    handle: NotRequired[str]
    image: NotRequired[ImageInput]
    metafields: NotRequired[list[MetafieldInput]]
    seo: NotRequired[SEOInput]
    sortOrder: NotRequired[CollectionSortOrder]
    sources: NotRequired[list[dict[str, Any]]]
    templateSuffix: NotRequired[str | None]


class CollectionUpdateInput(TypedDict):
    id: str
    title: NotRequired[str]
    descriptionHtml: NotRequired[str]
    handle: NotRequired[str]
    redirectNewHandle: NotRequired[bool]
    image: NotRequired[ImageInput | None]
    metafields: NotRequired[list[MetafieldInput]]
    seo: NotRequired[SEOInput]
    sortOrder: NotRequired[CollectionSortOrder]
    sourcesToCreate: NotRequired[list[dict[str, Any]]]
    sourcesToUpdate: NotRequired[list[dict[str, Any]]]
    sourcesToDelete: NotRequired[list[str]]
    templateSuffix: NotRequired[str | None]


class MoveInput(TypedDict):
    id: str
    newPosition: str | int


################################
# Rows for bulk mutation calls #
################################
class TagsRow(TypedDict):
    id: str
    tags: list[str]


class ProductVariantsRow(TypedDict):
    productId: str
    variants: list[ProductVariantsBulkInput]


class InventoryItemRow(TypedDict):
    id: str
    input: InventoryItemInput


class PublishableRow(TypedDict):
    """A product or collection, and where to publish it or stop publishing it."""

    id: str
    input: list[PublicationInput]


class RedirectRow(TypedDict):
    source_url: str
    target_url: str
