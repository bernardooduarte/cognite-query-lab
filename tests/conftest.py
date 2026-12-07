import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

DOC_EXAMPLES_DIR = Path(__file__).parent / "fixtures" / "doc_examples"


@pytest.fixture
def load_example() -> Callable[[str], dict[str, Any]]:
    def load(name: str) -> dict[str, Any]:
        body: dict[str, Any] = json.loads(
            (DOC_EXAMPLES_DIR / f"{name}.json").read_text(encoding="utf-8")
        )
        return body

    return load
