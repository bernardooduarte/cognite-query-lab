import os
from collections.abc import Mapping

from cognite_query_lab.adapters.cognite_sdk import CogniteSdkInstanceQuery, client_from_env
from cognite_query_lab.adapters.in_memory import InMemoryInstanceQuery
from cognite_query_lab.adapters.sample_graph import SAMPLE_GRAPH
from cognite_query_lab.domain.ports import InstanceQueryPort

TRUTHY = frozenset({"1", "true", "yes"})


def real_cdf_enabled(env: Mapping[str, str]) -> bool:
    return env.get("USE_REAL_CDF", "").strip().lower() in TRUTHY


def build_query_port(env: Mapping[str, str] | None = None) -> InstanceQueryPort:
    settings = os.environ if env is None else env
    if real_cdf_enabled(settings):
        return CogniteSdkInstanceQuery.from_client(client_from_env(settings))
    return InMemoryInstanceQuery(SAMPLE_GRAPH)
