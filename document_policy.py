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


def category_signals():
    return {
        "계약서": (r"계약서|계약 본문|약정|협약|비밀유지|합의서",
                   r"당사자|갑과 을|양 당사자|제공자|수령자|임대인|발주자|수탁자",
                   r"의무|합의|서명|날인|동의|준수"),
        "영수증": (r"영수증|매출전표|승인번호|카드\s*승인|결제\s*완료|현금영수증",
                   r"[\d,]+\s*원|금액|합계|결제액"),
        "취업": (r"이력서|입사\s*지원|채용\s*지원|채용\s*면접|지원자",
                 r"경력|학력|면접|지원자|채용|자기소개"),
        "학습": (r"학습\s*(목표|노트|기록)|교육\s*자료|수업\s*자료|실습\s*기록|강의",
                 r"연습|실습|개념|복습|학습\s*목표|수업"),
        "업무자료": (r"회의록|업무\s*보고|사업\s*계획|프로젝트\s*(계획|보고)|운영\s*보고|예산\s*계획|"
                   r"변경\s*(묶음|내역|사항|요약)|릴리스\s*노트|배포\s*가이드|개발\s*보고서",
                   r"담당|회의|프로젝트|사업|업무|일정|예산|후속|서버|API|DB|개발|서비스|운영|배포"),
        "기타 문서": (r"개인\s*(여행|취미|일상|모임)|가족\s*여행|가정\s*생활",
                     r"가족|친구|집에서|개인|주말|취미"),
    }


def category_evidence(category, text):
    """Require positive document-purpose signals before automatic completion."""
    patterns = category_signals().get(category)
    if not patterns or not all(re.search(pattern, text) for pattern in patterns):
        return ["분류 목적을 뒷받침하는 근거 부족"]
    if category == "영수증":
        paid = re.search(r"승인번호|카드\s*승인|결제\s*완료|매출전표|현금영수증|납부\s*완료", text)
        pending = re.search(r"미결제|미승인|결제\s*예정|납부\s*예정|결제되지|결제\s*전", text)
        if not paid or pending: return ["실제 결제 완료 여부 확인"]
    if category == "계약서" and re.search(r"계약\s*(검토|회의|보고)|약정\s*(검토|예시)", text[:180]):
        return ["계약 원문과 검토 자료 구분 필요"]
    return []


def rule_spans(category, text):
    """Return exact source spans only when all positive signals are present."""
    if category_evidence(category, text): return []
    patterns = category_signals().get(category, ())
    if category == "영수증":
        patterns = (*patterns, r"승인번호|카드\s*승인|결제\s*완료|매출전표|현금영수증|납부\s*완료")
    return [(match.start(), match.end()) for pattern in patterns
            if (match := re.search(pattern, text))]


def primary_hint(text):
    """Conservative heading and body agreement. Ambiguous headings yield no hint."""
    heading = next((line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("[시트]")), "")[:180]
    body = text[:1200]
    rules = [
        ("업무자료", r"계약.{0,12}(검토|회의)|회의록|업무.{0,8}보고|사업.{0,8}계획|운영.{0,8}보고",
         r"담당|업무|회의|프로젝트|사업|후속"),
        ("업무자료", r"변경\s*(묶음|내역|사항|요약)|릴리스\s*노트|배포\s*가이드|개발\s*보고서",
         r"서버|API|DB|프로젝트|개발|서비스|운영|배포"),
        ("계약서", r"계약서|계약 본문|임대차 계약|비밀유지 약정|임대차 약정|공급 협약", r"당사자|합의|의무|임대인|발주자|공급자|수탁자|수령자"),
        ("영수증", r"영수증|전표|결제 승인|결제 증빙|지급 증빙", r"결제|승인|카드|가맹점|지급|현금영수증 발급"),
        ("취업", r"입사 지원서|채용 지원|이력서|채용 면접|면접 평가", r"지원자|채용|면접|입사|경력"),
        ("학습", r"학습 노트|학습 기록|교육 자료|학습 교안|실습 기록|수업 자료", r"학습 목표|연습|실습|복습|수업|개념"),
        ("기타 문서", r"개인 여행|가족 여행|개인 취미|개인 일상|가정 생활|개인 모임",
         r"개인|가족|집에서|친구|주말|화분"),
    ]
    matches = [category for category, title, support in rules
               if re.search(title, heading) and re.search(support, body)]
    payment_title = re.search(r"납부|결제|승인|(?:비|요금|이용|사용료|주차|출장).{0,12}(?:정산|내역|확인)", heading)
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
        quote = text[span[0]:span[1]] if span else ""
        verified = rule_spans(result[0], text) if primary_hint(text) == result[0] else []
        if verified and (span is None or category_evidence(result[0], quote)):
            spans.extend([offset + a, offset + b] for a, b in verified)
        elif span is None:
            flags.append("원문에서 확인되지 않는 근거")
        else:
            spans.append([offset + span[0], offset + span[1]])
        if getattr(result, "alternative", None) == result[0]:
            flags.append("후보 분류가 동일함")
        if getattr(result, "uncertain", False):
            flags.append("모델이 판단을 유보함")
        flags.extend(rule_conflicts(result[0], text))
    heading = next((line.strip() for line in parts[0][1].splitlines()
                    if line.strip() and not line.strip().startswith("[시트]")), "") if parts else ""
    combined_text = "\n".join(text for _, text, _ in parts)
    flags.extend(category_evidence(category, combined_text))
    quoted = "\n".join(text[a-offset:b-offset] for offset, text, _ in parts
                       for a, b in spans if offset <= a < b <= offset + len(text))
    if category_evidence(category, quoted):
        flags.append("인용 근거만으로 분류 목적 확인 필요")
    section_titles = {
        "계약서": r"^(?:.*\s)?(?:계약서|약정서|협약서)\s*$",
        "영수증": r"^(?:.*\s)?(?:현금영수증|매출전표|영수증)\s*$",
        "업무자료": r"^(?:.*\s)?(?:회의록|업무 보고서|사업 계획서)\s*$",
        "학습": r"^(?:.*\s)?(?:학습 노트|교육 자료|실습 기록)\s*$",
        "취업": r"^(?:.*\s)?(?:이력서|채용 지원서|입사 지원서)\s*$",
    }
    headings = [line.strip() for line in combined_text.splitlines() if len(line.strip()) <= 100]
    found = {name for name, pattern in section_titles.items() if any(re.search(pattern, line) for line in headings)}
    if len(found) > 1:
        flags.append("서로 다른 문서 제목 혼합 확인")
    if re.search(r"실제\s*(?:계약|결제|거래).{0,8}(?:아님|아닙|아니다)|교육용\s*예시", combined_text):
        flags.append("예시 또는 비실제 문서 확인")
    if category != "계약서" and re.search(r"약정|협약|비밀유지|합의서", heading[:180]) and not re.search(r"회의|검토|보고", heading[:180]):
        flags.append("계약·약정 문서 가능성 확인")
    hint = primary_hint(parts[0][1]) if parts else None
    original_category = category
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
