from typing import Annotated, Literal

from pydantic import Field, JsonValue

from cognite_query_lab.domain.base import DomainModel
from cognite_query_lab.domain.references import InstanceId

PropertyValues = dict[str, dict[str, dict[str, JsonValue]]]


class NodeInstance(DomainModel):
    instance_type: Literal["node"]
    space: str
    external_id: str
    version: int | None = None
    created_time: int | None = None
    last_updated_time: int | None = None
    deleted_time: int | None = None
    type: InstanceId | None = None
    properties: PropertyValues | None = None


class EdgeInstance(DomainModel):
    instance_type: Literal["edge"]
    space: str
    external_id: str
    version: int | None = None
    created_time: int | None = None
    last_updated_time: int | None = None
    deleted_time: int | None = None
    type: InstanceId
    start_node: InstanceId
    end_node: InstanceId
    properties: PropertyValues | None = None


Instance = Annotated[NodeInstance | EdgeInstance, Field(discriminator="instance_type")]


class QueryResult(DomainModel):
    items: dict[str, list[Instance]]
    next_cursor: dict[str, str]
