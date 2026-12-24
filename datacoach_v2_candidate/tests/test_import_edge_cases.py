import io
import unittest

from openpyxl import Workbook

from backend.data.inspector import canonicalize_csv
from backend.data.parsers.excel import canonicalize_excel, list_sheet_names


class ImportEdgeCaseTests(unittest.TestCase):
    def workbook_bytes(self, sheets):
        workbook = Workbook()
        first_name, first_rows = sheets[0]
        first = workbook.active
        first.title = first_name
        for row in first_rows:
            first.append(row)
        for name, rows in sheets[1:]:
            sheet = workbook.create_sheet(name)
            for row in rows:
                sheet.append(row)
        output = io.BytesIO()
        workbook.save(output)
        return output.getvalue()

    def test_csv_rejects_duplicate_or_empty_headers_and_ragged_rows(self):
        for source, expected in ((b"a,a\n1,2\n", "identiques"),
                                 (b"a,,c\n1,2,3\n", "nom de colonne vide"),
                                 (b"a,b\n1\n", "incoh\u00e9rent")):
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, expected):
                canonicalize_csv(source)

    def test_excel_uses_selected_header_row_and_preserves_sheet_choice(self):
        raw = self.workbook_bytes([("Prospects", [["Prospects immobiliers"], ["Nom", "Prix"], ["A", 10]])])
        canonical, sheet, header_row = canonicalize_excel("leads.xlsx", raw, "Prospects", 2)
        columns, _, count = canonicalize_csv(canonical, delimiter_hint=",")
        self.assertEqual((sheet, header_row), ("Prospects", 2))
        self.assertEqual(columns, ["Nom", "Prix"])
        self.assertEqual(count, 1)

    def test_excel_requires_sheet_choice_when_multiple_sheets_exist(self):
        raw = self.workbook_bytes([("A", [["x"], [1]]), ("B", [["y"], [2]])])
        with self.assertRaisesRegex(ValueError, "Choisis une feuille"):
            canonicalize_excel("multi.xlsx", raw)

    def test_excel_rejects_out_of_range_header_and_corrupt_workbook(self):
        raw = self.workbook_bytes([("Data", [["x"], [1]])])
        with self.assertRaisesRegex(ValueError, "ligne d’en-tête"):
            canonicalize_excel("data.xlsx", raw, "Data", 0)
        with self.assertRaisesRegex(ValueError, "illisible"):
            list_sheet_names("broken.xlsx", b"not a workbook")

    def test_excel_rejects_header_row_beyond_sheet(self):
        raw = self.workbook_bytes([("Data", [["x"], [1]])])
        with self.assertRaisesRegex(ValueError, "pas de ligne d’en-tête"):
            canonicalize_excel("data.xlsx", raw, "Data", 3)


if __name__ == "__main__":
    unittest.main()
