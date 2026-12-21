import tempfile
import unittest
import shutil
from pathlib import Path

import openpyxl
import pymupdf
from PIL import Image, ImageDraw, ImageFont

from main import extract_text, ocr_pdf, unique_path


class SmokeTests(unittest.TestCase):
    def test_xlsx_extraction(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.xlsx"
            book = openpyxl.Workbook()
            book.active["A1"] = "receipt payment 35000"
            book.save(path)
            self.assertIn("35000", extract_text(path))

    def test_ocr_image_pdf(self):
        import pytesseract
        executable = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
        if executable.exists():
            pytesseract.pytesseract.tesseract_cmd = str(executable)
        elif not shutil.which("tesseract"):
            self.skipTest("Tesseract가 설치되지 않았습니다.")
        if not {"kor", "eng"}.issubset(pytesseract.get_languages(config="")):
            self.skipTest("Tesseract kor/eng 언어 데이터가 필요합니다.")
        with tempfile.TemporaryDirectory() as folder:
            image_path = Path(folder) / "page.png"
            pdf_path = Path(folder) / "scan.pdf"
            image = Image.new("RGB", (1000, 300), "white")
            ImageDraw.Draw(image).text((40, 100), "RECEIPT PAYMENT 35000", fill="black")
            image.save(image_path)
            document = pymupdf.open()
            page = document.new_page(width=1000, height=300)
            page.insert_image(page.rect, filename=str(image_path))
            document.save(pdf_path)
            self.assertIn("RECEIPT", ocr_pdf(pdf_path).upper())

    def test_duplicate_path(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "report.txt"
            path.write_text("one", encoding="utf-8")
            self.assertEqual(unique_path(path).name, "report (1).txt")

    def test_korean_ocr_pdf(self):
        import pytesseract
        executable = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
        font_path = Path(r"C:\Windows\Fonts\malgun.ttf")
        if executable.exists():
            pytesseract.pytesseract.tesseract_cmd = str(executable)
        elif not shutil.which("tesseract"):
            self.skipTest("Tesseract가 설치되지 않았습니다.")
        if not font_path.exists() or not {"kor", "eng"}.issubset(pytesseract.get_languages(config="")):
            self.skipTest("한글 글꼴과 kor/eng 언어 데이터가 필요합니다.")
        with tempfile.TemporaryDirectory() as folder:
            image_path = Path(folder) / "korean.png"
            pdf_path = Path(folder) / "korean.pdf"
            image = Image.new("RGB", (1600, 300), "white")
            ImageDraw.Draw(image).text((60, 90), "영수증 결제 35000원", font=ImageFont.truetype(str(font_path), 72), fill="black")
            image.save(image_path)
            with pymupdf.open() as document:
                page = document.new_page(width=1600, height=300)
                page.insert_image(page.rect, filename=str(image_path))
                document.save(pdf_path)
            self.assertIn("35000", ocr_pdf(pdf_path))


if __name__ == "__main__":
    unittest.main()
