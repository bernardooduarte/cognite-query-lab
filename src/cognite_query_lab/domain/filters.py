from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Discriminator, Field, JsonValue, Tag

from cognite_query_lab.domain.base import DomainModel
from cognite_query_lab.domain.references import InstanceId, PropertyPath, SourceReference


class ParameterReference(DomainModel):
    parameter: str


FilterValue = Annotated[ParameterReference | JsonValue, Field(union_mode="left_to_right")]
FilterValueList = ParameterReference | list[JsonValue]
RangeValue = ParameterReference | str | int | float


class EqualsSpec(DomainModel):
    property: PropertyPath
    value: FilterValue


class InSpec(DomainModel):
    property: PropertyPath
    values: FilterValueList


class Bounds(DomainModel):
    gt: RangeValue | None = None
    gte: RangeValue | None = None
    lt: RangeValue | None = None
    lte: RangeValue | None = None


class RangeSpec(Bounds):
    property: PropertyPath


class OverlapsSpec(Bounds):
    start_property: PropertyPath
    end_property: PropertyPath


class PrefixSpec(DomainModel):
    property: PropertyPath
    value: FilterValue


class ExistsSpec(DomainModel):
    property: PropertyPath


class ContainsSpec(DomainModel):
    property: PropertyPath
    values: FilterValueList


class NestedSpec(DomainModel):
    scope: PropertyPath
    filter: Filter


class MatchAllSpec(DomainModel):
    pass


class EqualsFilter(DomainModel):
    equals: EqualsSpec


class InFilter(DomainModel):
    in_: InSpec = Field(alias="in")


class RangeFilter(DomainModel):
    range: RangeSpec


class OverlapsFilter(DomainModel):
    overlaps: OverlapsSpec


class PrefixFilter(DomainModel):
    prefix: PrefixSpec


class ExistsFilter(DomainModel):
    exists: ExistsSpec


class ContainsAnyFilter(DomainModel):
    contains_any: ContainsSpec


class ContainsAllFilter(DomainModel):
    contains_all: ContainsSpec


class HasDataFilter(DomainModel):
    has_data: list[SourceReference]


class NestedFilter(DomainModel):
    nested: NestedSpec


class InstanceReferencesFilter(DomainModel):
    instance_references: list[InstanceId]


class MatchAllFilter(DomainModel):
    match_all: MatchAllSpec


class AndFilter(DomainModel):
    and_: list[Filter] = Field(alias="and")


class OrFilter(DomainModel):
    or_: list[Filter] = Field(alias="or")


class NotFilter(DomainModel):
    not_: Filter = Field(alias="not")


def _operator_key(value: object) -> str | None:
    if isinstance(value, dict):
        return next(iter(value)) if len(value) == 1 else None
    if isinstance(value, BaseModel):
        (field,) = type(value).model_fields.values()
        return field.alias
    return None


Filter = Annotated[
    Annotated[EqualsFilter, Tag("equals")]
    | Annotated[InFilter, Tag("in")]
    | Annotated[RangeFilter, Tag("range")]
    | Annotated[OverlapsFilter, Tag("overlaps")]
    | Annotated[PrefixFilter, Tag("prefix")]
    | Annotated[ExistsFilter, Tag("exists")]
    | Annotated[ContainsAnyFilter, Tag("containsAny")]
    | Annotated[ContainsAllFilter, Tag("containsAll")]
    | Annotated[HasDataFilter, Tag("hasData")]
    | Annotated[NestedFilter, Tag("nested")]
    | Annotated[InstanceReferencesFilter, Tag("instanceReferences")]
    | Annotated[MatchAllFilter, Tag("matchAll")]
    | Annotated[AndFilter, Tag("and")]
    | Annotated[OrFilter, Tag("or")]
    | Annotated[NotFilter, Tag("not")],
    Discriminator(
        _operator_key,
        custom_error_type="invalid_filter",
        custom_error_message="Filter must be an object with exactly one known operator key",
    ),
]

for _model in (NestedSpec, AndFilter, OrFilter, NotFilter):
    _model.model_rebuild()
