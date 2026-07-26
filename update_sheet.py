"""
update_sheet.py
----------------
classify_email.py의 분류 결과(stage)를 '매입매출(2607)' 시트의 실제 컬럼에 자동 반영.

실제 헤더 구조 (2행 기준, 매입매출LPR KOREA FY260723.xlsx):
  C  발주번호(PO)              K  입금액(USD)         V  구매확인서발행
  D  Invoice번호(LK)           L  입금일               W  세금계산서작성일자
  H  PO계약금액(CI작성용)      S  USD송금(VAT포함)     X  승인번호
  N  Delivery date(납기)       U  원화송금(VAT포함)    Z  선적일 기한
  F  HS-CODE                                          AA 수출신고필증
                                                       AB 비고

- 로컬 실서비스라면 openpyxl로 직접 xlsx를 갱신.
- 실무에서 여러 사람이 동시에 시트를 쓰는 경우 Google Sheets API + gspread로
  전환하는 것을 권장 (동시 편집 충돌 방지). 아래는 두 방식 모두 스켈레톤 제공.
"""

import datetime
import openpyxl

SHEET_PATH = "매입매출LPR_KOREA_FY260723.xlsx"
SHEET_NAME = "매입매출(2607)"

# stage → (컬럼, 기록할 값의 종류) 매핑
# 값의 종류: "date"(오늘 날짜 기입) / "flag"(O 표시) / "note"(비고에 추가)
STAGE_COLUMN_MAP = {
    "PO_ISSUED":     [("C", "note")],          # PO번호는 related_po로 채움
    "DOWN_PAYMENT":  [("K", "flag"), ("S", "flag"), ("U", "flag")],
    "PURCHASE_CERT": [("V", "date")],
    "SHIPPING_PREP": [("Z", "date")],
    "CUSTOMS":       [("AA", "date")],
    "INVOICE_TAX":   [("W", "date")],
    "BALANCE_DUE":   [("K", "flag")],
    "CLAIM_ISSUE":   [("AB", "note")],
    # RFQ_SPEC, PRODUCTION, OTHER 는 시트에 직접 반영할 확정 컬럼이 없어 알림만 발생
}


def find_row_by_po(ws, po_number: str, po_col: str = "C", start_row: int = 3) -> int | None:
    """PO번호로 해당 행을 찾는다. 못 찾으면 None."""
    if not po_number:
        return None
    for row in range(start_row, ws.max_row + 1):
        cell_value = ws[f"{po_col}{row}"].value
        if cell_value and str(po_number).strip() in str(cell_value):
            return row
    return None


def update_sheet_with_classification(classification: dict, email_meta: dict) -> dict:
    """
    classification: classify_email.classify_email()의 반환값
    email_meta: {"id", "subject", "sender"}
    반환: 실제로 어떤 셀을 갱신했는지 요약 (알림 메시지 생성용)
    """
    stage = classification["stage"]
    po_number = classification.get("related_po")
    today = datetime.date.today().isoformat()

    wb = openpyxl.load_workbook(SHEET_PATH)
    ws = wb[SHEET_NAME]

    row = find_row_by_po(ws, po_number) if po_number else None

    updated_cells = []

    if row is None:
        # 매칭되는 PO 행이 없으면 시트를 건드리지 않고 "확인 필요" 알림만 반환
        wb.close()
        return {
            "sheet_updated": False,
            "reason": f"PO '{po_number}' 매칭 행을 찾지 못함 - 수동 확인 필요",
            "stage": stage,
        }

    for col, value_type in STAGE_COLUMN_MAP.get(stage, []):
        cell = ws[f"{col}{row}"]
        if value_type == "date":
            cell.value = today
        elif value_type == "flag":
            cell.value = "O"
        elif value_type == "note":
            existing = cell.value or ""
            cell.value = f"{existing}\n[{today}] {classification.get('recommended_action', '')}".strip()
        updated_cells.append(f"{col}{row}")

    wb.save(SHEET_PATH)
    wb.close()

    return {
        "sheet_updated": True,
        "row": row,
        "updated_cells": updated_cells,
        "stage": stage,
    }


# ─────────────────────────────────────────────
# 참고: 여러 사용자가 동시에 여는 실서비스라면 아래처럼 Google Sheets API 권장
# (동시 편집 충돌 방지, 실시간 반영)
# ─────────────────────────────────────────────
"""
import gspread

def update_google_sheet(classification, email_meta):
    gc = gspread.service_account(filename="service_account.json")
    sh = gc.open("매입매출LPR KOREA FY260723").worksheet("매입매출(2607)")
    # find_row_by_po와 동일한 로직을 gspread의 find()로 구현
    # sh.update_acell(f"V{row}", today) 등으로 갱신
    pass
"""

if __name__ == "__main__":
    sample_classification = {
        "stage": "PURCHASE_CERT",
        "related_po": "683533",
        "recommended_action": "구매확인서 발급 서류 취합",
    }
    result = update_sheet_with_classification(
        sample_classification, {"id": "test", "subject": "test", "sender": "test"}
    )
    print(result)
