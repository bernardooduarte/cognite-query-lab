from typing import Any

import pytest
from pydantic import TypeAdapter, ValidationError

from cognite_query_lab.domain.filters import (
    AndFilter,
    ContainsAllFilter,
    ContainsAnyFilter,
    EqualsFilter,
    ExistsFilter,
    Filter,
    HasDataFilter,
    InFilter,
    InstanceReferencesFilter,
    MatchAllFilter,
    NestedFilter,
    NotFilter,
    OrFilter,
    OverlapsFilter,
    ParameterReference,
    PrefixFilter,
    RangeFilter,
)

filter_adapter: TypeAdapter[Filter] = TypeAdapter(Filter)

EQUALS = {"equals": {"property": ["node", "space"], "value": "someSpace"}}
EXISTS = {"exists": {"property": ["node", "type"]}}

FILTER_CASES: list[tuple[dict[str, Any], type]] = [
    (EQUALS, EqualsFilter),
    ({"in": {"property": ["node", "externalId"], "values": ["p1", "p2"]}}, InFilter),
    (
        {"range": {"property": ["imdb", "movie", "released"], "gte": 1990, "lt": 2000}},
        RangeFilter,
    ),
    (
        {
            "overlaps": {
                "startProperty": ["sched", "Shift/v1", "start"],
                "endProperty": ["sched", "Shift/v1", "end"],
                "gte": "2024-01-01T00:00:00Z",
                "lt": "2024-02-01T00:00:00Z",
            }
        },
        OverlapsFilter,
    ),
    ({"prefix": {"property": ["node", "externalId"], "value": "pump"}}, PrefixFilter),
    (EXISTS, ExistsFilter),
    (
        {"containsAny": {"property": ["sp", "Container", "tags"], "values": ["a", "b"]}},
        ContainsAnyFilter,
    ),
    (
        {"containsAll": {"property": ["sp", "Container", "tags"], "values": ["a", "b"]}},
        ContainsAllFilter,
    ),
    (
        {
            "hasData": [
                {"type": "container", "space": "sites", "externalId": "Site"},
                {"type": "view", "space": "sites", "externalId": "Site", "version": "v1"},
            ]
        },
        HasDataFilter,
    ),
    (
        {
            "nested": {
                "scope": ["some", "direct_relation", "property"],
                "filter": {"equals": {"property": ["node", "name"], "value": "ACME"}},
            }
        },
        NestedFilter,
    ),
    (
        {"instanceReferences": [{"space": "equipment", "externalId": "pump42"}]},
        InstanceReferencesFilter,
    ),
    ({"matchAll": {}}, MatchAllFilter),
    ({"and": [EQUALS, EXISTS]}, AndFilter),
    ({"or": [EQUALS, EXISTS]}, OrFilter),
    ({"not": EQUALS}, NotFilter),
]


@pytest.mark.parametrize(
    ("body", "expected_type"),
    FILTER_CASES,
    ids=[next(iter(body)) for body, _ in FILTER_CASES],
)
def test_each_operator_parses_to_its_model_and_round_trips(
    body: dict[str, Any], expected_type: type
) -> None:
    parsed = filter_adapter.validate_python(body)

    dumped = filter_adapter.dump_python(parsed, mode="json", by_alias=True, exclude_unset=True)
    assert isinstance(parsed, expected_type)
    assert dumped == body


def test_boolean_filters_nest_recursively() -> None:
    parsed = filter_adapter.validate_python({"not": {"or": [EQUALS, {"and": [EXISTS]}]}})

    assert isinstance(parsed, NotFilter)
    assert isinstance(parsed.not_, OrFilter)
    assert isinstance(parsed.not_.or_[1], AndFilter)
    assert isinstance(parsed.not_.or_[1].and_[0], ExistsFilter)


def test_parameter_reference_is_recognised_in_every_value_position() -> None:
    equals = filter_adapter.validate_python(
        {"equals": {"property": ["node", "space"], "value": {"parameter": "space"}}}
    )
    in_list = filter_adapter.validate_python(
        {"in": {"property": ["node", "externalId"], "values": {"parameter": "ids"}}}
    )
    range_bound = filter_adapter.validate_python(
        {"range": {"property": ["s", "C", "p"], "gte": {"parameter": "start"}}}
    )

    assert isinstance(equals, EqualsFilter)
    assert equals.equals.value == ParameterReference(parameter="space")
    assert isinstance(in_list, InFilter)
    assert in_list.in_.values == ParameterReference(parameter="ids")
    assert isinstance(range_bound, RangeFilter)
    assert range_bound.range.gte == ParameterReference(parameter="start")


def test_filter_with_two_operators_is_rejected() -> None:
    with pytest.raises(ValidationError, match="exactly one known operator"):
        filter_adapter.validate_python({**EQUALS, **EXISTS})


def test_unknown_operator_is_rejected() -> None:
    with pytest.raises(ValidationError, match="exactly one known operator"):
        filter_adapter.validate_python({"equal": {"property": ["node", "space"], "value": "x"}})


def test_match_all_takes_an_empty_object() -> None:
    with pytest.raises(ValidationError):
        filter_adapter.validate_python({"matchAll": {"property": ["node", "space"]}})


def test_has_data_rejects_unknown_source_type() -> None:
    with pytest.raises(ValidationError):
        filter_adapter.validate_python(
            {"hasData": [{"type": "table", "space": "s", "externalId": "x"}]}
        )
