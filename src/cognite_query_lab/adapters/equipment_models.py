from industrial_model import ViewInstance

ViewKey = tuple[str, str, str]


class Pump(ViewInstance):
    manufacturer: str | None = None
    rated_flow: float | None = None


class Valve(ViewInstance):
    size_inches: int | None = None
    status: str | None = None


EQUIPMENT_MODELS: dict[ViewKey, type[ViewInstance]] = {
    ("equipment", "Pump", "v1"): Pump,
    ("equipment", "Valve", "v1"): Valve,
}
