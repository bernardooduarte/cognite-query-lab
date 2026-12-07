from cognite_query_lab.domain.issues import JsonPath


class UnsupportedQueryError(Exception):
    def __init__(self, paths: list[JsonPath]) -> None:
        listed = ", ".join(".".join(str(part) for part in path) for path in paths)
        super().__init__(f"not supported by this adapter: {listed}")
        self.paths = paths
