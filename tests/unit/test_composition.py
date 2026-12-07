import pytest

from cognite_query_lab.adapters.cognite_sdk import CogniteSdkInstanceQuery, MissingSettingsError
from cognite_query_lab.adapters.in_memory import InMemoryInstanceQuery
from cognite_query_lab.composition import build_query_port

REAL_SETTINGS = {
    "COGNITE_PROJECT": "lab",
    "COGNITE_BASE_URL": "https://example.cognitedata.com",
    "COGNITE_TOKEN_URL": "https://login.example.com/token",
    "COGNITE_CLIENT_ID": "client-id",
    "COGNITE_CLIENT_SECRET": "client-secret",
    "COGNITE_SCOPES": "https://example.cognitedata.com/.default",
}


@pytest.mark.parametrize("flag", [None, "false", "no", ""])
def test_uses_in_memory_adapter_unless_real_cdf_is_enabled(flag: str | None) -> None:
    env = {} if flag is None else {"USE_REAL_CDF": flag}

    assert isinstance(build_query_port(env), InMemoryInstanceQuery)


@pytest.mark.parametrize("flag", ["true", "TRUE", "1", "yes"])
def test_uses_cognite_sdk_adapter_when_real_cdf_is_enabled(flag: str) -> None:
    port = build_query_port({"USE_REAL_CDF": flag, **REAL_SETTINGS})

    assert isinstance(port, CogniteSdkInstanceQuery)


def test_real_mode_without_credentials_fails_fast() -> None:
    with pytest.raises(MissingSettingsError):
        build_query_port({"USE_REAL_CDF": "true"})
