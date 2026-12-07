from fastapi.openapi.models import Example

PUMP_VIEW = {"type": "view", "space": "equipment", "externalId": "Pump", "version": "v1"}

SINGLE_VIEW: Example = {
    "summary": "Pumps by manufacturer",
    "description": "One node result set on one view. industrial-model can express it, so the "
    "response includes the equivalent code.",
    "value": {
        "with": {
            "pumps": {
                "nodes": {
                    "filter": {
                        "and": [
                            {"hasData": [PUMP_VIEW]},
                            {
                                "equals": {
                                    "property": ["equipment", "Pump/v1", "manufacturer"],
                                    "value": {"parameter": "maker"},
                                }
                            },
                            {
                                "range": {
                                    "property": ["equipment", "Pump/v1", "ratedFlow"],
                                    "gte": 100,
                                }
                            },
                        ]
                    }
                },
                "sort": [
                    {"property": ["equipment", "Pump/v1", "ratedFlow"], "direction": "descending"}
                ],
                "limit": 10,
            }
        },
        "select": {
            "pumps": {
                "sources": [{"source": PUMP_VIEW, "properties": ["manufacturer", "ratedFlow"]}]
            }
        },
        "parameters": {"maker": "Acme"},
    },
}

GRAPH_TRAVERSAL: Example = {
    "summary": "Pump flows to valves",
    "description": "The pump and valve example from the Cognite documentation: a node set, an "
    "edge traversal and the nodes it reaches. industrial-model cannot express several result "
    "sets, so the response lists the unsupported parts instead of code.",
    "value": {
        "with": {
            "pumps": {
                "nodes": {
                    "filter": {
                        "equals": {
                            "property": ["node", "externalId"],
                            "value": {"parameter": "pumpExternalId"},
                        }
                    }
                },
                "limit": 1,
            },
            "pump_flows_to_valves": {
                "edges": {
                    "from": "pumps",
                    "maxDistance": 1,
                    "direction": "outwards",
                    "filter": {
                        "equals": {
                            "property": ["edge", "type"],
                            "value": {"space": "types", "externalId": "flows-to"},
                        }
                    },
                }
            },
            "valves": {"nodes": {"from": "pump_flows_to_valves"}},
        },
        "parameters": {"pumpExternalId": "pump42"},
        "select": {"pumps": {}, "valves": {}},
    },
}

WITH_ISSUES: Example = {
    "summary": "Query with issues",
    "description": "A limit above the maximum, a parameter that is not defined and a result "
    "set that is neither selected nor used.",
    "value": {
        "with": {
            "pumps": {
                "nodes": {
                    "filter": {
                        "equals": {
                            "property": ["node", "externalId"],
                            "value": {"parameter": "missing"},
                        }
                    }
                },
                "limit": 20000,
            },
            "leftover": {"nodes": {}},
        },
        "select": {"pumps": {}},
    },
}

EXPLAIN_EXAMPLES: dict[str, Example] = {
    "single-view": SINGLE_VIEW,
    "graph-traversal": GRAPH_TRAVERSAL,
    "with-issues": WITH_ISSUES,
}
