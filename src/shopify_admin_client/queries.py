import json

from graphql_query import Argument, Field, Fragment, InlineFragment, Operation, Query, Variable

from .types import FieldsT, ShopifyEntityCounts
from .utils import format_query


def get_shop_info_query() -> Operation:
    return Operation(
        type="query",
        name="getShop",
        queries=[
            Query(
                name="shop",
                fields=[
                    Field(name="id"),
                    Field(name="name"),
                    Field(name="ianaTimezone", alias="iana_timezone"),
                    Field(name="shopOwnerName", alias="shop_owner"),
                    Field(name="email"),
                    Field(name="currencyCode", alias="currency"),
                    Field(name="shopAddress", fields=[Field(name="phone")]),
                    Field(
                        name="plan",
                        fields=[
                            Field(name="publicDisplayName"),
                            Field(name="partnerDevelopment"),
                        ],
                    ),
                ],
            )
        ],
    )


###################
# Bulk Operations #
###################
def recent_bulk_operations(limit: int) -> Operation:
    """
    List the app's most recent bulk operations, newest first, filtered by the ``$query`` search string.
    """
    return Operation(
        type="query",
        name="recentBulkOperations",
        variables=[Variable(name="query", type="String!")],
        queries=[
            Query(
                name="bulkOperations",
                arguments=[Argument(name="first", value=limit), Argument(name="query", value="$query")],
                fields=[Field(name="nodes", fields=[Field(name="id"), Field(name="status")])],
            )
        ],
    )


def cancel_bulk_operation() -> Operation:
    """
    Cancel a bulk operation.
    """
    return Operation(
        name="bulkOperationCancel",
        type="mutation",
        queries=[
            Query(
                name="bulkOperationCancel",
                arguments=[Argument(name="id", value="$id")],
                fields=[
                    Field(name="bulkOperation", fields=[Field(name="id"), Field(name="status")]),
                    Field(name="userErrors", fields=[Field(name="field"), Field(name="message")]),
                ],
            )
        ],
        variables=[Variable(name="id", type="ID!")],
    )


def get_bulk_operation_query() -> Operation:
    """
    Get a bulk operation.
    """
    return Operation(
        name="GetBulkOperation",
        type="query",
        queries=[
            Query(
                name="node",
                arguments=[Argument(name="id", value="$id")],
                fields=[
                    InlineFragment(
                        type="BulkOperation",
                        fields=[
                            Field(name="id"),
                            Field(name="status"),
                            Field(name="errorCode"),
                            Field(name="createdAt"),
                            Field(name="completedAt"),
                            Field(name="objectCount"),
                            Field(name="fileSize"),
                            Field(name="url"),
                            Field(name="partialDataUrl"),
                            Field(name="rootObjectCount"),
                            Field(name="query"),
                            Field(name="type"),
                        ],
                    ),
                ],
            )
        ],
        variables=[Variable(name="id", type="ID!")],
    )


def bulk_operation_run_query(sub_query: Query) -> Operation:
    """
    Run a bulk query operation.
    """
    subquery = '"""\n{\n' + sub_query.render() + '\n}\n"""'
    return Operation(
        name="bulkOperationRunQuery",
        type="mutation",
        queries=[
            Query(
                name="bulkOperationRunQuery",
                arguments=[Argument(name="query", value=subquery)],
                fields=[
                    Field(name="bulkOperation", fields=[Field(name="id"), Field(name="status")]),
                    Field(name="userErrors", fields=[Field(name="field"), Field(name="message"), Field(name="code")]),
                ],
            )
        ],
    )


def get_stage_mutation_query() -> Operation:
    return Operation(
        name="stagedUploadsCreate",
        type="mutation",
        variables=[Variable(name="input", type="[StagedUploadInput!]!")],
        queries=[
            Query(
                name="stagedUploadsCreate",
                arguments=[
                    Argument(
                        name="input",
                        value="$input",
                    )
                ],
                fields=[
                    Field(
                        name="userErrors",
                        fields=[Field(name="message"), Field(name="field")],
                    ),
                    Field(
                        name="stagedTargets",
                        fields=[
                            Field(name="url"),
                            Field(name="resourceUrl"),
                            Field(name="parameters", fields=[Field(name="name"), Field(name="value")]),
                        ],
                    ),
                ],
            )
        ],
    )


def get_bulk_mutation_query(query: Operation, staged_upload_path: str) -> Operation:
    subquery = f'"""\n{format_query(query.render())}\n"""'

    return Operation(
        type="mutation",
        name="bulkOperationRunMutation",
        queries=[
            Query(
                name="bulkOperationRunMutation",
                arguments=[
                    Argument(name="mutation", value=subquery),
                    # stagedUploadPath is a String; ensure it is quoted in the rendered GraphQL
                    Argument(name="stagedUploadPath", value=f'"{staged_upload_path}"'),
                ],
                fields=[
                    Field(name="bulkOperation", fields=[Field(name="id"), Field(name="url"), Field(name="status")]),
                    Field(name="userErrors", fields=[Field(name="message"), Field(name="field"), Field(name="code")]),
                ],
            )
        ],
    )


############
# Webhooks #
############
def get_webhook_subscription_create_query() -> Operation:
    return Operation(
        type="mutation",
        name="webhookSubscriptionCreate",
        queries=[
            Query(
                name="webhookSubscriptionCreate",
                arguments=[
                    Argument(name="topic", value="$topic"),
                    Argument(name="webhookSubscription", value="$webhookSubscription"),
                ],
                fields=[
                    Field(name="webhookSubscription", fields=["id", "topic", "uri"]),
                    Field(name="userErrors", fields=["field", "message"]),
                ],
            )
        ],
        variables=[
            Variable(name="topic", type="WebhookSubscriptionTopic!"),
            Variable(name="webhookSubscription", type="WebhookSubscriptionInput!"),
        ],
    )


def get_webhook_subscription_delete_query() -> Operation:
    return Operation(
        type="mutation",
        name="webhookSubscriptionDelete",
        queries=[
            Query(
                name="webhookSubscriptionDelete",
                arguments=[Argument(name="id", value="$id")],
                fields=[
                    Field(name="deletedWebhookSubscriptionId"),
                    Field(
                        name="userErrors",
                        fields=[Field(name="field"), Field(name="message")],
                    ),
                ],
            )
        ],
        variables=[Variable(name="id", type="ID!")],
    )


##############
# Metafields #
##############
_METAFIELD_DEFINITION_FIELDS: FieldsT = [
    "id",
    "name",
    "namespace",
    "ownerType",
    "key",
    Field(name="type", fields=["name"]),
    Field(name="capabilities", fields=[Field(name="adminFilterable", fields=["enabled", "eligible"])]),
]


def get_metafield_definitions_query(namespace: str | None = None, key: str | None = None) -> Operation:
    return Operation(
        type="query",
        name="metafieldDefinitions",
        queries=[
            Query(
                name="metafieldDefinitions",
                arguments=[
                    Argument(name="first", value=250),
                    Argument(name="ownerType", value="$ownerType"),
                    *([Argument(name="namespace", value="$namespace")] if namespace else []),
                    *([Argument(name="key", value="$key")] if key else []),
                    Argument(name="after", value="$cursor"),
                ],
                fields=[
                    Field(name="nodes", fields=_METAFIELD_DEFINITION_FIELDS),
                    Field(name="pageInfo", fields=["hasNextPage", "endCursor"]),
                ],
            )
        ],
        variables=[
            Variable(name="ownerType", type="MetafieldOwnerType!"),
            *([Variable(name="namespace", type="String")] if namespace else []),
            *([Variable(name="key", type="String")] if key else []),
            Variable(name="cursor", type="String"),
        ],
    )


def get_metafield_definition_create_query() -> Operation:
    return Operation(
        type="mutation",
        name="metafieldDefinitionCreateMutation",
        queries=[
            Query(
                name="metafieldDefinitionCreate",
                arguments=[Argument(name="definition", value="$input")],
                fields=[
                    Field(
                        name="userErrors",
                        fields=[
                            Field(name="code"),
                            Field(name="message"),
                            Field(name="field"),
                        ],
                    ),
                    Field(name="createdDefinition", fields=_METAFIELD_DEFINITION_FIELDS),
                ],
            )
        ],
        variables=[Variable(name="input", type="MetafieldDefinitionInput!")],
    )


def get_metafield_definition_delete_query() -> Operation:
    return Operation(
        type="mutation",
        name="deleteMetafieldDefinition",
        queries=[
            Query(
                name="metafieldDefinitionDelete",
                arguments=[
                    Argument(name="id", value="$id"),
                    Argument(name="deleteAllAssociatedMetafields", value="$deleteAllAssociatedMetafields"),
                ],
                fields=[
                    Field(name="deletedDefinitionId"),
                    Field(name="userErrors", fields=[Field(name="field"), Field(name="message"), Field(name="code")]),
                ],
            )
        ],
        variables=[
            Variable(name="id", type="ID!"),
            Variable(name="deleteAllAssociatedMetafields", type="Boolean!"),
        ],
    )


def get_metafield_update_mutation(mutation_name: str = "SetMetafields") -> Operation:
    mutation = Operation(
        type="mutation",
        name=mutation_name,
        queries=[
            Query(
                name="metafieldsSet",
                arguments=[Argument(name="metafields", value="$metafields")],
                fields=[
                    Field(
                        name="metafields",
                        fields=[
                            Field(name="namespace"),
                            Field(name="key"),
                            Field(name="value"),
                            Field(name="type"),
                            Field(name="compareDigest"),
                        ],
                    ),
                    Field(name="userErrors", fields=[Field(name="field"), Field(name="message"), Field(name="code")]),
                ],
            )
        ],
        variables=[Variable(name="metafields", type="[MetafieldsSetInput!]!")],
    )

    return mutation


def get_metafield_delete_mutation(mutation_name: str = "DeleteMetafields") -> Operation:
    return Operation(
        type="mutation",
        name=mutation_name,
        queries=[
            Query(
                name="metafieldsDelete",
                arguments=[Argument(name="metafields", value="$metafields")],
                fields=[
                    Field(
                        name="deletedMetafields",
                        fields=[Field(name="ownerId"), Field(name="namespace"), Field(name="key")],
                    ),
                    Field(name="userErrors", fields=[Field(name="field"), Field(name="message")]),
                ],
            )
        ],
        variables=[Variable(name="metafields", type="[MetafieldIdentifierInput!]!")],
    )


################
# Metaobjects #
################
def metaobject_create_mutation() -> Operation:
    return Operation(
        type="mutation",
        name="metaobjectCreate",
        variables=[Variable(name="metaobject", type="MetaobjectCreateInput!")],
        queries=[
            Query(
                name="metaobjectCreate",
                arguments=[Argument(name="metaobject", value="$metaobject")],
                fields=[
                    Field(
                        name="metaobject",
                        fields=[Field(name="id"), Field(name="handle")],
                    ),
                    Field(name="userErrors", fields=[Field(name="field"), Field(name="message")]),
                ],
            )
        ],
    )


def metaobject_update_mutation() -> Operation:
    return Operation(
        type="mutation",
        name="metaobjectUpdate",
        variables=[
            Variable(name="id", type="ID!"),
            Variable(name="metaobject", type="MetaobjectUpdateInput!"),
        ],
        queries=[
            Query(
                name="metaobjectUpdate",
                arguments=[
                    Argument(name="id", value="$id"),
                    Argument(name="metaobject", value="$metaobject"),
                ],
                fields=[
                    Field(name="metaobject", fields=[Field(name="id")]),
                    Field(name="userErrors", fields=[Field(name="field"), Field(name="message")]),
                ],
            )
        ],
    )


def metaobject_delete_mutation() -> Operation:
    return Operation(
        type="mutation",
        name="metaobjectDelete",
        variables=[Variable(name="id", type="ID!")],
        queries=[
            Query(
                name="metaobjectDelete",
                arguments=[Argument(name="id", value="$id")],
                fields=[
                    Field(name="deletedId"),
                    Field(name="userErrors", fields=[Field(name="field"), Field(name="message")]),
                ],
            )
        ],
    )


def metaobjects_query() -> Operation:
    return Operation(
        type="query",
        name="metaobjects",
        variables=[Variable(name="type", type="String!"), Variable(name="cursor", type="String")],
        queries=[
            Query(
                name="metaobjects",
                arguments=[
                    Argument(name="type", value="$type"),
                    Argument(name="first", value=250),
                    Argument(name="after", value="$cursor"),
                ],
                fields=[
                    Field(name="nodes", fields=["id", "handle", Field(name="fields", fields=["key", "value"])]),
                    Field(name="pageInfo", fields=["hasNextPage", "endCursor"]),
                ],
            )
        ],
    )


########
# Tags #
########


def tags_add_mutation() -> Operation:
    return Operation(
        type="mutation",
        name="tagsAdd",
        queries=[
            Query(
                name="tagsAdd",
                arguments=[Argument(name="id", value="$id"), Argument(name="tags", value="$tags")],
                fields=[
                    Field(name="node", fields=[Field(name="id")]),
                    Field(name="userErrors", fields=[Field(name="field"), Field(name="message")]),
                ],
            )
        ],
        variables=[Variable(name="id", type="ID!"), Variable(name="tags", type="[String!]!")],
    )


def tags_remove_mutation() -> Operation:
    return Operation(
        type="mutation",
        name="tagsRemove",
        queries=[
            Query(
                name="tagsRemove",
                arguments=[Argument(name="id", value="$id"), Argument(name="tags", value="$tags")],
                fields=[
                    Field(name="node", fields=[Field(name="id")]),
                    Field(name="userErrors", fields=[Field(name="field"), Field(name="message")]),
                ],
            )
        ],
        variables=[Variable(name="id", type="ID!"), Variable(name="tags", type="[String!]!")],
    )


#####################
# App Subscriptions #
######################
def create_subscription_query() -> Operation:
    return Operation(
        type="mutation",
        name="appSubscriptionCreate",
        queries=[
            Query(
                name="appSubscriptionCreate",
                arguments=[
                    Argument(name="name", value="$name"),
                    Argument(name="returnUrl", value="$returnUrl"),
                    Argument(name="trialDays", value="$trialDays"),
                    Argument(name="test", value="$test"),
                    Argument(name="lineItems", value="$lineItems"),
                ],
                fields=[
                    Field(
                        name="userErrors",
                        fields=[Field(name="field"), Field(name="message")],
                    ),
                    Field(name="appSubscription", fields=[Field(name="id")]),
                    Field(name="confirmationUrl"),
                ],
            )
        ],
        variables=[
            Variable(name="name", type="String!"),
            Variable(name="lineItems", type="[AppSubscriptionLineItemInput!]!"),
            Variable(name="returnUrl", type="URL!"),
            Variable(name="trialDays", type="Int!"),
            Variable(name="test", type="Boolean!"),
        ],
    )


def cancel_subscription_query() -> Operation:
    return Operation(
        type="mutation",
        name="appSubscriptionCancel",
        queries=[
            Query(
                name="appSubscriptionCancel",
                arguments=[Argument(name="id", value="$id")],
                fields=[
                    Field(
                        name="userErrors",
                        fields=[Field(name="field"), Field(name="message")],
                    ),
                    Field(name="appSubscription", fields=[Field(name="id"), Field(name="status")]),
                ],
            )
        ],
        variables=[Variable(name="id", type="ID!")],
    )


def list_active_subscriptions_query() -> Operation:
    return Operation(
        type="query",
        name="listActiveSubscriptions",
        queries=[
            Query(
                name="appInstallation",
                fields=[
                    Field(
                        name="activeSubscriptions",
                        fields=[
                            Field(name="id"),
                            Field(name="status"),
                            Field(name="name"),
                            Field(name="test"),
                            Field(
                                name="lineItems",
                                fields=[
                                    Field(name="id"),
                                    Field(
                                        name="plan",
                                        fields=[
                                            Field(
                                                name="pricingDetails",
                                                fields=[
                                                    InlineFragment(
                                                        type="AppRecurringPricing",
                                                        fields=[
                                                            Field(
                                                                name="price",
                                                                fields=[
                                                                    Field(name="amount"),
                                                                    Field(name="currencyCode"),
                                                                ],
                                                            ),
                                                            Field(name="interval"),
                                                            Field(
                                                                name="discount",
                                                                fields=[
                                                                    Field(name="remainingDurationInIntervals"),
                                                                    Field(
                                                                        name="priceAfterDiscount",
                                                                        fields=[
                                                                            Field(name="amount"),
                                                                            Field(name="currencyCode"),
                                                                        ],
                                                                    ),
                                                                ],
                                                            ),
                                                        ],
                                                    ),
                                                ],
                                            ),
                                        ],
                                    ),
                                ],
                            ),
                        ],
                    ),
                ],
            )
        ],
    )


def list_access_scopes_query() -> Operation:
    return Operation(
        type="query",
        name="accessScopes",
        queries=[Query(name="appInstallation", fields=[Field(name="accessScopes", fields=[Field(name="handle")])])],
    )


def get_subscription_query() -> Operation:
    return Operation(
        type="query",
        name="checkAppSubscription",
        queries=[
            Query(
                name="node",
                arguments=[Argument(name="id", value="$id")],
                fields=[
                    Field(
                        name="... on AppSubscription",
                        fields=[
                            Field(name="id"),
                            Field(name="status"),
                        ],
                    ),
                ],
            )
        ],
        variables=[Variable(name="id", type="ID!")],
    )


#################
# URL Redirects #
#################
def get_url_redirect_import_mutation() -> Operation:
    """
    Create a URL redirect import.
    """
    return Operation(
        type="mutation",
        name="urlRedirectImportCreate",
        variables=[Variable(name="url", type="URL!")],
        queries=[
            Query(
                name="urlRedirectImportCreate",
                arguments=[
                    Argument(
                        name="url",
                        value="$url",
                    )
                ],
                fields=[
                    Field(name="urlRedirectImport", fields=[Field(name="id")]),
                    Field(
                        name="userErrors",
                        fields=[
                            Field(name="message"),
                            Field(name="field"),
                        ],
                    ),
                ],
            )
        ],
    )


def get_url_redirect_import_submit_mutation() -> Operation:
    """
    Submit a URL redirect import.
    """
    return Operation(
        type="mutation",
        name="RedirectImportSubmit",
        variables=[Variable(name="id", type="ID!")],
        queries=[
            Query(
                name="urlRedirectImportSubmit",
                arguments=[Argument(name="id", value="$id")],
                fields=[
                    Field(name="job", fields=[Field(name="id"), Field(name="done")]),
                    Field(
                        name="userErrors",
                        fields=[Field(name="message"), Field(name="field")],
                    ),
                ],
            )
        ],
    )


###########
# General #
###########
def get_paginated_query(
    entity: str, fields: FieldsT, *, search: bool = True, sort_key: str | None = None, page_size: int = 250
) -> Operation:
    """
    Page through a top-level connection such as ``products`` or ``orders``.

    Args:
        entity: The connection's name.
        fields: The fields to read from each node.
        search: Whether to declare ``$query``. Not every connection takes a search.
        sort_key: The connection's ``sortKey``, e.g. "UPDATED_AT".
        page_size: Nodes per page, up to 250. Lower it when nested connections make the query cost too much.
    """
    variables = [Variable(name="cursor", type="String")]
    arguments = [Argument(name="first", value=page_size), Argument(name="after", value="$cursor")]
    if search:
        variables.append(Variable(name="query", type="String"))
        arguments.append(Argument(name="query", value="$query"))
    if sort_key:
        arguments.append(Argument(name="sortKey", value=sort_key))
    page_info = Field(name="pageInfo", fields=["hasNextPage", "endCursor"])
    return Operation(
        type="query",
        name=f"{entity[:1].upper()}{entity[1:]}Paginated",
        variables=variables,
        queries=[Query(name=entity, arguments=arguments, fields=[Field(name="nodes", fields=fields), page_info])],
    )


_COUNTS_WITHOUT_LIMIT = {ShopifyEntityCounts.eventsCount, ShopifyEntityCounts.pendingOrdersCount}


def entity_count_query(entity_name: ShopifyEntityCounts, *, search: bool = False) -> Operation:
    """
    Return a query to count the number of a given entity.

    Shopify stops counting at 10,000 by default, so the limit is lifted where there is one.
    """
    arguments = [] if entity_name in _COUNTS_WITHOUT_LIMIT else [Argument(name="limit", value="null")]
    if search:
        arguments.append(Argument(name="query", value="$query"))
    return Operation(
        type="query",
        name=entity_name,
        queries=[Query(name=entity_name, arguments=arguments, fields=["count"])],
        variables=[Variable(name="query", type="String")] if search else [],
    )


def get_bulk_sub_query(entity: str, fields: FieldsT, query_filter: str = "") -> Query:
    """
    Generic sub-query for bulk operations. Caller provides entity name and fields.
    """
    args: list[Argument] = []
    if query_filter:
        # json.dumps renders a valid GraphQL string literal — escapes embedded quotes/
        # backslashes so a search like metafields.ns.key:"v" doesn't break the bulk query.
        args.append(Argument(name="query", value=json.dumps(query_filter)))
    return Query(
        name=entity,
        arguments=args,
        fields=[
            Field(
                name="edges",
                fields=[Field(name="node", fields=fields)],
            )
        ],
    )


########################
# Collections          #
########################
def delete_collection_query() -> Operation:
    return Operation(
        type="mutation",
        name="collectionDelete",
        variables=[Variable(name="input", type="CollectionDeleteInput!")],
        queries=[
            Query(
                name="collectionDelete",
                arguments=[Argument(name="input", value="$input")],
                fields=[
                    Field(name="deletedCollectionId"),
                    Field(
                        name="userErrors",
                        fields=[
                            Field(name="field"),
                            Field(name="message"),
                        ],
                    ),
                ],
            ),
        ],
    )


def collection_reorder_products_mutation() -> Operation:
    """
    ``collectionReorderProducts`` — ``userErrors`` includes ``code`` as of API 2025-10.
    """
    return Operation(
        type="mutation",
        name="collectionReorderProducts",
        queries=[
            Query(
                name="collectionReorderProducts",
                arguments=[Argument(name="id", value="$id"), Argument(name="moves", value="$moves")],
                fields=[
                    Field(name="job", fields=[Field(name="id")]),
                    Field(
                        name="userErrors",
                        fields=[
                            Field(name="code"),
                            Field(name="field"),
                            Field(name="message"),
                        ],
                    ),
                ],
            )
        ],
        variables=[Variable(name="id", type="ID!"), Variable(name="moves", type="[MoveInput!]!")],
    )


def create_manual_collection_mutation() -> Operation:
    return Operation(
        type="mutation",
        name="collectionCreate",
        variables=[Variable(name="collection", type="CollectionCreateInput!")],
        queries=[
            Query(
                name="collectionCreate",
                arguments=[Argument(name="collection", value="$collection")],
                fields=[
                    Field(
                        name="collection",
                        fields=[
                            Field(name="id"),
                            Field(name="title"),
                        ],
                    ),
                    Field(
                        name="userErrors",
                        fields=[
                            Field(name="field"),
                            Field(name="message"),
                        ],
                    ),
                ],
            ),
        ],
    )


def duplicate_collection_mutation() -> Operation:
    return Operation(
        type="mutation",
        name="collectionDuplicate",
        variables=[Variable(name="input", type="CollectionDuplicateInput!")],
        queries=[
            Query(
                name="collectionDuplicate",
                arguments=[Argument(name="input", value="$input")],
                fields=[
                    Field(
                        name="collection",
                        fields=[
                            Field(name="id"),
                            Field(name="title"),
                        ],
                    ),
                    Field(name="job", fields=[Field(name="id"), Field(name="done")]),
                    Field(
                        name="userErrors",
                        fields=[
                            Field(name="code"),
                            Field(name="field"),
                            Field(name="message"),
                        ],
                    ),
                ],
            ),
        ],
    )


def update_collection_mutation() -> Operation:
    return Operation(
        type="mutation",
        name="collectionUpdate",
        variables=[Variable(name="collection", type="CollectionUpdateInput!")],
        queries=[
            Query(
                name="collectionUpdate",
                arguments=[Argument(name="collection", value="$collection")],
                fields=[
                    Field(
                        name="collection",
                        fields=[
                            Field(name="id"),
                            Field(name="title"),
                            Field(name="handle"),
                            Field(name="sortOrder"),
                            Field(name="templateSuffix"),
                        ],
                    ),
                    Field(
                        name="userErrors",
                        fields=[
                            Field(name="field"),
                            Field(name="message"),
                        ],
                    ),
                ],
            ),
        ],
    )


_COLLECTION_SOURCES = Field(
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


def collection_sources_query() -> Operation:
    return Operation(
        type="query",
        name="collectionSources",
        variables=[Variable(name="id", type="ID!")],
        queries=[
            Query(
                name="collection",
                arguments=[Argument(name="id", value="$id")],
                fields=["id", _COLLECTION_SOURCES],
            )
        ],
    )


def collection_source_selections_query() -> Operation:
    """The first 250 products picked by hand in a collection source."""
    selections = Field(
        name="selections",
        arguments=[Argument(name="first", value=250)],
        fields=[
            Field(name="nodes", fields=[Field(name="product", fields=["id"])]),
            Field(name="pageInfo", fields=["hasNextPage"]),
        ],
    )
    return Operation(
        type="query",
        name="collectionSourceSelections",
        variables=[Variable(name="id", type="ID!")],
        queries=[
            Query(
                name="node",
                arguments=[Argument(name="id", value="$id")],
                fields=[
                    InlineFragment(
                        type="CollectionConditionsSource", fields=[Field(name="inclusion", fields=[selections])]
                    )
                ],
            )
        ],
    )


def collection_update_sources_mutation() -> Operation:
    """``collectionUpdate`` for changes to what is in a collection."""
    return Operation(
        type="mutation",
        name="collectionUpdateSources",
        variables=[Variable(name="collection", type="CollectionUpdateInput!")],
        queries=[
            Query(
                name="collectionUpdate",
                arguments=[Argument(name="collection", value="$collection")],
                fields=[
                    Field(name="collection", fields=["id", _COLLECTION_SOURCES]),
                    Field(name="job", fields=["id"]),
                    Field(name="userErrors", fields=["field", "message"]),
                ],
            )
        ],
    )


def inventory_item_update_mutation() -> Operation:
    """``inventoryItemUpdate`` shaped for ``bulkOperationRunMutation``.

    Used for InventoryItem fields like ``cost``, ``tracked``, ``sku``,
    ``countryCodeOfOrigin`` — fields that don't live on the variant itself.
    """
    return Operation(
        type="mutation",
        name="inventoryItemBulkUpdate",
        queries=[
            Query(
                name="inventoryItemUpdate",
                arguments=[
                    Argument(name="id", value="$id"),
                    Argument(name="input", value="$input"),
                ],
                fields=[
                    Field(
                        name="inventoryItem",
                        fields=[
                            Field(name="id"),
                            Field(name="unitCost", fields=[Field(name="amount")]),
                            Field(name="tracked"),
                        ],
                    ),
                    Field(name="userErrors", fields=[Field(name="field"), Field(name="message")]),
                ],
            )
        ],
        variables=[
            Variable(name="id", type="ID!"),
            Variable(name="input", type="InventoryItemInput!"),
        ],
    )


def product_update_mutation() -> Operation:
    """``productUpdate`` shaped for ``bulkOperationRunMutation``.

    Bulk operations run the mutation once per JSONL row; the variable shape
    must be a single ``$product`` (no aliased per-row variables).
    """
    return Operation(
        type="mutation",
        name="productBulkUpdate",
        queries=[
            Query(
                name="productUpdate",
                arguments=[Argument(name="product", value="$product")],
                fields=[
                    Field(name="product", fields=[Field(name="id"), Field(name="status")]),
                    Field(name="userErrors", fields=[Field(name="field"), Field(name="message")]),
                ],
            )
        ],
        variables=[Variable(name="product", type="ProductUpdateInput!")],
    )


def _publishable_publication_mutation(name: str) -> Operation:
    """Build a ``publishablePublish``/``publishableUnpublish`` operation.

    The two mutations differ only in name; share the shape. Each JSONL row
    carries an ``id`` (publishable GID) and an ``input`` list of
    ``PublicationInput`` entries — ``[{"publicationId": "..."}]``. Because the
    mutation takes two top-level variables, rows are passed unwrapped
    (``key=None``) rather than under a single ``input`` key.
    """
    return Operation(
        type="mutation",
        name=name,
        queries=[
            Query(
                name=name,
                arguments=[Argument(name="id", value="$id"), Argument(name="input", value="$input")],
                fields=[
                    Field(
                        name="publishable",
                        fields=[Field(name="resourcePublicationsCount", fields=[Field(name="count")])],
                    ),
                    Field(name="userErrors", fields=[Field(name="field"), Field(name="message")]),
                ],
            )
        ],
        variables=[Variable(name="id", type="ID!"), Variable(name="input", type="[PublicationInput!]!")],
    )


def publishable_publish_mutation() -> Operation:
    """``publishablePublish`` shaped for ``bulkOperationRunMutation``."""
    return _publishable_publication_mutation("publishablePublish")


def publishable_unpublish_mutation() -> Operation:
    """``publishableUnpublish`` shaped for ``bulkOperationRunMutation``."""
    return _publishable_publication_mutation("publishableUnpublish")


######################
# Variant Price Edit #
######################
def product_variants_bulk_update_mutation() -> Operation:
    """``productVariantsBulkUpdate`` — update price/compareAtPrice for a batch of variants.

    ``allowPartialUpdates`` is a nullable variable defaulting to Shopify's ``false`` when a JSONL row
    omits it, so a caller that never sets it keeps the all-or-nothing-per-product behaviour. Passing
    ``true`` lets a product's valid variants update even when a sibling is gone (e.g. deleted mid-flight),
    instead of the whole product's mutation rejecting.
    """
    return Operation(
        type="mutation",
        name="productVariantsBulkUpdate",
        queries=[
            Query(
                name="productVariantsBulkUpdate",
                arguments=[
                    Argument(name="productId", value="$productId"),
                    Argument(name="variants", value="$variants"),
                    Argument(name="allowPartialUpdates", value="$allowPartialUpdates"),
                ],
                fields=[
                    Field(
                        name="productVariants",
                        fields=[
                            Field(name="id"),
                            Field(name="price"),
                            Field(name="compareAtPrice"),
                        ],
                    ),
                    Field(
                        name="userErrors",
                        fields=[
                            Field(name="code"),
                            Field(name="field"),
                            Field(name="message"),
                        ],
                    ),
                ],
            )
        ],
        variables=[
            Variable(name="productId", type="ID!"),
            Variable(name="variants", type="[ProductVariantsBulkInput!]!"),
            Variable(name="allowPartialUpdates", type="Boolean"),
        ],
    )


def product_variants_bulk_reorder_mutation() -> Operation:
    """``productVariantsBulkReorder`` — reorder a product's variants natively.

    ``positions`` lists every variant in its final order, each a ``ProductVariantPositionInput`` of
    ``{id, position}``. See ``ShopifyClient.reorder_product_variants``.
    """
    return Operation(
        type="mutation",
        name="productVariantsBulkReorder",
        queries=[
            Query(
                name="productVariantsBulkReorder",
                arguments=[
                    Argument(name="productId", value="$productId"),
                    Argument(name="positions", value="$positions"),
                ],
                fields=[
                    Field(name="product", fields=[Field(name="id")]),
                    Field(
                        name="userErrors",
                        fields=[
                            Field(name="code"),
                            Field(name="field"),
                            Field(name="message"),
                        ],
                    ),
                ],
            )
        ],
        variables=[
            Variable(name="productId", type="ID!"),
            Variable(name="positions", type="[ProductVariantPositionInput!]!"),
        ],
    )


################################
# Storefront & publications     #
################################


################################
# Market-scoped fixed prices    #
################################


############################
# Variant live values       #
############################


################################
# Inventory level history       #
################################
_LEVEL_NODE_FIELDS: list[str | Field | InlineFragment | Fragment] = [
    Field(name="updatedAt"),
    Field(name="location", fields=[Field(name="id"), Field(name="name"), Field(name="createdAt")]),
    Field(
        name="quantities",
        arguments=[Argument(name="names", value=['"available"'])],
        fields=[Field(name="name"), Field(name="quantity")],
    ),
]


################################
# Markets                       #
################################


################################
# Managed entity selection      #
################################


################################
# Instant flag                  #
################################


################################
# Bulk operation status         #
################################


################################
# Collection rules              #
################################


_SELECTIONS_INPUT = "[CollectionInclusionProductSelectionInput!]!"


################################
# Sorting preview / search      #
################################


################################
# Visibility push               #
################################


################################
# Filters: realtime bulk & apply#
################################
