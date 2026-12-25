import hashlib
import tempfile
import unittest

from backend.data.contracts import DatasetRef, PreparationAction
from backend.data.preparation import DatasetPreparer
from backend.storage.sqlite_store import SQLiteStore


class PreparationAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = SQLiteStore(f"{self.temp_dir.name}/test.sqlite3")
        self.store.create_project("project", "tester", "Preparation audit")
        self.ref = DatasetRef(project_id="project", dataset_id="dataset", version_id="source")
        self.source = "Name,Amount\n Alice ,10\nBob,20\nBob,20\n".encode("utf-8")
        self.store.save_dataset(self.ref, "people.csv", hashlib.sha256(self.source).hexdigest(), self.source)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_trim_records_each_changed_cell_and_preserves_original_source(self):
        result = DatasetPreparer(self.store).prepare(
            self.ref, [PreparationAction(kind="trim_text", columns=["Name"])], "tester")
        child = self.store.get_dataset(result["ref"])
        operation = child["operations"][0]

        self.assertEqual(child["content"], b"Name,Amount\nAlice,10\nBob,20\nBob,20\n")
        self.assertEqual(child["original_content"], self.source)
        self.assertEqual(operation["affected_cells"], 1)
        self.assertTrue(operation["reason"].startswith("Uniformiser les valeurs"))
        self.assertEqual(operation["changes"], [{
            "row_number": 2, "column": "Name", "before": " Alice ", "after": "Alice",
            "duplicate_of_row": None, "values": {},
        }])

    def test_duplicate_removal_records_removed_row_and_kept_row(self):
        result = DatasetPreparer(self.store).prepare(
            self.ref, [PreparationAction(kind="remove_exact_duplicates")], "tester")
        child = self.store.get_dataset(result["ref"])
        operation = child["operations"][0]

        self.assertEqual(child["content"], b"Name,Amount\n Alice ,10\nBob,20\n")
        self.assertEqual(operation["rows_before"], 3)
        self.assertEqual(operation["rows_after"], 2)
        self.assertEqual(operation["changes"][0]["row_number"], 4)
        self.assertEqual(operation["changes"][0]["duplicate_of_row"], 3)
        self.assertEqual(operation["changes"][0]["values"], {"Name": "Bob", "Amount": "20"})
        self.assertEqual(child["original_content"], self.source)


if __name__ == "__main__":
    unittest.main()
