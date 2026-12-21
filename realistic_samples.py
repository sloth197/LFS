"""50 fictional workplace documents for a local classification exercise."""
import argparse
import json
import random
from pathlib import Path

# Titles and content are authored separately from the classifier's rules.
CASES = {
    "영수증": [
        ("출장 택시 이용 내역", "동문역에서 물류센터까지 이동했습니다. 한빛택시 카드 승인번호 381204, 결제액 24,600원. 5월 8일 18시 32분 승인 완료."),
        ("회의실 대관 결제 확인", "마루공간 3층 회의실 이용료 88,000원을 법인카드로 결제했습니다. 매출전표 번호 720518, 승인 시각 10:24."),
        ("사무용품 구매 전표", "새봄문구에서 복사용지 5박스와 펜을 구매했습니다. 공급가 32,000원, 부가세 3,200원, 카드 결제 완료."),
        ("우편 발송 납부 확인", "등기 12건 접수 비용 18,000원 현금 수납 완료. 접수처 중앙우편취급소, 거래번호 504731."),
        ("교육장 주차비 정산", "주차장 이용 4시간, 결제 금액 8,000원. 카드 승인 603921, 6월 14일 16:05 결제 완료."),
        ("행사 식대 영수 내역", "늘봄식당 식사 6인분 96,000원. 카드 매출전표에 승인번호 451120과 결제 완료 시각 12:17이 표시되어 있습니다."),
        ("클라우드 사용료 납부", "5월 저장공간 사용료 14,300원 납부가 완료되었습니다. 거래 식별번호 PAY-73021, 결제 수단 법인카드."),
        ("택배 접수 결제 전표", "동림택배 운송장 4건 접수, 총 15,200원. 카드 승인번호 902134로 결제 완료했습니다."),
    ],
    "계약서": [
        ("사무실 임대차 계약서", "임대인 가람자산과 임차인 누리상사는 2026년 7월부터 24개월간 사무실을 사용하기로 합의한다. 임차인은 매월 5일 임대료를 지급한다. 양 당사자는 아래 조건에 동의하고 서명한다."),
        ("창고 운영 용역 계약서", "발주자와 수탁자는 월별 재고 실사와 보관 업무를 수행하기로 합의한다. 수탁자는 분실 사고를 통지할 의무를 부담하며 발주자는 검수 후 대금을 지급한다."),
        ("장비 공급 약정서", "공급자는 12대 장비를 9월 30일까지 납품한다. 구매자는 검수 완료 후 30일 이내 대금을 지급한다. 양 당사자는 품질 보증 조항에 합의한다."),
        ("시스템 유지보수 계약서", "위탁자와 수탁자는 장애 대응 범위와 월 정액을 정한다. 수탁자는 업무일 기준 4시간 이내 접수 사실을 통지할 의무가 있다. 양측이 서명한다."),
        ("광고 집행 계약서", "광고주와 대행사는 8주간의 캠페인 운영에 합의한다. 대행사는 주간 결과를 제출하고 광고주는 검수 후 약정 금액을 지급한다."),
        ("장비 임대 계약서", "임대인과 임차인은 측정기 3대의 사용 기간을 정한다. 임차인은 파손 시 수리 비용을 부담하고 임대인은 정상 장비를 인도한다."),
        ("비밀유지 약정서", "정보 제공자와 수령자는 비공개 자료의 사용 목적에 합의한다. 수령자는 제삼자에게 공개하지 않을 의무를 지며 계약 종료 후에도 이를 준수한다."),
        ("물류 위탁 협약서", "양 당사자는 배송 처리와 사고 보고 절차에 합의한다. 위탁자는 월별 실적을 확인하고 수탁자는 정해진 기한에 청구한다."),
    ],
    "취업": [
        ("구매 담당 입사 지원서", "지원자는 제조업 구매 업무 4년 경력을 보유했습니다. 공급사 평가 경험과 입사 후 개선 목표를 기재했습니다. 채용 지원 직무는 구매 기획입니다."),
        ("운영직 면접 평가표", "면접 지원자의 장애 대응 경험과 협업 사례를 평가했습니다. 채용 평가 결과는 다음 전형 검토이며 평가자는 추가 질문을 남겼습니다."),
        ("경력 이력서", "지원 직무는 품질 관리입니다. 이전 회사에서 수입 검사와 불량 원인 분석을 담당했습니다. 입사 지원을 위해 프로젝트 경력을 정리했습니다."),
        ("신입 채용 지원 동기", "지원자는 물류 데이터 분석 경험을 바탕으로 입사하고자 합니다. 지원 직무에 필요한 역량과 향후 성장 계획을 작성했습니다."),
        ("채용 면접 질문 기록", "지원자에게 고객 응대 사례와 갈등 조정 경험을 질문했습니다. 면접 평가 의견은 의사소통 역량 추가 확인입니다."),
        ("입사 지원 포트폴리오", "채용 지원을 위해 진행한 디자인 프로젝트 3건의 역할과 결과를 정리했습니다. 지원자 경력과 작업 과정이 포함됩니다."),
        ("경력직 지원서", "지원자 경력은 물류 운영 5년입니다. 입사 지원 직무와 관련된 재고 개선 사례를 기재했습니다."),
        ("면접 전형 결과", "채용 지원자 면접 결과를 기록했습니다. 직무 이해도는 양호하며 후속 면접에서 협업 경험을 확인합니다."),
    ],
    "학습": [
        ("재고관리 교육 교안", "학습 목표는 안전재고 개념을 이해하는 것입니다. 평균 수요와 조달 기간을 이용한 연습 문제를 풀고 풀이 과정을 비교합니다."),
        ("SQL 실습 기록", "수업에서 주문 테이블과 고객 테이블을 연결했습니다. 연습 문제는 INNER JOIN과 LEFT JOIN 결과를 비교하는 것입니다."),
        ("회계 기초 강의 노트", "차변과 대변의 개념을 학습했습니다. 강의 예제를 이용해 현금 거래의 분개 연습 문제를 풉니다."),
        ("보안 교육 자료", "신규 직원 수업 자료입니다. 학습 목표는 의심 메일의 특징을 이해하고 사례별 연습 문제를 해결하는 것입니다."),
        ("프로젝트 일정 학습 노트", "간트 차트와 주공정 개념을 공부했습니다. 수업 예제에서 선행 작업을 표시하고 연습 문제를 풉니다."),
        ("품질 통계 실습 기록", "표준편차 계산 방법을 학습했습니다. 강의에서 제공한 측정값으로 관리도를 그리는 연습을 합니다."),
        ("개인정보 교육 자료", "교육 자료의 학습 목표는 최소 수집 원칙을 이해하는 것입니다. 사례별로 불필요한 항목을 찾는 연습 문제를 제시합니다."),
        ("엑셀 함수 수업 기록", "수업에서 SUMIFS와 XLOOKUP 개념을 익혔습니다. 연습 문제로 부서별 집계표를 작성했습니다."),
    ],
    "업무자료": [
        ("계약 검토 회의록", "법무팀과 공급 계약 수정 의견을 논의했습니다. 손해배상 조항은 추가 검토하기로 했으며 담당 부서는 다음 주까지 의견을 제출합니다. 최종 계약 본문은 별도 확정합니다."),
        ("6월 운영 현황 보고", "물류 프로젝트 출고율은 96.2%입니다. 지연 원인은 재고 위치 오류이며 운영팀은 다음 주 실사 일정을 조정합니다."),
        ("하반기 사업 예산 계획", "부서별 예상 비용과 프로젝트 일정을 정리했습니다. 장비 교체비 1,200만원은 추정치이며 실제 결제는 발생하지 않았습니다."),
        ("고객 문의 처리 보고", "고객 문의 38건 중 34건을 처리했습니다. 미해결 4건은 배송팀과 협의하며 담당자별 후속 일정을 공유합니다."),
        ("장비 구매 견적 검토", "공급사 두 곳의 견적을 비교했습니다. 예상 비용과 납기 차이를 구매팀에 보고합니다. 발주와 결제는 아직 승인되지 않았습니다."),
        ("채용 행사 운영 회의록", "행사 장소와 안내 인력 배치에 관해 논의했습니다. 운영팀이 프로젝트 일정과 예산을 재확인합니다. 지원자 평가 자료는 별도 관리합니다."),
        ("월간 서비스 장애 보고", "서비스 장애 2건의 원인과 복구 시간을 정리했습니다. 담당 부서는 재발 방지 과제를 다음 분기 계획에 반영합니다."),
        ("물류 위탁사 검토 보고", "기존 물류사의 납기와 사고 대응 지표를 검토했습니다. 계약 조건 변경 의견을 법무팀에 전달하고 사업 일정에 반영합니다."),
        ("신제품 출시 일정표", "개발과 영업 부서의 프로젝트 일정을 정리했습니다. 검수 지연 위험과 고객 안내 시점을 다음 회의에서 확인합니다."),
        ("출장 경비 예산 검토", "분기 출장 계획의 예상 교통비와 숙박비를 비교했습니다. 부서별 비용 한도를 검토 중이며 결제 증빙은 첨부되지 않았습니다."),
    ],
    "기타 문서": [
        ("베란다 화분 관리 메모", "집에서 키우는 화분 두 개의 흙 상태를 확인했습니다. 개인 일상 기록으로 다음 물 주기는 일요일에 확인할 예정입니다."),
        ("가족 여행 준비", "가족과 바닷가에 갈 기차 시간을 비교했습니다. 개인 여행 준비물과 숙소 근처 산책 장소를 적었습니다."),
        ("주말 장보기 목록", "가족 식사에 쓸 우유와 채소를 살 예정입니다. 냉장고에 남은 재료를 확인했고 아직 구매하지 않았습니다."),
        ("독서 모임 약속", "친구들과 개인 모임에서 소설을 나누어 읽기로 했습니다. 집 근처 카페에서 만날 시간과 준비물을 정했습니다."),
        ("집안 가전 사용 메모", "집에서 사용하는 청소기의 필터를 세척했습니다. 다음 청소 예정일을 개인 일상 달력에 적었습니다."),
        ("개인 산책 경로", "주말에 집 근처 강변을 걸었습니다. 쉬었던 장소와 돌아오는 길을 개인 일상 메모에 남겼습니다."),
        ("반려동물 식사 기록", "집에서 키우는 고양이가 저녁에 사료를 먹었습니다. 개인 일상 기록으로 내일 먹이 시간을 적었습니다."),
        ("취미 사진 정리", "개인 취미로 찍은 공원 사진을 날짜별로 정리했습니다. 친구들과 다음 촬영 장소를 정할 예정입니다."),
    ],
}


def write_document(path, title, body, index, scanned=False):
    from io import BytesIO
    from docx import Document
    import openpyxl
    import pymupdf
    reference = f"REF-26-{index:04d}"
    lines = [title, f"관리번호 {reference}  |  작성일 2026-{5 + index % 3:02d}-{1 + index % 27:02d}",
             "1. 목적 및 확인 사항", body, "2. 후속 확인", "관련 내역을 확인하고 변경 사항은 별도로 기록합니다."]
    if path.suffix == ".docx":
        doc = Document(); doc.add_heading(title, 0)
        for line in lines[1:]: doc.add_paragraph(line)
        table = doc.add_table(rows=2, cols=2)
        for row, values in zip(table.rows, [("관리번호", "상태"), (reference, "확인")]):
            for cell, value in zip(row.cells, values): cell.text = value
        doc.save(path)
    elif path.suffix == ".xlsx":
        book = openpyxl.Workbook(); sheet = book.active; sheet.title = "요약"
        for line in lines: sheet.append([line])
        detail = book.create_sheet("확인 내역"); detail.append(["관리번호", "상태"]); detail.append([reference, "확인"])
        sheet.column_dimensions["A"].width = 90; book.save(path); book.close()
    elif path.suffix == ".pdf":
        with pymupdf.open() as pdf:
            page = pdf.new_page()
            if scanned:
                from PIL import Image, ImageDraw, ImageFont
                import textwrap
                image = Image.new("RGB", (1600, 2100), "white")
                draw = ImageDraw.Draw(image)
                import os
                font = ImageFont.truetype(str(Path(os.environ["WINDIR"]) / "Fonts" / "malgun.ttf"), 32)
                y = 80
                for line in lines:
                    for segment in textwrap.wrap(line, 38):
                        draw.text((65, y), segment, font=font, fill="black"); y += 48
                buf = BytesIO(); image.save(buf, format="PNG")
                page.insert_image(page.rect, stream=buf.getvalue())
            else:
                page.insert_textbox(pymupdf.Rect(36, 36, 550, 800), "\n".join(lines),
                                    fontname="korea", fontsize=11)
            pdf.save(path)
    else:
        with path.open("x", encoding="utf-8") as stream: stream.write("\n".join(lines))


def generate(folder, labels_path):
    if labels_path.exists(): raise FileExistsError(labels_path)
    folder.mkdir(parents=True, exist_ok=False)
    cases = [(category, title, body) for category, items in CASES.items() for title, body in items]
    random.Random(4817).shuffle(cases)
    labels = {}
    extensions = [".docx", ".xlsx", ".pdf", ".txt", ".md"]
    for index, (category, title, body) in enumerate(cases, 1):
        ext = ".pdf" if index in (8, 33) else extensions[(index - 1) % 5]
        path = folder / f"{index:02d}_{title}{ext}"
        write_document(path, title, body, index, scanned=index in (8, 33))
        labels[str(path.resolve())] = category
    labels_path.parent.mkdir(parents=True, exist_ok=True)
    with labels_path.open("x", encoding="utf-8") as stream: json.dump(labels, stream, ensure_ascii=False, indent=2)
    return len(labels)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--labels", type=Path, required=True)
    args = parser.parse_args()
    print(generate(args.folder, args.labels))
