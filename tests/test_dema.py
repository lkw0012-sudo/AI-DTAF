"""DEMA import, grammar, traceability, and configured mapping acceptance tests."""
from __future__ import annotations

import csv
import hashlib
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from zipfile import ZipFile

from openpyxl import Workbook

from dtafai.dema.analyzer import analyze
from dtafai.dema.capability_mapper import load_mapping, map_capabilities, normalize_activity
from dtafai.dema.importer import import_dema
from dtafai.dema.schema import DEMAImportError, DEMADataset, DEMARecord
from dtafai.dema.validator import normalize_handling, normalize_header, parse_links
from dtafai.feasibility.dema import DEMAFeasibilityAssessment, load_rules

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "tests/fixtures/operate_cnc.xlsx"
MAPPING = ROOT / "examples/dema/operate_cnc_mapping.json"


class ImportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "input.csv"

    def csv(self, rows):
        with self.path.open("w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows(rows)
        return self.path

    def test_supplied_workbook_import_preserves_source_and_flags_numeric_damage(self):
        before = hashlib.sha256(EXAMPLE.read_bytes()).hexdigest()
        data = import_dema(EXAMPLE)
        self.assertEqual(119, len(data.records))
        self.assertEqual(before, data.sha256)
        self.assertEqual(before, hashlib.sha256(EXAMPLE.read_bytes()).hexdigest())
        self.assertEqual(("1",), data.records[8].linked_instance_ids)
        self.assertEqual("=A2", data.records[8].raw_link_expression)
        self.assertEqual("Hybrid", data.records[91].manual_handling)
        self.assertEqual({111, 119, 120}, {i.row for i in data.issues if i.severity == "warning"})
        self.assertEqual((), data.records[-1].linked_instance_ids)
        self.assertIsInstance(data.records[-1].raw_link_expression, float)
        self.assertEqual("98103", data.records[109].linked_instance_ids[0])
        self.assertEqual(119, sum(analyze(data)["handling_distribution"].values()))

    def test_header_normalization(self):
        for value in ["Instance ID", "INSTANCE_id", " instance-id ", "Instance\n ID"]:
            self.assertEqual("instanceid", normalize_header(value))
        data = import_dema(self.csv([["INSTANCE_id", "Data-Element", "Functional_activity", "Linked_to_Instance_ID", "Actor 1", "Actor_2", "Actors 3", "Iterative Criteria", "New Data Element", "Data Element ID"],
                                     ["001", "Order", "Review", "N/A", "Owner", "Software", "Reviewer", "until accepted", "Yes", "D1"]]))
        record = data.records[0]
        self.assertEqual("001", record.instance_id)
        self.assertEqual(("Owner", "Software", "Reviewer"), record.actors)
        self.assertEqual("D1", record.data_element_id)
        self.assertEqual("until accepted", record.iterative_criteria)
        self.assertEqual("Yes", record.new_data_element)

    def test_2023_manual_transfer_header(self):
        data = import_dema(self.csv([["Instance ID", "Data Element", "Functional Activity", "Link to Instance ID", "Manual Transfer Involved"], ["A", "Order", "Review", "N/A", "No"]]))
        self.assertEqual("Digital", data.records[0].manual_handling)

    def test_missing_columns_retains_diagnostics(self):
        with self.assertRaises(DEMAImportError) as caught:
            import_dema(self.csv([["Instance ID"], ["1"]]))
        self.assertIn("missing_columns", str(caught.exception))
        self.assertEqual(1, len(caught.exception.dataset.records))

    def test_duplicate_ids_are_fatal_with_rows(self):
        with self.assertRaises(DEMAImportError) as caught:
            import_dema(self.csv([["Instance ID", "Data Element", "Functional Activity", "Linked to Instance ID"], ["1", "A", "Review", "N/A"], ["1", "B", "Review", "N/A"]]))
        self.assertEqual({2, 3}, {i.row for i in caught.exception.dataset.issues if i.code == "duplicate_instance_id"})

    def test_dangling_and_empty_activity_warn_without_discard(self):
        data = import_dema(self.csv([["Instance ID", "Data Element", "Functional Activity", "Linked to Instance ID", "Manual Handling"], ["1", "A", "", "2", "unexpected"]]))
        self.assertEqual(1, len(data.records))
        self.assertEqual({"dangling_reference", "empty_activity", "unknown_handling"}, {i.code for i in data.issues})
        self.assertEqual("unexpected", data.records[0].raw_manual_handling)

    def test_duplicate_headers_and_aliases_rejected(self):
        for duplicate in ("instance_id", "INSTANCE-ID"):
            with self.assertRaisesRegex(DEMAImportError, "duplicate_header"):
                import_dema(self.csv([["Instance ID", duplicate, "Data Element", "Functional Activity", "Linked to Instance ID"], ["1", "1", "A", "Review", "N/A"]]))

    def test_empty_csv_and_workbook_rejected(self):
        with self.assertRaisesRegex(DEMAImportError, "empty_dataset"):
            import_dema(self.csv([]))
        wb = Workbook()
        path = self.path.with_suffix(".xlsx")
        wb.save(path)
        with self.assertRaisesRegex(DEMAImportError, "empty_dataset"):
            import_dema(path)

    def test_multiple_sheets_and_explicit_selection(self):
        wb = Workbook()
        wb.active.title = "Empty"
        ws = wb.create_sheet("Data")
        ws.append(["Instance ID", "Data Element", "Functional Activity", "Linked to Instance ID"])
        ws.append(["one", "order", "Review", "N/A"])
        bad = wb.create_sheet("Notes")
        bad.append(["Unsupported notes sheet"])
        path = self.path.with_suffix(".xlsx")
        wb.save(path)
        with self.assertRaisesRegex(DEMAImportError, "missing_columns"):
            import_dema(path)
        self.assertEqual(1, len(import_dema(path, sheet="Data").records))
        with self.assertRaisesRegex(DEMAImportError, "not found"):
            import_dema(path, sheet="Missing")

    def test_formula_and_merged_structure_validation(self):
        wb = Workbook()
        ws = wb.active
        ws.append(["Instance ID", "Data Element", "Functional Activity", "Linked to Instance ID"])
        ws.append([1, "A", "Review", "N/A"])
        ws.append([2, "A", "Review", "=SUM(A2:A2)"])
        path = self.path.with_suffix(".xlsx")
        wb.save(path)
        data = import_dema(path)
        self.assertIn("malformed_link", {i.code for i in data.issues})
        self.assertEqual("=SUM(A2:A2)", data.records[1].raw_link_expression)
        ws.merge_cells("A5:B5")
        wb.save(path)
        with self.assertRaisesRegex(DEMAImportError, "merged_cells"):
            import_dema(path)

    def test_formula_outside_populated_columns_is_a_row_warning(self):
        wb = Workbook()
        ws = wb.active
        ws.append(["Instance ID", "Data Element", "Functional Activity", "Linked to Instance ID"])
        ws.append([1, "A", "Review", "=XFD2"])
        path = self.path.with_suffix(".xlsx")
        wb.save(path)
        data = import_dema(path)
        self.assertEqual(1, len(data.records))
        self.assertEqual("=XFD2", data.records[0].raw_link_expression)
        self.assertEqual(2, next(i.row for i in data.issues if i.code == "malformed_link"))

    def test_incomplete_xlsx_container_has_a_friendly_error(self):
        path = self.path.with_suffix(".xlsx")
        with ZipFile(path, "w") as archive:
            archive.writestr("unrelated.txt", "Not a workbook")
        with self.assertRaisesRegex(DEMAImportError, "Cannot parse DEMA workbook"):
            import_dema(path)

    def test_strict_rejects_sample_warnings(self):
        with self.assertRaisesRegex(DEMAImportError, "98103"):
            import_dema(EXAMPLE, strict=True)

    def test_unsupported_extension_and_missing_file(self):
        with self.assertRaisesRegex(DEMAImportError, "Cannot read"):
            import_dema(self.path)
        self.path.with_suffix(".txt").write_text("a")
        with self.assertRaisesRegex(DEMAImportError, "Unsupported DEMA format"):
            import_dema(self.path.with_suffix(".txt"))


class NormalizationTests(unittest.TestCase):
    def test_long_predecessor_list_can_be_serialized(self):
        expression = ",".join(str(i) for i in range(1500))
        ids, logic = parse_links(expression)
        self.assertEqual(1500, len(ids))
        encoded = json.dumps(logic)
        self.assertEqual("LIST", json.loads(encoded)["operator"])

    def test_excessively_nested_links_have_a_validation_error(self):
        expression = "(" * 2000 + "1" + ")" * 2000
        with self.assertRaisesRegex(ValueError, "nesting"):
            parse_links(expression)

    def test_links(self):
        cases = [("N/A", ()), (17, ("17",)), (17.0, ("17",)), ("001", ("001",)), ("1,2,3", ("1", "2", "3")),
                 ("1 AND 2", ("1", "2")), ("1 OR 2", ("1", "2")), ("(1 AND 2) OR (3 AND 4)", ("1", "2", "3", "4")), ("A-1 AND B:2", ("A-1", "B:2"))]
        for value, expected in cases:
            with self.subTest(value=value):
                self.assertEqual(expected, parse_links(value)[0])
        self.assertEqual("LIST", parse_links("1,2")[1]["operator"])
        self.assertEqual("OR", parse_links("1 OR 2 AND 3")[1]["operator"])
        self.assertEqual("AND", parse_links("1 OR 2 AND 3")[1]["operands"][1]["operator"])

    def test_malformed_links(self):
        for value in ["1 AND", "1 2", "1,,2", "(1 OR 2", "1 XOR 2", "=A2", "1e35", 1e35, True, "OR 1", "1)"]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_links(value)

    def test_manual_handling(self):
        for raw, normalized in [("Yes", "Manual"), (True, "Manual"), ("No", "Digital"), (False, "Digital"), ("Hybrid", "Hybrid"), ("mixed", "Hybrid"), (None, "Unknown"), ("unexpected", "Unknown")]:
            with self.subTest(raw=raw):
                self.assertEqual(normalized, normalize_handling(raw))


class MappingTests(unittest.TestCase):
    def setUp(self):
        self.dataset = import_dema(EXAMPLE)
        self.config = load_mapping(MAPPING)

    def test_all_22_supplied_cnc_mappings(self):
        self.assertEqual(22, len(self.config["mappings"]))
        for row in self.config["mappings"]:
            dataset = DEMADataset("synthetic", "", [DEMARecord("1", "A", row["activity"], functional_area=row["functional_area"], subfunctional_area=row["subfunctional_area"])])
            actual = map_capabilities(dataset, self.config)[0]
            self.assertEqual(tuple(row["capability_ids"]), actual.capability_ids)
            self.assertTrue(actual.accepted)
        mappings = map_capabilities(self.dataset, self.config)
        self.assertEqual(4, len(mappings))
        self.assertEqual([36, 33, 37, 13], [len(m.record_ids) for m in mappings])
        self.assertEqual(("DS.ST", "DS.AG"), mappings[2].capability_ids)

    def test_unmapped_non_cnc_activity_not_forced(self):
        dataset = DEMADataset("other", "", [DEMARecord("1", "Patient ID", "Review patient admission", functional_area="Hospital")])
        mapping = map_capabilities(dataset, self.config)[0]
        self.assertFalse(mapping.accepted)
        self.assertEqual((), mapping.capability_ids)
        self.assertEqual("unmapped", mapping.origin)

    def test_llm_suggestions_never_override_or_become_evidence(self):
        def forbidden(_):
            self.fail("Configured mapping must take priority")
        self.assertTrue(all(m.accepted for m in map_capabilities(self.dataset, self.config, proposer=forbidden)))
        mappings = map_capabilities(self.dataset, {"mappings": []}, proposer=lambda _: {"capability_ids": ["DS.ST"], "rationale": "Possible association", "confidence": 0.99})
        self.assertTrue(all(not m.accepted for m in mappings))
        result = DEMAFeasibilityAssessment(self.dataset, mappings, {"DS.ST": "E"}).assess().results[0]
        self.assertEqual("Insufficient Evidence", result.status)
        self.assertTrue(result.evidence["llm_interpretation"])
        malformed = map_capabilities(self.dataset, {"mappings": []}, proposer=lambda _: {"capability_ids": ["FAKE"], "confidence": 1, "rationale": "invented"})
        self.assertEqual((), malformed[0].capability_ids)
        self.assertTrue(malformed[0].warnings)

    def test_failed_local_proposal_remains_unmapped(self):
        def unavailable(_):
            raise RuntimeError("Local model is unavailable")
        with self.assertLogs(level='WARNING'):
            mappings = map_capabilities(self.dataset, {"mappings": []}, proposer=unavailable)
        self.assertTrue(all(not m.accepted and not m.capability_ids and m.warnings for m in mappings))

    def test_capability_evidence_is_traceable_and_not_a_score(self):
        mappings = map_capabilities(self.dataset, self.config)
        result = DEMAFeasibilityAssessment(self.dataset, mappings, {"DS.ST": "E", "IC.PR": "E", "DS.TR": "E"}).assess()
        by_id = {r.capability_id: r for r in result.results}
        self.assertEqual("Insufficient Evidence", by_id["IC.PR"].status)
        self.assertEqual("Partial Evidence", by_id["DS.ST"].status)
        self.assertEqual("Supported Evidence", by_id["DS.TR"].status)
        self.assertEqual(119, by_id["DS.ST"].evidence["derived_metrics"]["instance_count"])
        self.assertEqual(119, len(by_id["DS.ST"].source_references))
        self.assertTrue(all(r.feasible_now is None and r.readiness_score is None for r in result.results))
        self.assertEqual("partial_mapped_flow_evidence", by_id["DS.ST"].evidence["dtafai_interpretation"]["rule_id"])

    def test_configurable_rules_change_evidence_coverage_only(self):
        rules = {**load_rules(), "minimum_records": 1000}
        result = DEMAFeasibilityAssessment(self.dataset, map_capabilities(self.dataset, self.config), {"DS.TR": "E"}, rules).assess().results[0]
        self.assertEqual("Partial Evidence", result.status)
        self.assertIsNone(result.feasible_now)

    def test_rule_field_types_have_a_friendly_error(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "rules.json"
            for fields in [[{}], [None], [1], "data_element"]:
                with self.subTest(fields=fields):
                    path.write_text(json.dumps({"version": 1, "minimum_records": 1, "required_fields": fields}))
                    with self.assertRaisesRegex(ValueError, "required_fields"):
                        load_rules(path)

    def test_graph_metrics_preserve_dependencies(self):
        stats = analyze(self.dataset)
        self.assertEqual(2, len(stats["dangling_flows"]))
        self.assertEqual(119, sum(len(c) for c in stats["connected_components"]))
        self.assertEqual(119, stats["instance_count"])
        self.assertTrue(stats["repeated_data_elements"])
        self.assertEqual(stats["transitions"], len(stats["relationships"]))


if __name__ == "__main__":
    unittest.main()
