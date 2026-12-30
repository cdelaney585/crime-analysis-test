import contextlib
import io
import json
import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "notebooks"))
import link_graph as prototype


def node(identifier):
    return {"id": identifier}


def link(source, target, source_record_id):
    return {
        "source": source,
        "target": target,
        "source_record_id": source_record_id,
    }


def calculate(nodes, links, **kwargs):
    return prototype.link_graph(
        json.dumps(nodes), json.dumps(links), **kwargs
    )


class LinkGraphTests(unittest.TestCase):
    def test_components_isolates_parallel_links_loops_and_degree_rules(self):
        result = calculate(
            [node("z"), node("b"), node("a"), node("solo"), node("loop")],
            [link("a", "b", "record-2"), link("a", "b", "record-1"),
             link("loop", "loop", "record-loop")],
        )
        self.assertEqual(result["components"], [
            {"component_index": 0, "node_ids": ["a", "b"],
             "edge_count": 2, "degree_sum": 4},
            {"component_index": 1, "node_ids": ["loop"],
             "edge_count": 1, "degree_sum": 2},
            {"component_index": 2, "node_ids": ["solo"],
             "edge_count": 0, "degree_sum": 0},
            {"component_index": 3, "node_ids": ["z"],
             "edge_count": 0, "degree_sum": 0},
        ])
        self.assertEqual(result["nodes"], [
            {"id": "a", "degree": 2, "component_index": 0},
            {"id": "b", "degree": 2, "component_index": 0},
            {"id": "loop", "degree": 2, "component_index": 1},
            {"id": "solo", "degree": 0, "component_index": 2},
            {"id": "z", "degree": 0, "component_index": 3},
        ])
        self.assertEqual([edge["source_record_id"] for edge in result["links"]],
                         ["record-2", "record-1", "record-loop"])
        self.assertEqual([edge["input_index"] for edge in result["links"]], [0, 1, 2])

    def test_repeated_exact_link_is_a_distinct_parallel_edge(self):
        repeated = link("a", "b", "same-record")
        result = calculate([node("a"), node("b")], [repeated, repeated])
        self.assertEqual(result["input_counts"], {"nodes": 2, "links": 2})
        self.assertEqual([n["degree"] for n in result["nodes"]], [2, 2])
        self.assertEqual(result["components"][0]["edge_count"], 2)
        self.assertEqual([e["source_record_id"] for e in result["links"]],
                         ["same-record", "same-record"])

    def test_deterministic_node_and_component_order(self):
        first = calculate(
            [node("z"), node("b"), node("a")],
            [link("b", "z", "synthetic-r1")],
        )
        second = calculate(
            [node("a"), node("z"), node("b")],
            [link("b", "z", "synthetic-r1")],
        )
        self.assertEqual(first["nodes"], second["nodes"])
        self.assertEqual(first["components"], second["components"])
        self.assertEqual(first["links"], second["links"])
        self.assertEqual(json.loads(prototype.link_graph_json(
            json.dumps([node("a"), node("b")]), json.dumps([link("b", "a", "r")])
        )), calculate([node("a"), node("b")], [link("b", "a", "r")]))

    def test_validation_rejects_bad_schema_ids_duplicates_and_endpoints(self):
        invalid_nodes = [
            '[{"id":"a"},{"id":"a"}]',
            '[{"id":" a "}]',
            '[{"id":""}]',
            '[{"id":1}]',
            '[{"id":"a","extra":1}]',
            '[{"id":"a","id":"b"}]',
            '[{"id":"a\\n"}]',
            '[{"id":"a\\u0085"}]',
            '[null]',
            '[NaN]',
        ]
        for value in invalid_nodes:
            with self.subTest(nodes=value), self.assertRaises(ValueError):
                prototype.link_graph(value, "[]")
        invalid_links = [
            '[{"source":"missing","target":"a","source_record_id":"r"}]',
            '[{"source":"a","target":"missing","source_record_id":"r"}]',
            '[{"source":"a","target":"a"}]',
            '[{"source":"a","target":"a","source_record_id":" "}]',
            '[{"source":"a","target":"a","source_record_id":"r","extra":1}]',
            '[{"source":"a","source":"a","target":"a","source_record_id":"r"}]',
            '[null]',
        ]
        for value in invalid_links:
            with self.subTest(links=value), self.assertRaises(ValueError):
                prototype.link_graph('[{"id":"a"}]', value)
        for bad_id in ("x" * (prototype.MAX_ID_CHARACTERS + 1), "x" * 129):
            with self.subTest(identifier_length=len(bad_id)), self.assertRaises(ValueError):
                calculate([node(bad_id)], [])
        with self.assertRaises(ValueError):
            calculate([node("a")], [link("a", "a", "r" * 257)])

    def test_bad_json_and_byte_character_limits(self):
        for nodes, links in (
            ("", "[]"), ("[", "[]"), ('[{"id":"a"}]', "["),
            ("[]" + " " * prototype.MAX_NODE_JSON_CHARACTERS, "[]"),
            ("[]", "[]" + " " * prototype.MAX_LINK_JSON_CHARACTERS),
            ("[" * 1100 + "]" * 1100, "[]"),
        ):
            with self.subTest(nodes_length=len(nodes), links_length=len(links)):
                with self.assertRaises(ValueError):
                    prototype.link_graph(nodes, links)

    def test_limits_are_validated_and_exceeded_limits_fail_closed(self):
        nodes = [node("a"), node("b")]
        links = [link("a", "b", "r")]
        for limit in (None, True, -1, 1.0, "2", prototype.MAX_NODES + 1):
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                calculate(nodes, links, max_nodes=limit)
        for limit in (None, True, -1, 1.0, "1", prototype.MAX_LINKS + 1):
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                calculate(nodes, links, max_links=limit)
        with self.assertRaisesRegex(ValueError, "no partial result"):
            calculate(nodes, links, max_nodes=1)
        with self.assertRaisesRegex(ValueError, "no partial result"):
            calculate(nodes, links, max_links=0)
        self.assertEqual(calculate([], [], max_nodes=0, max_links=0)["components"], [])
        self.assertEqual(calculate(
            [node(str(i)) for i in range(prototype.MAX_NODES)], [],
        )["input_counts"]["nodes"], prototype.MAX_NODES)
        with self.assertRaisesRegex(ValueError, "no partial result"):
            calculate([node(str(i)) for i in range(prototype.MAX_NODES + 1)], [])
        self.assertEqual(calculate(
            [node("a"), node("b")],
            [link("a", "b", str(i)) for i in range(prototype.MAX_LINKS)],
        )["input_counts"]["links"], prototype.MAX_LINKS)
        with self.assertRaisesRegex(ValueError, "no partial result"):
            calculate(
                [node("a"), node("b")],
                [link("a", "b", str(i)) for i in range(prototype.MAX_LINKS + 1)],
            )

    def test_output_budget_fails_closed(self):
        raw_links = json.dumps(
            [link("a", "b", "é" * 128) for _ in range(2500)],
            ensure_ascii=False,
        )
        with self.assertRaisesRegex(ValueError, "output exceeds"):
            prototype.link_graph('[{"id":"a"},{"id":"b"}]', raw_links)

    def test_scope_and_semantics_explicitly_disclaim_identity_and_inference(self):
        result = calculate([node("synthetic-a")], [])
        self.assertIn("not independently verified", result["scope"])
        for term in ("No identity resolution", "person merging", "causal inference",
                     "guilt determination", "risk scoring"):
            self.assertIn(term, result["interpretation"])

    def test_notebook_is_unexecuted_and_embeds_matching_standalone_source(self):
        notebook = json.loads(
            (ROOT / "notebooks" / "link_graph.ipynb").read_text(encoding="utf-8")
        )
        self.assertEqual(notebook["nbformat"], 4)
        code = [cell for cell in notebook["cells"] if cell["cell_type"] == "code"]
        self.assertTrue(all(cell["outputs"] == [] and cell["execution_count"] is None
                            for cell in code))
        implementation = next(
            cell for cell in code
            if "implementation" in cell.get("metadata", {}).get("tags", [])
        )
        source = (ROOT / "notebooks" / "link_graph.py").read_text(encoding="utf-8")
        self.assertEqual("".join(implementation["source"]), source)
        namespace = {"__name__": "__main__"}
        with contextlib.redirect_stdout(io.StringIO()):
            for cell in code:
                exec(compile("".join(cell["source"]), "<notebook>", "exec"), namespace)
        actual = namespace["link_graph"](
            '[{"id":"synthetic-a"},{"id":"synthetic-b"},{"id":"synthetic-isolate"}]',
            '[{"source":"synthetic-a","target":"synthetic-b",'
            '"source_record_id":"synthetic-record-1"}]',
        )
        self.assertEqual(actual["components"][0]["node_ids"],
                         ["synthetic-a", "synthetic-b"])
        self.assertEqual(actual["links"][0]["source_record_id"], "synthetic-record-1")


if __name__ == "__main__":
    unittest.main()
