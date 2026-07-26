"""
run_pipeline.py
----------------
전체 파이프라인 실행 스크립트.
  1) Gmail에서 신규 lprglobal 메일 조회
  2) Claude API로 각 메일 분류
  3) confidence가 낮거나 stage가 결제/통관 관련이면 "제안만" 하고 사람 확인 대기
     (시트 자동 반영은 명확한 케이스에 한정 - 오탐 비용이 큰 항목은 항상 사람 확인)
  4) Slack으로 알림 전송 (또는 시트 자동 반영)
  5) 처리 완료 메일 ID 기록

실행 주기: cron / Cloud Scheduler / Claude Code Routines 등으로 5~10분 간격 실행 권장.

필요 환경변수:
  ANTHROPIC_API_KEY
  SLACK_WEBHOOK_URL   (Slack 알림을 쓸 경우)
"""

import os
import requests

from gmail_fetch import fetch_new_lprglobal_emails, mark_email_processed
from classify_email import classify_email
from update_sheet import update_sheet_with_classification

SLACK_WEBHOOK_URL = os.environ.get("SLACK_WEBHOOK_URL")

# 이 단계들은 금전/통관과 직결되므로, confidence와 무관하게
# "시트 자동 반영 X, 사람 확인 후 수동 처리"를 원칙으로 함
HUMAN_CONFIRM_REQUIRED_STAGES = {"DOWN_PAYMENT", "BALANCE_DUE", "CUSTOMS"}

CONFIDENCE_THRESHOLD = 0.75


def send_slack_notification(email_meta: dict, classification: dict, sheet_result: dict):
    if not SLACK_WEBHOOK_URL:
        print("[Slack 알림 생략 - SLACK_WEBHOOK_URL 미설정]")
        return

    stage = classification["stage"]
    urgency_emoji = {"high": "🔴", "medium": "🟡", "low": "🟢"}.get(classification.get("urgency"), "⚪")

    text = (
        f"{urgency_emoji} *새 무역 메일 감지*\n"
        f"*제목:* {email_meta['subject']}\n"
        f"*발신:* {email_meta['sender']}\n"
        f"*단계:* {stage} (확신도 {classification.get('confidence', 0):.2f})\n"
        f"*추천 액션:* {classification.get('recommended_action')}\n"
        f"*PO:* {classification.get('related_po') or '미확인'}\n"
        f"*시트 반영:* {'✅ 자동 반영됨 (' + str(sheet_result.get('updated_cells')) + ')' if sheet_result.get('sheet_updated') else '⚠️ 수동 확인 필요 - ' + str(sheet_result.get('reason', ''))}"
    )

    requests.post(SLACK_WEBHOOK_URL, json={"text": text})


def run():
    emails = fetch_new_lprglobal_emails()
    print(f"신규 메일 {len(emails)}건")

    for email in emails:
        classification = classify_email(
            subject=email["subject"], body=email["body"], sender=email["sender"]
        )

        stage = classification["stage"]
        confidence = classification.get("confidence", 0)

        # 금전/통관 관련 단계 또는 확신도가 낮으면 시트 자동 반영을 건너뛰고
        # "사람 확인 필요" 알림만 보낸다.
        if stage in HUMAN_CONFIRM_REQUIRED_STAGES or confidence < CONFIDENCE_THRESHOLD:
            sheet_result = {
                "sheet_updated": False,
                "reason": "금전/통관 관련 단계이거나 확신도가 낮아 수동 확인 필요",
            }
        else:
            sheet_result = update_sheet_with_classification(classification, email)

        send_slack_notification(email, classification, sheet_result)

        print(f"- {email['subject'][:40]}... → {stage} ({confidence:.2f})")

        mark_email_processed(email["id"])


if __name__ == "__main__":
    run()
