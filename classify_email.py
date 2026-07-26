"""
classify_email.py
------------------
lprglobal 발신 메일 1건을 받아, 무역 프로세스 단계(stage)를 판별하고
추천 액션(recommended_action)을 JSON으로 반환하는 모듈.

실제 매입매출(2607) 시트 컬럼 구조(K/S/U/V/W/Z/AA 등)에 맞춰
taxonomy를 설계했기 때문에, 이 결과를 그대로 update_sheet.py에 넘길 수 있음.

필요한 것: ANTHROPIC_API_KEY 환경변수
"""

import os
import json
import anthropic

client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])

# ─────────────────────────────────────────────
# 1. 분류 체계 (매입매출 시트 컬럼과 1:1 매칭)
# ─────────────────────────────────────────────
STAGE_TAXONOMY = """
[무역 프로세스 단계 및 판별 기준 - 시트 '매입매출(2607)' 컬럼 매핑]

1. RFQ_SPEC        견적요청/사양협의       (도면, quotation, spec, RFQ 키워드)      → 매칭 컬럼: 없음
2. PO_ISSUED       PO발행/계약체결         (PO#, Purchase Order, 발주서)            → C(발주번호), H(PO계약금액)
3. DOWN_PAYMENT    선금 송금요청/확인      (Down payment, 착수금, 선금 %)           → K(입금액), S(USD송금), U(원화송금)
4. PRODUCTION      제조/공정 진행          (MPS, 공정보고, 도면승인 REV)            → N(Delivery date)
5. PURCHASE_CERT   구매확인서/원산지증명   (구매확인서, 원산지, Material Cert)      → V(구매확인서발행)
6. SHIPPING_PREP   선적준비                (Packing, Carrier, Shipping Instructions) → Z(선적일 기한)
7. CUSTOMS         통관/수출신고           (B/L, 수출신고필증, HS Code)              → AA(수출신고필증), F(HS-CODE)
8. INVOICE_TAX     인보이스/세금계산서     (Invoice, 세금계산서, 승인번호)          → W(세금계산서작성일자), X(승인번호)
9. BALANCE_DUE     잔금청구/정산           (Balance due, 잔금, final payment)       → K(입금액), S/U(송금)
10. CLAIM_ISSUE    클레임/품질이슈         (defect, claim, 지연, penalty)           → AB(비고)
11. OTHER          위 어디에도 해당 안 됨   -                                          → -
"""

FEW_SHOT_EXAMPLES = """
[예시 1]
제목: RE: PO683533 - Down payment 40% 송금 요청
본문 요약: LPR Korea가 세진아이지비에 계약금 40% 선금 송금을 요청. 계좌: IBK기업은행...
정답: {"stage": "DOWN_PAYMENT", "confidence": 0.95, "recommended_action": "선금 40% 송금 진행 및 외화통장 사본 확보", "related_po": "683533", "urgency": "high"}

[예시 2]
제목: 구매확인서 발급 요청 - PO 18705
본문 요약: 천호캐스팅에 구매확인서 발급을 위한 사업자등록증, 외화통장 사본 요청.
정답: {"stage": "PURCHASE_CERT", "confidence": 0.9, "recommended_action": "구매확인서 발급 서류(사업자등록증, 외화통장 사본) 취합 후 V열에 발행일 기입", "related_po": "18705", "urgency": "medium"}

[예시 3]
제목: Shipping Instructions - Marmen 향 선적 건
본문 요약: Wooden Case 포장 및 캐리어 지정, 선적 기한 공지.
정답: {"stage": "SHIPPING_PREP", "confidence": 0.88, "recommended_action": "포장 사양(Wooden Case) 확인 및 Z열 선적일 기한 업데이트", "related_po": null, "urgency": "medium"}
"""

SYSTEM_PROMPT = f"""당신은 LPR Korea의 무역 실무 보조 AI입니다.
lprglobal에서 수신한 이메일 1건을 분석해서, 아래 taxonomy 중 정확히 하나의 stage로 분류하고
JSON 객체만 출력합니다. 다른 설명, 접두사, 마크다운 코드블록 없이 순수 JSON만 반환하세요.

{STAGE_TAXONOMY}

{FEW_SHOT_EXAMPLES}

출력 스키마:
{{
  "stage": "<위 11개 코드 중 하나>",
  "confidence": <0.0~1.0>,
  "recommended_action": "<한국어로 다음에 해야 할 구체적 행동 한 문장>",
  "related_po": "<PO번호 또는 null>",
  "urgency": "<low|medium|high>",
  "reasoning": "<판별 근거 한 문장>"
}}
"""


def classify_email(subject: str, body: str, sender: str) -> dict:
    """이메일 제목/본문/발신자를 받아 분류 결과 JSON(dict)을 반환한다."""
    user_content = f"발신자: {sender}\n제목: {subject}\n본문:\n{body[:4000]}"

    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=500,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_content}],
    )

    raw_text = "".join(
        block.text for block in response.content if block.type == "text"
    ).strip()

    # 방어적 파싱: 혹시 모델이 ```json 코드블록으로 감싸는 경우 제거
    cleaned = raw_text.replace("```json", "").replace("```", "").strip()

    try:
        result = json.loads(cleaned)
    except json.JSONDecodeError as e:
        # 파싱 실패 시 사람이 확인할 수 있도록 원문을 그대로 담아 반환
        result = {
            "stage": "OTHER",
            "confidence": 0.0,
            "recommended_action": "자동 분류 실패 - 수동 확인 필요",
            "related_po": None,
            "urgency": "medium",
            "reasoning": f"JSON 파싱 오류: {e}",
            "_raw_response": raw_text,
        }
    return result


if __name__ == "__main__":
    # 단독 테스트용 예시
    sample = classify_email(
        subject="PO 683533 - Down payment 요청 건",
        body="안녕하세요, 세진아이지비 이재호 이사입니다. PO683533 관련하여 계약금 40% 송금 부탁드립니다.",
        sender="lprglobal-team@lprglobal.com",
    )
    print(json.dumps(sample, ensure_ascii=False, indent=2))
