from collections.abc import Callable
from typing import Any

import pytest

from cognite_query_lab.domain.query import Query
from cognite_query_lab.domain.validation import validate_query


@pytest.mark.parametrize("name", ["pump_flows_to_valves", "site_locations"])
def test_documentation_examples_have_no_issues(
    load_example: Callable[[str], dict[str, Any]], name: str
) -> None:
    query = Query.model_validate(load_example(name))

    assert validate_query(query) == []
