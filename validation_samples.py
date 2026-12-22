"""Generate Korean synthetic business documents in several file formats."""
import argparse
import json
from pathlib import Path

CASES = [
    ("영수증", "주차장 이용료 정산", "차량 주차료 7,500원. 신용카드 승인번호 842910, 결제 완료."),
    ("영수증", "택시 이용 영수증", "한빛택시 운임 18,200원. 카드 승인번호 438912, 결제 완료."),
    ("영수증", "택배 발송 매출전표", "운송장 9123, 운임 4,800원. 현금영수증 발급 완료."),
    ("영수증", "회의 식대 결제 내역", "식당 결제 금액 63,000원. 카드 승인 325871, 결제 완료."),
    ("계약서", "정보보호 비밀유지 약정", "정보 수령자는 제공자의 자료를 공개하지 않을 의무가 있다. 양 당사자는 약정에 동의하고 서명한다."),
    ("계약서", "시설 관리 용역 계약서", "발주자와 수탁자는 월 점검 의무와 지급 조건에 합의하고 서명한다."),
    ("계약서", "물품 공급 협약서", "양 당사자는 납기와 품질 보증 의무를 정하고 서명한다."),
    ("계약서", "임대차 약정", "임대인과 임차자는 보증금과 사용 기간에 합의한다. 양측 서명란."),
    ("취업", "구매 담당 채용 지원서", "지원자 박하늘. 학력 및 경력과 자기소개를 기재합니다."),
    ("취업", "경력 이력서", "지원 직무는 회계입니다. 이전 회사의 경력과 자격을 정리했습니다."),
    ("취업", "채용 면접 평가표", "지원자 면접 결과와 직무 역량 평가 점수를 기록합니다."),
    ("취업", "입사 지원 동기", "지원자는 물류 운영 직무에 지원합니다. 관련 경력 3년."),
    ("학습", "회계 기초 학습 노트", "차변과 대변 개념을 복습합니다. 연습 문제에서 분개를 작성하세요."),
    ("학습", "SQL 실습 기록", "학습 목표는 조인을 이해하는 것입니다. 수업에서 예제를 실습합니다."),
    ("학습", "신입 교육 자료", "보안 교육의 학습 목표와 연습 문제를 정리했습니다."),
    ("학습", "통계 수업 자료", "확률 개념 설명과 복습 문제를 포함합니다. 수업 후 풀이를 기록합니다."),
    ("업무자료", "계약 검토 회의록", "법무팀이 공급 계약 수정 의견을 논의했습니다. 담당자별 후속 업무를 정합니다."),
    ("업무자료", "프로젝트 운영 보고", "고객 요청 처리 현황과 업무 일정 변경 사항을 운영팀에 공유합니다."),
    ("업무자료", "분기 사업 예산 계획", "사업 목표와 예상 비용을 정리합니다. 아직 결제는 없습니다."),
    ("업무자료", "고객 대응 업무 보고", "고객 문의 12건의 처리 현황과 부서별 후속 일정을 정리합니다."),
    ("기타 문서", "가족 여행 일정", "가족과 주말 바닷가에 갑니다. 개인 준비물과 기차 시간을 적었습니다."),
    ("기타 문서", "개인 취미 기록", "집에서 화분을 분갈이했습니다. 다음 주 물 주기를 확인합니다."),
    ("기타 문서", "개인 일상 메모", "친구들과 주말에 산책했습니다. 다음 모임 장소를 정했습니다."),
    ("기타 문서", "가정 생활 목록", "집에서 가족 식사를 준비합니다. 냉장고에 남은 채소를 확인합니다."),
]

HOLDOUT = [
    ("영수증", "법인 차량 통행료 납부", "고속도로 이용 금액 3,400원. 카드 승인번호 903211, 결제 완료."),
    ("계약서", "창고 임대차 약정", "임대인과 임차자는 사용 기간에 합의하며 양 당사자가 서명한다."),
    ("취업", "물류 운영 이력서", "지원자 경력 4년과 보유 자격 및 학력을 기재합니다."),
    ("학습", "통계 학습 노트", "학습 목표는 표본의 개념 이해입니다. 연습 문제를 풉니다."),
    ("업무자료", "운영 회의록", "프로젝트 담당 부서별 업무와 후속 일정을 정했습니다."),
    ("기타 문서", "개인 취미 기록", "집에서 친구들과 정원을 꾸몄습니다. 주말에 화분을 옮깁니다."),
    ("업무자료", "계약 검토 회의록", "계약 의무 조항의 수정 의견을 논의했습니다. 담당자별 후속 업무를 정합니다."),
    ("영수증", "렌터카 결제 내역", "차량 이용료 68,000원, 카드 승인번호 203448. 결제 완료."),
    ("계약서", "자료 제공 비밀유지 약정", "정보 수령자는 자료를 보호할 의무가 있다. 양 당사자는 동의하고 서명한다."),
    ("취업", "개발 직무 채용 지원서", "지원자 학력과 이전 회사의 개발 경력을 기록합니다."),
    ("학습", "회계 실습 기록", "수업에서 분개 개념을 복습했습니다. 연습 문제를 풉니다."),
    ("기타 문서", "가족 여행 일정", "가족과 개인 여행을 떠납니다. 주말 기차 시간과 준비물을 확인합니다."),
]


def generate(root, holdout=False):
    root.mkdir(parents=True, exist_ok=False)
    folder = root / "documents"; folder.mkdir()
    labels = {}
    for index, (category, title, body) in enumerate(HOLDOUT if holdout else CASES):
        suffix = (".txt", ".docx", ".xlsx", ".pdf")[index % 4]
        path = folder / f"{index+1:02}_{title}{suffix}"
        if suffix == ".txt":
            path.write_text(title + "\n" + body, encoding="utf-8")
        elif suffix == ".docx":
            from docx import Document
            doc = Document(); doc.add_paragraph(title); doc.add_paragraph(body); doc.save(path)
        elif suffix == ".xlsx":
            from openpyxl import Workbook
            book = Workbook(); book.active.append([title]); book.active.append([body]); book.save(path); book.close()
        else:
            import pymupdf
            with pymupdf.open() as pdf:
                page = pdf.new_page()
                page.insert_text((40, 60), title, fontname="korea", fontsize=14)
                page.insert_text((40, 90), body, fontname="korea", fontsize=10)
                pdf.save(path)
        labels[str(path.resolve())] = category
    (root / "labels.json").write_text(json.dumps(labels, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--folder", required=True, type=Path)
    parser.add_argument("--holdout", action="store_true")
    args = parser.parse_args()
    generate(args.folder, args.holdout)
