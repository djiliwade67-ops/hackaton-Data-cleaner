import io
from pathlib import Path
import unittest

from backend.data.parsers.ocr import tesseract_ready
from backend.data.parsers.documents import canonicalize_image
from backend.data.parsers.pdf import _unique_headers, canonicalize_pdf


class PdfImportTests(unittest.TestCase):
    def make_scanned_table(self, as_pdf=False):
        from PIL import Image, ImageDraw, ImageFont

        image = Image.new("RGB", (1400, 500), "white")
        draw = ImageDraw.Draw(image)
        font = ImageFont.truetype(r"C:\Windows\Fonts\arial.ttf", 42)
        rows = [
            ["Produit", "Prix", "Marche"],
            ["Mil", "250", "Dakar"],
            ["Riz", "400", "Thies"],
            ["Mais", "180", "Kaolack"],
        ]
        positions = [50, 550, 950]
        for row_index, row in enumerate(rows):
            for col_index, value in enumerate(row):
                draw.text((positions[col_index], 45 + row_index * 100), value, fill="black", font=font)
        output = io.BytesIO()
        image.save(output, format="PDF" if as_pdf else "PNG", resolution=150)
        return output.getvalue()

    def test_invalid_pdf_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "PDF invalide"):
            canonicalize_pdf(b"not a pdf")

    def test_pdf_table_headers_are_unique_and_nonempty(self):
        self.assertEqual(_unique_headers(["Prix", "Prix", " "]),
                         ["Prix", "Prix_2", "colonne_3"])

    @unittest.skipUnless(
        tesseract_ready(),
        "Tesseract et son modèle français ne sont pas installés.",
    )
    def test_scanned_pdf_is_ocrd_to_canonical_text_rows(self):
        from PIL import Image, ImageDraw, ImageFont

        image = Image.new("RGB", (1600, 300), "white")
        draw = ImageDraw.Draw(image)
        font = ImageFont.truetype(r"C:\Windows\Fonts\arial.ttf", 42)
        draw.text((30, 90), "Bonjour, ventes en hausse de 42 euros.", fill="black", font=font)
        pdf = io.BytesIO()
        image.save(pdf, format="PDF", resolution=150)

        columns, canonical, count, source_format = canonicalize_pdf(pdf.getvalue())

        self.assertEqual((columns, count, source_format), (["page", "texte"], 1, "pdf_ocr"))
        self.assertIn(b"ventes en hausse de 42 euros", canonical)

    @unittest.skipUnless(tesseract_ready(), "Tesseract et ses modèles français/anglais ne sont pas installés.")
    def test_scanned_image_reconstructs_table_columns(self):
        columns, canonical, count, source_format = canonicalize_image(self.make_scanned_table())
        self.assertEqual((columns, count, source_format), (["Produit", "Prix", "Marche"], 3, "image_ocr"))
        self.assertIn(b"Mil,250,Dakar", canonical)

    @unittest.skipUnless(tesseract_ready(), "Tesseract et ses modèles français/anglais ne sont pas installés.")
    def test_scanned_pdf_reconstructs_table_columns(self):
        columns, canonical, count, source_format = canonicalize_pdf(self.make_scanned_table(as_pdf=True))
        self.assertEqual((columns, count, source_format), (["page", "Produit", "Prix", "Marche"], 3, "pdf_ocr"))
        self.assertIn(b"1,Mil,250,Dakar", canonical)


if __name__ == "__main__":
    unittest.main()
