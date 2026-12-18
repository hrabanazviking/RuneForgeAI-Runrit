"""Tests for the self-describing manifest (DESIGN 10.2, WS-9 contract).

Vocabulary expectations are imported and compared against vocab.py's
and errors.py's own values -- no duplicated literals for roles, powers
or error codes, so a drift in the code's words fails here loudly.
"""
import json
import unittest

from runrit.agentweb import errors, vocab
from runrit.agentweb.manifest import get_manifest

CONTRACT_OPERATIONS = [
    "session", "list_files", "read_file", "read_stone", "list_stones",
    "carve", "restore_stone", "share", "revoke_share", "take_copy",
]


def _ops_by_name(manifest):
    return {op["name"]: op for op in manifest["operations"]}


class ManifestShapeTest(unittest.TestCase):
    def setUp(self):
        self.manifest = get_manifest()

    def test_manifest_is_json_serialisable(self):
        round_tripped = json.loads(json.dumps(self.manifest))
        self.assertEqual(round_tripped, self.manifest)

    def test_manifest_version_present(self):
        self.assertIn("manifest_version", self.manifest)
        self.assertTrue(self.manifest["manifest_version"])
        self.assertIsInstance(self.manifest["manifest_version"], str)

    def test_app_and_description_present(self):
        self.assertTrue(self.manifest["app"])
        self.assertTrue(self.manifest["description"])

    def test_every_contract_operation_appears_by_name(self):
        ops = _ops_by_name(self.manifest)
        for name in CONTRACT_OPERATIONS:
            self.assertIn(name, ops)
        # Plus the manifest operation itself.
        self.assertIn("manifest", ops)
        self.assertEqual(len(ops), len(CONTRACT_OPERATIONS) + 1)

    def test_every_operation_has_door_inputs_outputs_errors(self):
        for op in self.manifest["operations"]:
            with self.subTest(operation=op["name"]):
                self.assertIn("door", op)
                self.assertTrue(op["door"]["method"])
                self.assertTrue(op["door"]["path"])
                self.assertIn("inputs", op)
                self.assertIn("outputs", op)
                self.assertIn("errors", op)
                self.assertIsInstance(op["inputs"], list)
                self.assertIsInstance(op["outputs"], list)
                self.assertIsInstance(op["errors"], list)
                for field in op["inputs"]:
                    self.assertIn("name", field)
                    self.assertIn("type", field)
                    self.assertIn("required", field)
                for field in op["outputs"]:
                    self.assertIn("name", field)
                    self.assertIn("type", field)


class CarvePreconditionTest(unittest.TestCase):
    def test_carve_mentions_base_stone_precondition_and_stale_error(self):
        carve = _ops_by_name(get_manifest())["carve"]
        description = carve["description"].lower()
        self.assertIn("base stone", description)
        self.assertIn("base_stone", carve["description"])
        stale_code = errors.stone_stale("base", "current").code
        self.assertIn(stale_code, carve["errors"])
        input_names = [field["name"] for field in carve["inputs"]]
        self.assertIn("base_stone", input_names)
        self.assertIn("unconditional", input_names)
        self.assertIn(vocab.POWER_CARVE_UNCONDITIONAL,
                      carve["description"])


class VocabularyTest(unittest.TestCase):
    def setUp(self):
        self.vocabulary = get_manifest()["vocabulary"]

    def test_roles_equal_vocab_constants(self):
        self.assertEqual(self.vocabulary["roles"], list(vocab.ROLES))

    def test_role_powers_equal_vocab_constants(self):
        expected = {role: sorted(powers)
                    for role, powers in vocab.ROLE_POWERS.items()}
        self.assertEqual(self.vocabulary["role_powers"], expected)

    def test_seat_powers_equal_vocab_constants(self):
        self.assertEqual(self.vocabulary["seat_powers"],
                         list(vocab.SEAT_POWERS))

    def test_reaches_equal_vocab_constants(self):
        self.assertEqual(self.vocabulary["reaches"], list(vocab.REACHES))

    def test_deed_kinds_equal_vocab_constants(self):
        self.assertEqual(self.vocabulary["deed_kinds"],
                         list(vocab.DEED_KINDS))

    def test_account_kinds_equal_vocab_constants(self):
        self.assertEqual(self.vocabulary["account_kinds"],
                         [vocab.KIND_HUMAN, vocab.KIND_AGENT])

    def test_error_vocabulary_derived_from_errors_constructors(self):
        sample = [
            errors.rune_unknown(),
            errors.rune_revoked("at", "by"),
            errors.rune_expired("at"),
            errors.seat_closed("seat"),
            errors.scope_denied("what", "keeper"),
            errors.stone_stale("base", "current"),
            errors.file_not_found("file"),
            errors.stone_not_found("file", "stone"),
            errors.bad_request("what"),
        ]
        expected = {err.code: err.http_status for err in sample}
        actual = {entry["code"]: entry["http_status"]
                  for entry in self.vocabulary["errors"]}
        self.assertEqual(actual, expected)

    def test_every_operation_error_exists_in_vocabulary(self):
        known = {entry["code"] for entry in self.vocabulary["errors"]}
        for op in get_manifest()["operations"]:
            for code in op["errors"]:
                with self.subTest(operation=op["name"], code=code):
                    self.assertIn(code, known)


if __name__ == "__main__":
    unittest.main()
