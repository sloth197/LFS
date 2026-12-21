"""Generate fictional, structured Korean documents for a held out LFS evaluation."""
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path
import argparse
import json

CASES = {
    "영수증": [
        ("출장 교통비 정산", "결제 승인", "철도 운임과 예약 수수료를 카드로 결제했습니다.", "승차권 운임", "예약 수수료"),
        ("사무용품 구매 증빙", "카드 매출전표", "사무용 소모품을 구매하고 현장에서 결제를 완료했습니다.", "복사용지", "토너"),
        ("회의 식비 증빙", "현금영수증", "회의 식사 비용의 결제 내역을 확인합니다.", "식사", "음료"),
        ("택시 이용 내역", "결제 영수증", "출장지 이동 운임에 대한 카드 승인 내역입니다.", "기본 운임", "추가 운임"),
        ("배송비 지급 증빙", "전자 영수증", "배송 서비스 이용료를 결제했습니다.", "배송료", "포장료"),
    ],
    "계약서": [
        ("시스템 유지보수 계약", "유지보수 용역 계약서", "발주자와 수행자는 월별 점검과 장애 대응 의무에 합의합니다.", "정기 점검", "장애 대응"),
        ("물품 공급 계약", "물품 공급 계약서", "공급자와 구매자는 납품 기한과 검수 조건에 합의합니다.", "납품 조건", "검수 조건"),
        ("사무실 임대 계약", "임대차 계약서", "임대인과 임차인은 사용 기간과 보증금 지급 의무에 합의합니다.", "시설 사용", "보증금"),
        ("콘텐츠 제작 계약", "제작 용역 계약서", "의뢰인과 제작자는 결과물의 납품 및 수정 범위를 합의합니다.", "제작 범위", "수정 횟수"),
        ("교육 운영 계약", "교육 위탁 계약서", "위탁자와 수탁자는 교육 제공 조건과 대금 지급 의무를 정합니다.", "교육 일정", "대금 지급"),
    ],
    "취업": [
        ("데이터 분석 채용 지원", "입사 지원서", "지원자는 분석 직무 지원 동기와 수행 프로젝트를 기재합니다.", "지원 동기", "프로젝트 경험"),
        ("운영 직무 면접 준비", "채용 면접 기록", "지원자의 면접 질문과 답변 및 채용 전형 결과를 정리합니다.", "면접 질문", "답변 기록"),
        ("경력 채용 제출 자료", "경력 이력서", "지원자의 경력 기간과 직무 역량을 정리한 채용 제출 자료입니다.", "경력 요약", "보유 기술"),
        ("신입 채용 지원", "채용 지원서", "입사 희망 직무와 자기소개 및 지원 요건을 정리합니다.", "희망 직무", "자기소개"),
        ("채용 전형 평가", "지원자 면접 평가표", "채용 면접에서 확인한 역량과 후속 전형 여부를 기록합니다.", "역량 평가", "전형 의견"),
    ],
    "학습": [
        ("데이터 분석 교육 노트", "교육 학습 자료", "학습 목표는 평균과 분산을 이해하고 연습 문제를 푸는 것입니다.", "개념 설명", "연습 문제"),
        ("파이썬 실습 기록", "프로그래밍 학습 노트", "반복문과 함수의 사용법을 배우고 예제 코드를 실습합니다.", "실습 목표", "복습 문제"),
        ("회계 기초 수업", "회계 교육 자료", "차변과 대변의 개념을 학습하고 분개 연습을 풉니다.", "수업 내용", "연습 문제"),
        ("외국어 공부 기록", "언어 학습 기록", "어휘와 문법을 복습하고 다음 수업의 학습 목표를 정합니다.", "어휘 복습", "문법 연습"),
        ("통계 교육 과정", "통계 학습 교안", "확률 분포의 개념 설명과 계산 연습을 포함한 수업 자료입니다.", "개념 설명", "계산 연습"),
    ],
    "업무자료": [
        ("서비스 운영 주간 보고", "업무 진행 보고서", "팀별 진행 상황과 고객 요청 및 다음 주 업무 계획을 공유합니다.", "진행 현황", "후속 업무"),
        ("프로젝트 협의 회의록", "회의 결과", "참석 부서의 논의 사항과 담당자별 실행 일정 및 결정을 기록합니다.", "논의 사항", "담당 업무"),
        ("분기 사업 계획", "사업 운영 계획서", "사업 목표와 예산 계획 및 프로젝트 위험 요인을 검토합니다.", "사업 목표", "위험 요인"),
        ("계약 검토 회의", "내부 업무 회의록", "계약 초안의 검토 의견을 공유하고 담당자별 후속 업무를 정합니다.", "검토 의견", "후속 일정"),
        ("고객 요청 현황", "업무 보고 자료", "고객 요청 처리 현황과 개선 과제 및 담당 부서의 일정을 정리합니다.", "요청 현황", "개선 과제"),
    ],
    "기타 문서": [
        ("가족 여행 일정", "개인 여행 메모", "가족과 주말 여행을 가기 위한 방문 장소와 개인 준비물을 적었습니다.", "방문 장소", "개인 준비물"),
        ("베란다 화분 기록", "개인 취미 기록", "집에서 키우는 화분의 물 주기와 잎 상태를 관찰한 메모입니다.", "물 주기", "잎 상태"),
        ("가전 사용 메모", "가정 생활 기록", "집에서 사용하는 가전의 청소 주기와 보관 방법을 기록했습니다.", "청소 주기", "보관 방법"),
        ("주말 산책 경로", "개인 일상 메모", "주말에 걸었던 산책 경로와 들른 장소를 기록합니다.", "산책 경로", "방문 장소"),
        ("독서 모임 약속", "개인 모임 안내", "친구들과 책을 나누어 읽고 만날 장소와 준비물을 정합니다.", "모임 장소", "준비물"),
    ],
}

ITEMS = ["기본 항목", "추가 항목", "확인 항목", "변경 항목", "보완 항목", "정산 항목"]


def sections(category, n):
    title, kind, purpose, first, second = CASES[category][n % 5]
    day = date(2026, 1, 1) + timedelta(days=n * 5 + list(CASES).index(category))
    amount = 18000 + n * 1730
    ref = f"R{list(CASES).index(category)+1}-{n+1:03d}"
    lines = [f"{title} | {kind}", f"관리번호 {ref} / 작성일 {day.isoformat()}",
             f"대상: 예시사업부 {n % 7 + 1}팀 / 담당 구분: 담당자 {n % 9 + 1}",
             "1. 작성 목적", purpose,
             f"2. 주요 내역", f"{first}: 기준 금액 {amount:,}원, 확인일 {day.isoformat()}.",
             f"{second}: {n % 4 + 1}건을 확인했으며 관련 자료를 대조했습니다.",
             "3. 세부 확인", "항목별 내용과 확인 결과를 아래와 같이 정리했습니다."]
    # Some documents exceed the original 6,000 character input limit.
    count = 95 if n % 10 == 0 else 8 + n % 9
    for j in range(count):
        lines.append(f"{j+1:03d}. {ITEMS[j % len(ITEMS)]} {ref}-{j+1:02d}: "
                     f"{first} 관련 수량 {j % 7 + 1}, 금액 {amount + j*310:,}원. "
                     f"{second} 상태는 {'확인 완료' if j % 3 else '추가 확인'}입니다.")
    notes = [
        "첨부된 견적은 참고 자료이며 실제 결제 승인 내역과 구분했습니다.",
        "계약 검토 회의에서 제안한 내용은 담당자가 후속 확인할 예정입니다.",
        "관련 교육 일정은 별도 안내에 따라 확인합니다.",
    ]
    lines += ["4. 참고 사항", notes[n % 3],
              f"5. 마무리 및 확인", f"{kind}의 핵심 내용은 {purpose}"]
    return lines


def pdf_text(pdf, lines):
    import pymupdf
    for start in range(0, len(lines), 20):
        page = pdf.new_page()
        page.insert_textbox(pymupdf.Rect(36, 36, 560, 805), "\n".join(lines[start:start+20]),
                            fontname="korea", fontsize=10)


def pdf_image(pdf, lines):
    import pymupdf
    from PIL import Image, ImageDraw, ImageFont
    font = ImageFont.truetype(r"C:\Windows\Fonts\malgun.ttf", 28)
    image = Image.new("RGB", (1600, 2100), "white")
    draw = ImageDraw.Draw(image)
    import textwrap
    y = 60
    for line in lines[:12]:
        for part in textwrap.wrap(line, width=43):
            if y > 2000: break
            draw.text((55, y), part, font=font, fill="black"); y += 39
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    page = pdf.new_page()
    page.insert_image(page.rect, stream=buffer.getvalue())


def generate(folder, labels_path):
    from docx import Document
    import openpyxl
    import pymupdf
    folder.mkdir(parents=True, exist_ok=True)
    if any(folder.iterdir()): raise ValueError("대상 폴더가 비어 있어야 합니다.")
    labels = {}
    formats = [".txt", ".md", ".docx", ".xlsx", ".pdf"]
    for n in range(50):
        for c, category in enumerate(CASES):
            index = n * len(CASES) + c + 1
            ext = formats[n % len(formats)]
            path = folder / f"문서_{index:03d}{ext}"
            lines = sections(category, n)
            with path.open("xb") as output:
                if ext in {".txt", ".md"}:
                    output.write("\n".join(lines).encode("utf-8"))
                elif ext == ".docx":
                    doc = Document()
                    doc.add_heading(lines[0], 0)
                    for line in lines[1:]: doc.add_paragraph(line)
                    table = doc.add_table(rows=2, cols=2)
                    table.cell(0, 0).text = "확인 항목"; table.cell(0, 1).text = "상태"
                    table.cell(1, 0).text = lines[6]; table.cell(1, 1).text = "확인 완료"
                    doc.save(output)
                elif ext == ".xlsx":
                    book = openpyxl.Workbook()
                    sheet = book.active; sheet.title = "요약"
                    for line in lines[:10]: sheet.append([line])
                    detail = book.create_sheet("세부 내역")
                    for i, line in enumerate(lines[10:], 1): detail.append([i, line])
                    book.save(output); book.close()
                else:
                    with pymupdf.open() as pdf:
                        if n % 15 == 4:
                            pdf_image(pdf, lines)
                        elif n % 15 == 9:
                            pdf_text(pdf, lines[:18]); pdf_image(pdf, lines[18:] or lines)
                        else: pdf_text(pdf, lines)
                        output.write(pdf.tobytes())
            labels[str(path.resolve())] = category
    labels_path.parent.mkdir(parents=True, exist_ok=True)
    with labels_path.open("x", encoding="utf-8") as stream:
        json.dump(labels, stream, ensure_ascii=False, indent=2)
    return len(labels)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--labels", type=Path, required=True)
    args = parser.parse_args()
    print(f"생성 완료 {generate(args.folder, args.labels)}개")
