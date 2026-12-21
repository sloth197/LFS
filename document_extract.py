"""PDF extraction with page coverage and OCR quality signals."""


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
    if not any(p.strip() for p in pages): issues.append("본문 추출 부족")
    return "\n".join(pages), {"pages": total, "ocr_pages": ocr_pages, "failed_pages": failed_pages,
                              "skipped_pages": skipped_pages, "low_quality_pages": low_quality, "issues": issues}
