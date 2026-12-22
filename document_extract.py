"""PDF extraction with page coverage and OCR quality signals."""
from zipfile import ZipFile


def office_document(path):
    """Extract Office text with explicit coverage warnings. Never evaluate macros or formulas."""
    issues, sections = [], []
    with ZipFile(path) as archive:
        entries = archive.infolist()
        if len(entries) > 10000 or sum(item.file_size for item in entries) > 128 * 1024 * 1024:
            raise ValueError("Office 압축 해제 크기 또는 항목 수 제한 초과")
        names = archive.namelist()
        if any(name.startswith(("word/media/", "xl/media/")) for name in names):
            issues.append("Office 이미지 내용 미분석")
        if any(name.startswith(("word/footnotes", "word/endnotes", "word/comments", "word/embeddings",
                                "xl/embeddings", "xl/externalLinks")) for name in names):
            issues.append("Office 추가 콘텐츠 확인")
    if path.suffix.lower() == ".docx":
        from docx import Document
        doc = Document(path)
        sections.extend(p.text for p in doc.paragraphs)
        sections.extend(cell.text for table in doc.tables for row in table.rows for cell in row.cells)
        for section in doc.sections:
            sections.extend(p.text for part in (section.header, section.footer) for p in part.paragraphs)
        xml = doc.element.xml
        if any(tag in xml for tag in ("w:ins", "w:del", "w:txbxContent", "w:altChunk", "w:drawing")):
            issues.append("Word 개체 또는 변경 내용 확인")
    else:
        import openpyxl
        book = openpyxl.load_workbook(path, read_only=True, data_only=False, keep_links=False)
        try:
            for sheet in book.worksheets:
                sections.append("[시트] " + sheet.title)
                if sheet.sheet_state != "visible": issues.append("숨김 시트 확인")
                if sheet.max_row and sheet.max_column and sheet.max_row * sheet.max_column > 1000000:
                    raise ValueError("Excel 셀 수 제한 초과")
                for row in sheet.iter_rows():
                    if any(cell.data_type == "f" for cell in row):
                        issues.append("Excel 수식 결과 확인")
                    sections.append(" | ".join(str(cell.value) if cell.value is not None else "" for cell in row))
        finally:
            book.close()
    return "\n".join(sections), {"issues": list(dict.fromkeys(issues))}


def pdf_document(path, config, ocr):
    import pymupdf
    pages, issues = [], []
    ocr_pages, failed_pages, skipped_pages, low_quality = [], [], [], []
    limit = max(0, int(config.get("ocr_max_pages", 5)))
    with pymupdf.open(path) as document:
        total = len(document)
        for index, page in enumerate(document):
            native = page.get_text()
            area = max(1, page.rect.width * page.rect.height)
            image_area = sum(max(0, (pymupdf.Rect(info["bbox"]) & page.rect).get_area())
                             for info in page.get_image_info())
            needs_ocr = not native.strip() or image_area / area >= .35
            if needs_ocr:
                if not config.get("ocr_enabled", True) or len(ocr_pages) + len(failed_pages) >= limit:
                    skipped_pages.append(index + 1)
                else:
                    try:
                        result = ocr(path, config, [index], indexed=True)[0][1]
                        if result.strip():
                            if len(result.strip()) < 20: low_quality.append(index + 1)
                            if native.strip() and native.strip() not in result:
                                native = native + "\n" + result
                            elif len(result.strip()) >= len(native.strip()): native = result
                            ocr_pages.append(index + 1)
                        else: failed_pages.append(index + 1)
                    except (OSError, RuntimeError, ValueError, ImportError, IndexError):
                        failed_pages.append(index + 1)
            pages.append(native)
    if failed_pages: issues.append("OCR 실패 페이지")
    if skipped_pages: issues.append("OCR 미처리 페이지")
    if low_quality: issues.append("OCR 인식 품질 확인")
    if ocr_pages: issues.append("OCR 원문 대조 필요")
    if not any(p.strip() for p in pages): issues.append("본문 추출 부족")
    return "\n".join(pages), {"pages": total, "ocr_pages": ocr_pages, "failed_pages": failed_pages,
                              "skipped_pages": skipped_pages, "low_quality_pages": low_quality, "issues": issues}
