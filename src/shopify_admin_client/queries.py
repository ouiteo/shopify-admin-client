"""The queries the client sends, one function for each, named after Shopify's own field.

Each call returns a new ``Operation``. Add to one with ``with_fields``.
"""

from collections.abc import Iterable

from graphql_query import Argument, Field, InlineFragment, Operation, Query, Variable

from .building import FieldsT, FieldT, edges
from .types import ShopifyEntityCounts

ERRORS = Field(name="userErrors", fields=["field", "message"])
ERRORS_WITH_CODE = Field(name="userErrors", fields=["field", "message", "code"])
PAGE_INFO = Field(name="pageInfo", fields=["hasNextPage", "endCursor"])
JOB = Field(name="job", fields=["id", "done"])


def _operation(
    type_: str,
    root: str,
    fields: FieldsT,
    variables: dict[str, str] | None = None,
    arguments: Iterable[Argument] | None = None,
) -> Operation:
    """An operation with one root field, which is passed every variable unless ``arguments`` says otherwise."""
    variables = variables or {}
    if arguments is None:
        arguments = [Argument(name=name, value=f"${name}") for name in variables]
    return Operation(
        type=type_,
        name=root,
        variables=[Variable(name=name, type=kind) for name, kind in variables.items()],
        queries=[Query(name=root, arguments=list(arguments), fields=list(fields))],
    )


def _mutation(root: str, variables: dict[str, str], *fields: FieldT, errors: Field = ERRORS) -> Operation:
    return _operation("mutation", root, [*fields, errors], variables)


###########
# Reading #
###########
def page(entity: str, fields: FieldsT, *, search: bool, sort_key: str | None = None, page_size: int = 250) -> Operation:
    """A page of a top-level connection such as ``products``. ``search`` declares ``$query``, which not all take."""
    variables = {"cursor": "String", **({"query": "String"} if search else {})}
    arguments = [Argument(name="first", value=page_size), Argument(name="after", value="$cursor")]
    if search:
        arguments.append(Argument(name="query", value="$query"))
    if sort_key:
        arguments.append(Argument(name="sortKey", value=sort_key))
    return _operation("query", entity, [Field(name="nodes", fields=list(fields)), PAGE_INFO], variables, arguments)


_COUNTS_WITHOUT_LIMIT = {ShopifyEntityCounts.eventsCount, ShopifyEntityCounts.pendingOrdersCount}


def count(entity: ShopifyEntityCounts, *, search: bool = False) -> Operation:
    """Shopify stops counting at 10,000 unless told otherwise, so the limit is lifted where there is one."""
    arguments = [] if entity in _COUNTS_WITHOUT_LIMIT else [Argument(name="limit", value="null")]
    if search:
        arguments.append(Argument(name="query", value="$query"))
    return _operation("query", entity, ["count"], {"query": "String"} if search else {}, arguments)


def shop() -> Operation:
    plan = Field(name="plan", fields=["publicDisplayName", "partnerDevelopment", "shopifyPlus"])
    fields: list[FieldT] = [
        "id",
        "name",
        "email",
        "myshopifyDomain",
        "currencyCode",
        "ianaTimezone",
        "shopOwnerName",
        plan,
    ]
    return _operation("query", "shop", fields)


def access_scopes() -> Operation:
    return _operation("query", "appInstallation", [Field(name="accessScopes", fields=["handle"])])


###################
# Bulk operations #
###################
BULK_OPERATION: list[FieldT] = [
    "id",
    "type",
    "status",
    "errorCode",
    "objectCount",
    "url",
    "partialDataUrl",
    "completedAt",
]


def bulk(entity: str, fields: FieldsT, *, query: str = "") -> Operation:
    """A read of a whole top-level connection, to run as a bulk operation."""
    connection = edges(entity, fields, query=query or None)
    return Operation(queries=[Query(name=entity, arguments=connection.arguments, fields=connection.fields)])


def bulk_operation() -> Operation:
    return _operation("query", "node", [InlineFragment(type="BulkOperation", fields=BULK_OPERATION)], {"id": "ID!"})


def bulk_operations() -> Operation:
    arguments = [Argument(name="first", value=250), Argument(name="query", value="$query")]
    return _operation(
        "query", "bulkOperations", [Field(name="nodes", fields=BULK_OPERATION)], {"query": "String!"}, arguments
    )


def bulk_operation_run_query() -> Operation:
    return _mutation(
        "bulkOperationRunQuery",
        {"query": "String!", "groupObjects": "Boolean!"},
        Field(name="bulkOperation", fields=BULK_OPERATION),
        errors=ERRORS_WITH_CODE,
    )


def bulk_operation_run_mutation() -> Operation:
    return _mutation(
        "bulkOperationRunMutation",
        {"mutation": "String!", "stagedUploadPath": "String!"},
        Field(name="bulkOperation", fields=BULK_OPERATION),
        errors=ERRORS_WITH_CODE,
    )


def bulk_operation_cancel() -> Operation:
    return _mutation("bulkOperationCancel", {"id": "ID!"}, Field(name="bulkOperation", fields=BULK_OPERATION))


def staged_uploads_create() -> Operation:
    parameters = Field(name="parameters", fields=["name", "value"])
    return _mutation(
        "stagedUploadsCreate",
        {"input": "[StagedUploadInput!]!"},
        Field(name="stagedTargets", fields=["url", "resourceUrl", parameters]),
    )


############
# Webhooks #
############
def webhook_subscription_create() -> Operation:
    return _mutation(
        "webhookSubscriptionCreate",
        {"topic": "WebhookSubscriptionTopic!", "webhookSubscription": "WebhookSubscriptionInput!"},
        Field(name="webhookSubscription", fields=["id", "topic", "uri"]),
    )


def webhook_subscription_delete() -> Operation:
    return _mutation("webhookSubscriptionDelete", {"id": "ID!"}, "deletedWebhookSubscriptionId")


##############################
# Metafields and metaobjects #
##############################
METAFIELD_DEFINITION: list[FieldT] = [
    "id",
    "name",
    "namespace",
    "ownerType",
    "key",
    Field(name="type", fields=["name"]),
    Field(name="capabilities", fields=[Field(name="adminFilterable", fields=["enabled", "eligible"])]),
]


def metafield_definitions(*, namespace: bool = False, key: bool = False) -> Operation:
    """``namespace`` and ``key`` declare those variables, to filter by."""
    filters = {"ownerType": "MetafieldOwnerType!"}
    filters |= {"namespace": "String"} if namespace else {}
    filters |= {"key": "String"} if key else {}
    return _operation(
        "query",
        "metafieldDefinitions",
        [Field(name="nodes", fields=METAFIELD_DEFINITION), PAGE_INFO],
        {**filters, "cursor": "String"},
        [
            Argument(name="first", value=250),
            Argument(name="after", value="$cursor"),
            *(Argument(name=name, value=f"${name}") for name in filters),
        ],
    )


def metafield_definition_create() -> Operation:
    return _mutation(
        "metafieldDefinitionCreate",
        {"definition": "MetafieldDefinitionInput!"},
        Field(name="createdDefinition", fields=METAFIELD_DEFINITION),
        errors=ERRORS_WITH_CODE,
    )


def metafield_definition_delete() -> Operation:
    return _mutation(
        "metafieldDefinitionDelete",
        {"id": "ID!", "deleteAllAssociatedMetafields": "Boolean!"},
        "deletedDefinitionId",
        errors=ERRORS_WITH_CODE,
    )


def metafields_set() -> Operation:
    return _mutation(
        "metafieldsSet",
        {"metafields": "[MetafieldsSetInput!]!"},
        Field(name="metafields", fields=["namespace", "key", "value", "type", "compareDigest"]),
        errors=ERRORS_WITH_CODE,
    )


def metafields_delete() -> Operation:
    return _mutation(
        "metafieldsDelete",
        {"metafields": "[MetafieldIdentifierInput!]!"},
        Field(name="deletedMetafields", fields=["ownerId", "namespace", "key"]),
    )


def metaobjects() -> Operation:
    arguments = [
        Argument(name="type", value="$type"),
        Argument(name="first", value=250),
        Argument(name="after", value="$cursor"),
    ]
    nodes = Field(name="nodes", fields=["id", "handle", Field(name="fields", fields=["key", "value"])])
    return _operation("query", "metaobjects", [nodes, PAGE_INFO], {"type": "String!", "cursor": "String"}, arguments)


def metaobject_create() -> Operation:
    return _mutation(
        "metaobjectCreate",
        {"metaobject": "MetaobjectCreateInput!"},
        Field(name="metaobject", fields=["id", "handle"]),
        errors=ERRORS_WITH_CODE,
    )


def metaobject_update() -> Operation:
    return _mutation(
        "metaobjectUpdate",
        {"id": "ID!", "metaobject": "MetaobjectUpdateInput!"},
        Field(name="metaobject", fields=["id", "handle"]),
        errors=ERRORS_WITH_CODE,
    )


def metaobject_delete() -> Operation:
    return _mutation("metaobjectDelete", {"id": "ID!"}, "deletedId", errors=ERRORS_WITH_CODE)


###################################
# Products, inventory, publishing #
###################################
def tags_add() -> Operation:
    return _mutation("tagsAdd", {"id": "ID!", "tags": "[String!]!"}, Field(name="node", fields=["id"]))


def tags_remove() -> Operation:
    return _mutation("tagsRemove", {"id": "ID!", "tags": "[String!]!"}, Field(name="node", fields=["id"]))


def product_update() -> Operation:
    return _mutation(
        "productUpdate", {"product": "ProductUpdateInput!"}, Field(name="product", fields=["id", "status"])
    )


def product_variants_bulk_update() -> Operation:
    return _mutation(
        "productVariantsBulkUpdate",
        {"productId": "ID!", "variants": "[ProductVariantsBulkInput!]!", "allowPartialUpdates": "Boolean"},
        Field(name="productVariants", fields=["id", "price", "compareAtPrice"]),
        errors=ERRORS_WITH_CODE,
    )


def product_variants_bulk_reorder() -> Operation:
    return _mutation(
        "productVariantsBulkReorder",
        {"productId": "ID!", "positions": "[ProductVariantPositionInput!]!"},
        Field(name="product", fields=["id"]),
        errors=ERRORS_WITH_CODE,
    )


def inventory_item_update() -> Operation:
    """For fields that belong to the inventory item and not its variant, such as ``cost`` and ``tracked``."""
    return _mutation(
        "inventoryItemUpdate",
        {"id": "ID!", "input": "InventoryItemInput!"},
        Field(name="inventoryItem", fields=["id", "tracked", Field(name="unitCost", fields=["amount"])]),
    )


_PUBLISHABLE = Field(name="publishable", fields=[Field(name="resourcePublicationsCount", fields=["count"])])


def publishable_publish() -> Operation:
    return _mutation("publishablePublish", {"id": "ID!", "input": "[PublicationInput!]!"}, _PUBLISHABLE)


def publishable_unpublish() -> Operation:
    return _mutation("publishableUnpublish", {"id": "ID!", "input": "[PublicationInput!]!"}, _PUBLISHABLE)


###########
# Billing #
###########
def app_subscription_create() -> Operation:
    return _mutation(
        "appSubscriptionCreate",
        {
            "name": "String!",
            "lineItems": "[AppSubscriptionLineItemInput!]!",
            "returnUrl": "URL!",
            "trialDays": "Int!",
            "test": "Boolean!",
        },
        Field(name="appSubscription", fields=["id"]),
        "confirmationUrl",
    )


def app_subscription_cancel() -> Operation:
    return _mutation("appSubscriptionCancel", {"id": "ID!"}, Field(name="appSubscription", fields=["id", "status"]))


def app_subscription() -> Operation:
    subscription = InlineFragment(type="AppSubscription", fields=["id", "status"])
    return _operation("query", "node", [subscription], {"id": "ID!"})


def active_subscriptions() -> Operation:
    money: list[FieldT] = ["amount", "currencyCode"]
    discount = Field(
        name="discount", fields=["remainingDurationInIntervals", Field(name="priceAfterDiscount", fields=money)]
    )
    recurring = InlineFragment(
        type="AppRecurringPricing", fields=[Field(name="price", fields=money), "interval", discount]
    )
    plan = Field(name="plan", fields=[Field(name="pricingDetails", fields=[recurring])])
    line_items = Field(name="lineItems", fields=["id", plan])
    subscriptions = Field(name="activeSubscriptions", fields=["id", "status", "name", "test", line_items])
    return _operation("query", "appInstallation", [subscriptions])


#################
# URL redirects #
#################
def url_redirect_import_create() -> Operation:
    return _mutation("urlRedirectImportCreate", {"url": "URL!"}, Field(name="urlRedirectImport", fields=["id"]))


def url_redirect_import_submit() -> Operation:
    return _mutation("urlRedirectImportSubmit", {"id": "ID!"}, JOB)


###############
# Collections #
###############
COLLECTION: list[FieldT] = ["id", "title", "handle", "sortOrder", "templateSuffix"]
SOURCES = Field(
    name="sources",
    fields=[
        "id",
        InlineFragment(
            type="CollectionConditionsSource",
            fields=[
                "shareable",
                "targetType",
                Field(name="inclusion", fields=[Field(name="conditions", fields=["id"])]),
            ],
        ),
    ],
)


def collection_create() -> Operation:
    return _mutation(
        "collectionCreate", {"collection": "CollectionCreateInput!"}, Field(name="collection", fields=COLLECTION)
    )


def collection_update() -> Operation:
    return _mutation(
        "collectionUpdate", {"collection": "CollectionUpdateInput!"}, Field(name="collection", fields=COLLECTION)
    )


def collection_duplicate() -> Operation:
    return _mutation(
        "collectionDuplicate",
        {"input": "CollectionDuplicateInput!"},
        Field(name="collection", fields=COLLECTION),
        JOB,
        errors=ERRORS_WITH_CODE,
    )


def collection_delete() -> Operation:
    return _mutation("collectionDelete", {"input": "CollectionDeleteInput!"}, "deletedCollectionId")


def collection_reorder_products() -> Operation:
    """Needs 2025-10 or later, for the errors' ``code``."""
    return _mutation("collectionReorderProducts", {"id": "ID!", "moves": "[MoveInput!]!"}, JOB, errors=ERRORS_WITH_CODE)


def collection_sources() -> Operation:
    return _operation("query", "collection", ["id", SOURCES], {"id": "ID!"})


def collection_update_sources() -> Operation:
    """``collectionUpdate`` for changes to what is in a collection."""
    return _mutation(
        "collectionUpdate",
        {"collection": "CollectionUpdateInput!"},
        Field(name="collection", fields=["id", SOURCES]),
        JOB,
    )


def collection_source_selections() -> Operation:
    """The first 250 products picked by hand in a collection source."""
    selections = Field(
        name="selections",
        arguments=[Argument(name="first", value=250)],
        fields=[Field(name="nodes", fields=[Field(name="product", fields=["id"])]), PAGE_INFO],
    )
    source = InlineFragment(type="CollectionConditionsSource", fields=[Field(name="inclusion", fields=[selections])])
    return _operation("query", "node", [source], {"id": "ID!"})


##############
# ShopifyQL  #
##############
def shopifyql() -> Operation:
    columns = Field(name="columns", fields=["name", "dataType", "displayName"])
    table = Field(name="tableData", fields=[columns, "rows"])
    return _operation("query", "shopifyqlQuery", [table, "parseErrors"], {"query": "String!"})
