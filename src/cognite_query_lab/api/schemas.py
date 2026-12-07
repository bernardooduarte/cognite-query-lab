from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from cognite_query_lab.application.explain_query import Explanation

JsonPathBody = list[str | int]


class ApiModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        validate_by_name=True,
        validate_by_alias=True,
        serialize_by_alias=True,
        frozen=True,
    )


class IssueBody(ApiModel):
    severity: Literal["error", "warning"] = Field(
        description="`error` means the API would reject or misread the query; `warning` means "
        "it runs but probably not as intended."
    )
    rule: str = Field(description="Stable identifier of the rule, e.g. `limit-out-of-range`.")
    path: JsonPathBody = Field(description="JSON path of the offending part of the query.")
    message: str = Field(description="What is wrong and how to fix it.")


class IndustrialModelBody(ApiModel):
    code: str | None = Field(
        description="Python code that builds the same query with industrial-model, or null when "
        "the query uses something the library cannot express."
    )
    unsupported: list[JsonPathBody] = Field(
        description="JSON paths of the parts that industrial-model cannot express."
    )
    notes: list[str] = Field(
        description="Differences between the generated code and the raw query, such as "
        "inlined parameters or a renamed result set."
    )


class BlockBody(ApiModel):
    path: JsonPathBody = Field(description='JSON path of the block, e.g. `["with", "pumps"]`.')
    explanation: str = Field(description="Plain-English description of what the block does.")


class ExplainResponse(ApiModel):
    valid: bool = Field(description="True when no issue has severity `error`.")
    issues: list[IssueBody] = Field(description="Validation issues, in rule order.")
    industrial_model: IndustrialModelBody = Field(
        description="The equivalent industrial-model code, when there is one."
    )
    blocks: list[BlockBody] = Field(
        description="One entry per result set, selection, parameter and cursor, in that order."
    )

    @classmethod
    def from_explanation(cls, explanation: Explanation) -> "ExplainResponse":
        rendered = explanation.industrial_model
        return cls(
            valid=explanation.valid,
            issues=[
                IssueBody(
                    severity=issue.severity.value,
                    rule=issue.rule.value,
                    path=list(issue.path),
                    message=issue.message,
                )
                for issue in explanation.issues
            ],
            industrial_model=IndustrialModelBody(
                code=rendered.code,
                unsupported=[list(path) for path in rendered.unsupported],
                notes=rendered.notes,
            ),
            blocks=[
                BlockBody(path=list(block.path), explanation=block.text)
                for block in explanation.blocks
            ],
        )
