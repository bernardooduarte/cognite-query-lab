from industrial_model import ViewInstance
from industrial_model.statements import BoolExpression, Expression, LeafExpression, Statement

from cognite_query_lab.adapters.industrial_model import ModelRegistry, translate
from cognite_query_lab.adapters.unsupported import UnsupportedQueryError
from cognite_query_lab.domain.explanation import RenderedCode, describe_view
from cognite_query_lab.domain.query import Query
from cognite_query_lab.domain.references import ViewReference

COMPARISONS = frozenset({"==", "<", "<=", ">", ">="})
METHODS = {
    "in": "in_",
    "prefix": "prefix",
    "containsAny": "contains_any_",
    "containsAll": "contains_all_",
}
COMBINATORS = {"and": "and_", "or": "or_", "not": "not_"}


class _StatementWriter:
    def __init__(self, model: type[ViewInstance]) -> None:
        self._model = model
        self.functions = {"select"}

    def attribute(self, alias: str) -> str:
        for name, field in self._model.model_fields.items():
            if (field.alias or name) == alias:
                return f"{self._model.__name__}.{name}"
        raise ValueError(f"{self._model.__name__} has no field for {alias!r}")

    def expression(self, node: Expression) -> str:
        if isinstance(node, BoolExpression):
            function = COMBINATORS[node.operator]
            self.functions.add(function)
            return f"{function}({', '.join(self.expression(child) for child in node.filters)})"
        if not isinstance(node, LeafExpression):
            raise TypeError(f"expression not rendered: {type(node).__name__}")
        self.functions.add("col")
        column = f"col({self.attribute(node.property)})"
        if node.operator in COMPARISONS:
            return f"{column} {node.operator} {node.value!r}"
        if node.operator == "exists":
            return f"{column}.exists_()"
        if node.operator in METHODS:
            return f"{column}.{METHODS[node.operator]}({node.value!r})"
        raise ValueError(f"operator not rendered: {node.operator}")

    def write(self, statement: Statement[ViewInstance]) -> str:
        values = statement.get_values()
        calls = [f"select({self._model.__name__})"]
        calls += [f".where({self.expression(clause)})" for clause in values.where_clauses]
        for column, direction in values.sort_clauses:
            method = "asc" if direction == "ascending" else "desc"
            calls.append(f".{method}({self.attribute(column.property)})")
        calls.append(f".limit({values.limit})")
        if values.cursor is not None:
            calls.append(f".cursor({values.cursor!r})")
        body = "".join(f"    {call}\n" for call in calls)
        return (
            f"from industrial_model import {', '.join(sorted(self.functions))}\n"
            "\n"
            f"from {self._model.__module__} import {self._model.__name__}\n"
            "\n"
            f"statement = (\n{body})\n"
            "result = engine.query(statement)\n"
        )


def _notes(query: Query, name: str, view: ViewReference) -> list[str]:
    notes: list[str] = []
    if name != view.external_id:
        notes.append(
            f"industrial-model names the result set '{view.external_id}' after the view, "
            f"not '{name}'."
        )
    notes += [
        f"industrial-model has no query parameters; '{parameter}' is inlined as {value!r}."
        for parameter, value in (query.parameters or {}).items()
    ]
    notes.append(f"industrial-model always adds hasData on {describe_view(view)} to the filter.")
    return notes


class IndustrialModelCodeRenderer:
    def __init__(self, models: ModelRegistry) -> None:
        self._models = models

    def render(self, query: Query) -> RenderedCode:
        try:
            translation = translate(query, self._models)
        except UnsupportedQueryError as error:
            return RenderedCode(code=None, unsupported=error.paths, notes=[])
        statement = translation.statement
        return RenderedCode(
            code=_StatementWriter(statement.entity).write(statement),
            unsupported=[],
            notes=_notes(query, translation.name, translation.view),
        )
