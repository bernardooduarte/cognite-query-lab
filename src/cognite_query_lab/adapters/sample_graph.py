from cognite_query_lab.adapters.in_memory import ContainerId, Graph, StoredEdge, StoredNode
from cognite_query_lab.domain.references import InstanceId

EQUIPMENT = "equipment"
TYPES = "types"

PUMP_TYPE = InstanceId(space=TYPES, external_id="pump")
VALVE_TYPE = InstanceId(space=TYPES, external_id="valve")
FLOWS_TO = InstanceId(space=TYPES, external_id="flows-to")

PUMP_CONTAINER: ContainerId = (EQUIPMENT, "Pump")
VALVE_CONTAINER: ContainerId = (EQUIPMENT, "Valve")


def _pump(external_id: str, manufacturer: str, rated_flow: float) -> StoredNode:
    return StoredNode(
        space=EQUIPMENT,
        external_id=external_id,
        type=PUMP_TYPE,
        data={PUMP_CONTAINER: {"manufacturer": manufacturer, "ratedFlow": rated_flow}},
    )


def _valve(external_id: str, size_inches: int, status: str) -> StoredNode:
    return StoredNode(
        space=EQUIPMENT,
        external_id=external_id,
        type=VALVE_TYPE,
        data={VALVE_CONTAINER: {"sizeInches": size_inches, "status": status}},
    )


def _flow(start: str, end: str) -> StoredEdge:
    return StoredEdge(
        space=EQUIPMENT,
        external_id=f"{start}-flows-to-{end}",
        type=FLOWS_TO,
        start_node=InstanceId(space=EQUIPMENT, external_id=start),
        end_node=InstanceId(space=EQUIPMENT, external_id=end),
    )


SAMPLE_GRAPH = Graph(
    nodes=(
        _pump("pump42", "Acme", 120.0),
        _pump("pump43", "Acme", 80.0),
        _pump("pump44", "Flowtech", 200.0),
        _valve("valve1", 4, "open"),
        _valve("valve2", 4, "closed"),
        _valve("valve3", 2, "open"),
        _valve("valve4", 6, "open"),
    ),
    edges=(
        _flow("pump42", "valve1"),
        _flow("pump42", "valve2"),
        _flow("valve1", "valve3"),
        _flow("pump43", "valve4"),
    ),
    views={
        (EQUIPMENT, "Pump", "v1"): PUMP_CONTAINER,
        (EQUIPMENT, "Valve", "v1"): VALVE_CONTAINER,
    },
)
