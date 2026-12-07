from typing import Annotated, Literal

from pydantic import Field

from cognite_query_lab.domain.base import DomainModel

PropertyPath = list[str]


class ViewReference(DomainModel):
    type: Literal["view"]
    space: str
    external_id: str
    version: str


class ContainerReference(DomainModel):
    type: Literal["container"]
    space: str
    external_id: str


SourceReference = Annotated[ViewReference | ContainerReference, Field(discriminator="type")]


class InstanceId(DomainModel):
    space: str
    external_id: str
