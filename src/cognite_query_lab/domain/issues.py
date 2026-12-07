from dataclasses import dataclass
from enum import StrEnum

JsonPath = tuple[str | int, ...]


class Severity(StrEnum):
    ERROR = "error"
    WARNING = "warning"


class Rule(StrEnum):
    UNKNOWN_RESULT_SET = "unknown-result-set"
    CIRCULAR_REFERENCE = "circular-reference"
    THROUGH_REQUIRED = "through-required"
    CHAIN_TO_WITHOUT_EDGE_SOURCE = "chain-to-without-edge-source"
    LIMIT_EACH_WITHOUT_EFFECT = "limit-each-without-effect"
    LIMIT_OUT_OF_RANGE = "limit-out-of-range"
    UNKNOWN_PARAMETER = "unknown-parameter"
    PARAMETER_TYPE_MISMATCH = "parameter-type-mismatch"
    CURSOR_WITH_CUSTOM_SORT = "cursor-with-custom-sort"
    SORT_ON_RECURSIVE_TRAVERSAL = "sort-on-recursive-traversal"
    INWARDS_DIRECT_RELATION = "inwards-direct-relation"
    UNUSED_RESULT_SET = "unused-result-set"


@dataclass(frozen=True)
class Issue:
    severity: Severity
    path: JsonPath
    rule: Rule
    message: str
