import json
import os
from collections.abc import Callable
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any, cast

import pytest
from cognite.client import CogniteClient
from cognite.client.data_classes.data_modeling.query import Query as SdkQuery
from cognite.client.data_classes.data_modeling.query import QueryResult as SdkQueryResult
from industrial_model import DataModelId, Engine, ViewMapperCache, ViewProperty, ViewSchema

from cognite_query_lab.adapters.cognite_sdk import CogniteSdkInstanceQuery, client_from_env
from cognite_query_lab.adapters.equipment_models import EQUIPMENT_MODELS
from cognite_query_lab.adapters.in_memory import InMemoryInstanceQuery
from cognite_query_lab.adapters.industrial_model import (
    IndustrialModelInstanceQuery,
    engine_from_env,
)
from cognite_query_lab.adapters.sample_graph import SAMPLE_GRAPH
from cognite_query_lab.composition import real_cdf_enabled
from cognite_query_lab.domain.ports import InstanceQueryPort
from cognite_query_lab.domain.query import Query

MULTI_SET_CASES = frozenset(
    {"one-hop-downstream", "downstream-traversal", "upstream-chains-to-start-nodes"}
)
INDUSTRIAL_MODEL_REFUSES = MULTI_SET_CASES | {"edges-by-type"}

EQUIPMENT_SCHEMAS = [
    ViewSchema(
        space="equipment",
        external_id="Pump",
        version="v1",
        properties={
            "manufacturer": ViewProperty(kind="mapped"),
            "ratedFlow": ViewProperty(kind="mapped"),
        },
    ),
    ViewSchema(
        space="equipment",
        external_id="Valve",
        version="v1",
        properties={
            "sizeInches": ViewProperty(kind="mapped"),
            "status": ViewProperty(kind="mapped"),
        },
    ),
]

WireBody = dict[str, Any]


@dataclass(frozen=True)
class ContractAdapter:
    name: str
    port: InstanceQueryPort
    refuses: frozenset[str]


class FakeQueryEndpoint:
    def __init__(self, backend: InstanceQueryPort) -> None:
        self._backend = backend

    def post(self, body: WireBody) -> WireBody:
        cursors = {name: cursor for name, cursor in body.get("cursors", {}).items() if cursor}
        query = Query.model_validate({**body, "cursors": cursors})
        return self._backend.query(query).to_dict()

    def answer(self, sdk_query: SdkQuery, include_typing: bool = False) -> SdkQueryResult:
        body: WireBody = json.loads(json.dumps(sdk_query.dump(camel_case=True)))
        if include_typing:
            body["includeTyping"] = include_typing
        response = self.post(body)
        return SdkQueryResult.load(
            response["items"],
            instance_list_type_by_result_expression_name=sdk_query.instance_type_by_result_expression(),
            cursors=response["nextCursor"],
        )


def _offline_engine(endpoint: FakeQueryEndpoint) -> Engine:
    async def query(sdk_query: SdkQuery) -> SdkQueryResult:
        return endpoint.answer(sdk_query)

    instances = SimpleNamespace(query=query)
    async_client = SimpleNamespace(data_modeling=SimpleNamespace(instances=instances))
    client = SimpleNamespace(get_async_client=lambda: async_client)
    return Engine(
        cognite_client=cast(CogniteClient, client),
        data_model_id=DataModelId(space="equipment", external_id="Equipment", version="v1"),
        view_mapper_cache=ViewMapperCache(EQUIPMENT_SCHEMAS),
    )


def _real_env() -> dict[str, str]:
    env = dict(os.environ)
    if not real_cdf_enabled(env):
        pytest.skip("needs USE_REAL_CDF=true and the COGNITE_* settings")
    return env


def _in_memory() -> ContractAdapter:
    return ContractAdapter("in-memory", InMemoryInstanceQuery(SAMPLE_GRAPH), frozenset())


def _cognite_sdk() -> ContractAdapter:
    endpoint = FakeQueryEndpoint(InMemoryInstanceQuery(SAMPLE_GRAPH))
    return ContractAdapter("cognite-sdk", CogniteSdkInstanceQuery(endpoint.answer), frozenset())


def _industrial_model() -> ContractAdapter:
    endpoint = FakeQueryEndpoint(InMemoryInstanceQuery(SAMPLE_GRAPH))
    port = IndustrialModelInstanceQuery(_offline_engine(endpoint), EQUIPMENT_MODELS)
    return ContractAdapter("industrial-model", port, INDUSTRIAL_MODEL_REFUSES)


def _cdf_cognite_sdk() -> ContractAdapter:
    port = CogniteSdkInstanceQuery.from_client(client_from_env(_real_env()))
    return ContractAdapter("cdf-cognite-sdk", port, frozenset())


def _cdf_industrial_model() -> ContractAdapter:
    port = IndustrialModelInstanceQuery(engine_from_env(_real_env()), EQUIPMENT_MODELS)
    return ContractAdapter("cdf-industrial-model", port, INDUSTRIAL_MODEL_REFUSES)


ADAPTERS: dict[str, Callable[[], ContractAdapter]] = {
    "in-memory": _in_memory,
    "cognite-sdk": _cognite_sdk,
    "industrial-model": _industrial_model,
    "cdf-cognite-sdk": _cdf_cognite_sdk,
    "cdf-industrial-model": _cdf_industrial_model,
}


@pytest.fixture(
    params=[
        "in-memory",
        "cognite-sdk",
        "industrial-model",
        pytest.param("cdf-cognite-sdk", marks=pytest.mark.cdf),
        pytest.param("cdf-industrial-model", marks=pytest.mark.cdf),
    ]
)
def adapter(request: pytest.FixtureRequest) -> ContractAdapter:
    name: str = request.param
    return ADAPTERS[name]()


@pytest.fixture
def port(adapter: ContractAdapter) -> InstanceQueryPort:
    return adapter.port


@pytest.fixture
def refused(adapter: ContractAdapter) -> frozenset[str]:
    return adapter.refuses
