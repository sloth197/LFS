"""Classification rules and checks shared by the scanner and evaluation tools."""
import re
import math
from collections import Counter

RULES = {
    "영수증": "실제 결제 증빙. 가맹점, 결제 금액, 승인 또는 결제 완료가 근거다. 견적과 예산 계획은 제외한다.",
    "계약서": "당사자가 권리와 의무에 합의하는 계약 본문. 계약 검토 회의록과 계약 언급만 있는 자료는 제외한다.",
    "취업": "채용 지원, 이력서, 면접, 입사 지원 자료. 재직자의 일반 업무 보고는 제외한다.",
    "학습": "교육 목적, 학습 목표, 개념 설명, 연습 문제 또는 수업 기록이 있는 자료. 개인 일상과 취미 기록은 제외한다.",
    "업무자료": "회사나 프로젝트의 업무 보고, 회의록, 사업 계획. 개인 기록과 실제 계약 원본 및 결제 증빙은 제외한다.",
    "기타 문서": "내용은 이해되지만 다른 기준에 해당하지 않는 개인 일상, 여행, 취미 기록 등. 판단 불가 문서는 검토 대상으로 보낸다.",
}


def chunks(text, size=4500, limit=6):
    if size < 100 or limit < 1: raise ValueError("구간 설정이 유효하지 않습니다.")
    parts = [(i, text[i:i+size]) for i in range(0, len(text), size)] or [(0, "")]
    if len(parts) <= limit: return parts, False
    indices = [0] if limit == 1 else [round(i*(len(parts)-1)/(limit-1)) for i in range(limit)]
    return [parts[i] for i in indices], True


def evidence_span(text, quote):
    if not isinstance(quote, str) or len(quote.strip()) < 4: return None
    words = quote.split()
    match = re.search(r"\s+".join(re.escape(word) for word in words), text, re.IGNORECASE)
    return (match.start(), match.end()) if match else None


def rule_conflicts(category, text):
    head = text[:600]
    personal = any(word in head for word in ("개인 취미", "개인 일상", "가족 여행", "집에서", "개인 여행"))
    educational = any(word in head for word in ("학습 목표", "연습 문제", "교육 자료", "학습 노트", "수업 자료", "실습 기록"))
    if personal and category in {"학습", "업무자료"} and not educational:
        return ["개인 기록과 예측 분류가 충돌"]
    if category == "학습" and not educational:
        return ["학습 목적의 명확한 근거 부족"]
    return []


def primary_hint(text):
    """Conservative heading and body agreement. Ambiguous headings yield no hint."""
    heading = next((line.strip() for line in text.splitlines() if line.strip()), "")[:180]
    body = text[:1200]
    rules = [
        ("업무자료", r"계약.{0,12}(검토|회의)|회의록|업무.{0,8}보고|사업.{0,8}계획|운영.{0,8}보고",
         r"담당|업무|회의|프로젝트|사업|후속"),
        ("계약서", r"계약서|계약 본문|임대차 계약", r"당사자|합의|의무|임대인|발주자|공급자|수탁자"),
        ("영수증", r"영수증|전표|결제 승인|결제 증빙|지급 증빙", r"결제|승인|카드|가맹점|지급"),
        ("취업", r"입사 지원서|채용 지원|이력서|채용 면접|면접 평가", r"지원자|채용|면접|입사|경력"),
        ("학습", r"학습 노트|학습 기록|교육 자료|학습 교안|실습 기록|수업 자료", r"학습 목표|연습|실습|복습|수업|개념"),
        ("기타 문서", r"개인 여행|가족 여행|개인 취미|개인 일상|가정 생활|개인 모임",
         r"개인|가족|집에서|친구|주말|화분"),
    ]
    matches = [category for category, title, support in rules
               if re.search(title, heading) and re.search(support, body)]
    payment_title = re.search(r"납부|결제|승인|(?:비|요금|이용|사용료).{0,8}(?:정산|내역|확인)", heading)
    payment_done = re.search(r"카드\s*승인(?:번호)?|승인번호|매출전표|현금\s*수납\s*완료|"
                             r"결제\s*완료|납부(?:가|를)?\s*완료|결제했습니다", body)
    payment_pending = re.search(r"결제\s*예정|납부\s*예정|미승인|미결제|결제되지|결제는\s*아직", body)
    if payment_title and payment_done and not payment_pending:
        matches.append("영수증")
    business = re.search(r"사업(?!부)|회사|법인|프로젝트|고객|부서|발주|매출|운영팀|담당자별", body)
    education = re.search(r"학습|공부|연습 문제|교육 자료|수업|실습|강의", body)
    personal = re.search(r"집에서|가족과|가족 식사|친구들과|개인 모임|개인 여행|개인 취미|개인 일상", body)
    if business or education:
        matches = [category for category in matches if category != "기타 문서"]
    if personal and not business and not education:
        matches.append("기타 문서")
    if (re.search(r"예산 계획|사업 계획|프로젝트 계획|사업 예산|운영 계획", heading)
            and business and re.search(r"예산|비용|일정|목표|계획", body) and not personal):
        matches.append("업무자료")
    # A contract discussion heading describes a meeting, even if it mentions a contract.
    matches = list(dict.fromkeys(matches))
    if len(matches) != 1: return None
    return matches[0]


def combine(parts, sampled, extraction, threshold, allowed_categories=None):
    # Each part is (offset, text, model result). Quotes are checked against that part.
    votes = Counter(result[0] for _, _, result in parts)
    category = max(votes, key=lambda c: (votes[c], sum(r[1] for _, _, r in parts if r[0] == c)))
    confidence = min(r[1] for _, _, r in parts)
    flags, spans = [], []
    if confidence < threshold: flags.append("신뢰도 기준 미달")
    if len(votes) > 1: flags.append("구간별 분류 충돌")
    if sampled: flags.append("전체 구간 중 일부만 분석")
    if extraction.get("issues"): flags.extend(extraction["issues"])
    for offset, text, result in parts:
        span = evidence_span(text, getattr(result, "evidence", None))
        if span is None:
            flags.append("원문에서 확인되지 않는 근거")
        else:
            spans.append([offset + span[0], offset + span[1]])
        if getattr(result, "alternative", None) == result[0]:
            flags.append("후보 분류가 동일함")
        if getattr(result, "uncertain", False):
            flags.append("모델이 판단을 유보함")
        flags.extend(rule_conflicts(result[0], text))
    hint = primary_hint(parts[0][1]) if parts else None
    original_category = category
    heading = next((line.strip() for line in parts[0][1].splitlines() if line.strip()), "") if parts else ""
    if re.search(r"초안|양식|예시|샘플|검토용|참고|첨부|별첨|부록|합본", heading[:180]):
        flags.append("초안·첨부 또는 복합 문서 확인")
    if category != "계약서" and re.search(r"계약서|약정서|협약서", heading[:180]) and not re.search(r"회의|검토|보고", heading[:180]):
        flags.append("계약 문서 가능성 확인")
    if category != "취업" and re.search(r"이력서|입사 지원|채용 지원|면접 평가", heading[:180]):
        flags.append("인사 문서 가능성 확인")
    if hint and (allowed_categories is None or hint in allowed_categories) and hint != category:
        category = hint
        confidence = min(confidence, .89)
        flags.append("제목·본문 기준과 모델 분류 충돌")
        offset = parts[0][1].find(heading)
        spans = [[offset, offset + len(heading)]] if offset >= 0 else []
    flags = list(dict.fromkeys(flags))
    return (category, confidence, "; ".join(flags) if flags else "원문 근거 확인됨",
            {"flags": flags, "evidence_spans": spans, "segments": len(parts),
             "votes": dict(votes), "model_category": original_category, "heading_hint": hint,
             "extraction": extraction})
