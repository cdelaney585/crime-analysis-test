"""Bounded local multigraph summary for caller-asserted synthetic links."""

import json
import unicodedata


MAX_NODES = 1000
MAX_LINKS = 5000
MAX_NODE_JSON_CHARACTERS = 262144
MAX_LINK_JSON_CHARACTERS = 524288
MAX_ID_CHARACTERS = 128
MAX_SOURCE_RECORD_ID_CHARACTERS = 256
MAX_OUTPUT_CHARACTERS = 1_000_000
MAX_GRAPH_WORK = MAX_NODES + MAX_LINKS


def _reject_constant(value):
    raise ValueError("non-standard JSON constant: " + value)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON object key")
        result[key] = value
    return result


def _parse_array(text, name, maximum_characters):
    if (not isinstance(text, str) or not text
            or len(text) > maximum_characters):
        raise ValueError(
            name + " must be nonempty JSON text within the character limit"
        )
    try:
        value = json.loads(
            text, parse_constant=_reject_constant, object_pairs_hook=_unique_object
        )
    except (ValueError, RecursionError) as exc:
        raise ValueError(name + " must be valid JSON without duplicate keys") from exc
    if not isinstance(value, list):
        raise ValueError(name + " must be a JSON array")
    return value


def _bounded_id(value, name, maximum_characters):
    if (not isinstance(value, str) or not value or value != value.strip()
            or len(value) > maximum_characters
            or any(unicodedata.category(character) == "Cc" for character in value)):
        raise ValueError(
            name + " must be nonblank trimmed text of at most "
            + str(maximum_characters) + " characters without control characters"
        )
    return value


def _limit(value, name, maximum):
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= maximum:
        raise ValueError(name + " must be an integer from 0 through " + str(maximum))
    return value


def link_graph(nodes_json, links_json, *, max_nodes=MAX_NODES, max_links=MAX_LINKS):
    """Summarize supplied synthetic nodes and asserted source-record links.

    Every input link is one undirected multigraph edge and is returned with its
    original source_record_id. No missing link, node, or identity is inferred.
    """
    node_limit = _limit(max_nodes, "max_nodes", MAX_NODES)
    link_limit = _limit(max_links, "max_links", MAX_LINKS)
    node_rows = _parse_array(nodes_json, "nodes_json", MAX_NODE_JSON_CHARACTERS)
    link_rows = _parse_array(links_json, "links_json", MAX_LINK_JSON_CHARACTERS)
    if len(node_rows) > node_limit:
        raise ValueError("nodes exceed max_nodes; no partial result returned")
    if len(link_rows) > link_limit:
        raise ValueError("links exceed max_links; no partial result returned")
    if len(node_rows) + len(link_rows) > MAX_GRAPH_WORK:
        raise ValueError("graph exceeds the work limit; no partial result returned")

    node_ids = set()
    for row in node_rows:
        if not isinstance(row, dict) or set(row) != {"id"}:
            raise ValueError("each node must contain exactly an id")
        identifier = _bounded_id(row["id"], "node id", MAX_ID_CHARACTERS)
        if identifier in node_ids:
            raise ValueError("node ids must be unique")
        node_ids.add(identifier)

    links = []
    degree = dict((identifier, 0) for identifier in node_ids)
    adjacency = dict((identifier, set()) for identifier in node_ids)
    for index, row in enumerate(link_rows):
        if (not isinstance(row, dict)
                or set(row) != {"source", "target", "source_record_id"}):
            raise ValueError(
                "each link must contain exactly source, target, and source_record_id"
            )
        source = _bounded_id(row["source"], "link source", MAX_ID_CHARACTERS)
        target = _bounded_id(row["target"], "link target", MAX_ID_CHARACTERS)
        source_record_id = _bounded_id(
            row["source_record_id"], "source_record_id",
            MAX_SOURCE_RECORD_ID_CHARACTERS,
        )
        if source not in node_ids or target not in node_ids:
            raise ValueError("every link endpoint must name a supplied node")

        degree[source] += 1
        degree[target] += 1
        adjacency[source].add(target)
        adjacency[target].add(source)
        links.append({
            "input_index": index,
            "source": source,
            "target": target,
            "source_record_id": source_record_id,
        })

    ordered_node_ids = sorted(node_ids)
    component_for = {}
    components = []
    for start in ordered_node_ids:
        if start in component_for:
            continue
        component_index = len(components)
        stack = [start]
        members = []
        component_for[start] = component_index
        while stack:
            current = stack.pop()
            members.append(current)
            for neighbor in sorted(adjacency[current], reverse=True):
                if neighbor not in component_for:
                    component_for[neighbor] = component_index
                    stack.append(neighbor)
        members.sort()
        components.append({
            "component_index": component_index,
            "node_ids": members,
            "edge_count": 0,
            "degree_sum": sum(degree[identifier] for identifier in members),
        })

    for link in links:
        components[component_for[link["source"]]]["edge_count"] += 1

    result = {
        "method": "deterministic undirected multigraph summary",
        "scope": (
            "Local synthetic-only computation over caller-supplied nodes and "
            "explicitly asserted source-record links; source-record provenance "
            "is preserved as supplied and is not independently verified."
        ),
        "interpretation": (
            "Connectivity and degree describe only this supplied graph. "
            "No identity resolution, person merging, missing-link inference, "
            "causal inference, guilt determination, or risk scoring is performed."
        ),
        "multigraph_rules": {
            "edge_direction": "undirected",
            "parallel_links": (
                "Every supplied link is a distinct edge, including repeated "
                "endpoint pairs and repeated source_record_id values."
            ),
            "self_loops": (
                "A supplied self-loop is retained, contributes one edge to its "
                "component, and contributes 2 to its node's degree."
            ),
            "degree": (
                "Undirected multigraph degree counts every edge incidence; "
                "parallel edges count separately and a self-loop counts twice."
            ),
            "components": (
                "Connected components use supplied endpoints only; each "
                "isolated supplied node is a singleton component."
            ),
            "ordering": (
                "Nodes and component members sort by Python Unicode string "
                "order; component indices follow each component's smallest ID. "
                "Links retain input order and input_index."
            ),
        },
        "input_counts": {"nodes": len(node_ids), "links": len(links)},
        "nodes": [
            {
                "id": identifier,
                "degree": degree[identifier],
                "component_index": component_for[identifier],
            }
            for identifier in ordered_node_ids
        ],
        "components": components,
        "links": links,
        "limits": {
            "max_nodes": node_limit,
            "max_links": link_limit,
            "max_graph_work": MAX_GRAPH_WORK,
            "max_output_characters": MAX_OUTPUT_CHARACTERS,
        },
    }
    encoded = json.dumps(result, allow_nan=False, separators=(",", ":"))
    if len(encoded) > MAX_OUTPUT_CHARACTERS:
        raise ValueError("output exceeds the character limit; no partial result returned")
    return result


def link_graph_json(nodes_json, links_json, *, max_nodes=MAX_NODES, max_links=MAX_LINKS):
    """Return compact JSON; validation and budget errors never return partial output."""
    return json.dumps(
        link_graph(
            nodes_json, links_json, max_nodes=max_nodes, max_links=max_links
        ),
        allow_nan=False,
        separators=(",", ":"),
    )
