from importlib.metadata import version

import cognite_query_lab


def test_package_version_matches_installed_metadata() -> None:
    assert cognite_query_lab.__version__ == version("cognite-query-lab")
