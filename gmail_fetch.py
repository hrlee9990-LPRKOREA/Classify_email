"""
gmail_fetch.py
--------------
Gmail API를 이용해 'lprglobal' 관련 발신 메일 중 아직 처리하지 않은 메일을 가져오는 모듈.

[선택한 방식: 폴링(Polling)]
- Pub/Sub 실시간 웹훅은 서버 상시 운영 + 도메인 검증이 필요해 초기 구현 부담이 큼.
- 초안 단계에서는 "일정 주기로 Gmail 검색 쿼리 실행" 방식이 훨씬 빠르게 검증 가능.
- 검증되면 이 함수를 Cloud Function / Claude Code Routines에 넣고
  스케줄러(예: 5분 간격)로 호출하면 됨 → Pub/Sub Push로 이전은 2단계 작업.

사전 준비물:
1. Google Cloud Console에서 Gmail API 활성화
2. OAuth 2.0 클라이언트 ID 발급 (Desktop app) → credentials.json 다운로드
3. pip install google-auth-oauthlib google-api-python-client
"""

import os
import base64
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]
TOKEN_PATH = "token.json"
CREDENTIALS_PATH = "credentials.json"

# 처리된 메일 ID를 기록해서 중복 처리를 막기 위한 파일 (초안 단계 - 실서비스는 DB/시트로 대체 권장)
PROCESSED_IDS_PATH = "processed_email_ids.txt"


def get_gmail_service():
    creds = None
    if os.path.exists(TOKEN_PATH):
        creds = Credentials.from_authorized_user_file(TOKEN_PATH, SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_PATH, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(TOKEN_PATH, "w") as token_file:
            token_file.write(creds.to_json())
    return build("gmail", "v1", credentials=creds)


def _load_processed_ids() -> set:
    if not os.path.exists(PROCESSED_IDS_PATH):
        return set()
    with open(PROCESSED_IDS_PATH, "r") as f:
        return set(line.strip() for line in f if line.strip())


def _mark_processed(message_id: str):
    with open(PROCESSED_IDS_PATH, "a") as f:
        f.write(message_id + "\n")


def _get_header(headers: list, name: str) -> str:
    for h in headers:
        if h["name"].lower() == name.lower():
            return h["value"]
    return ""


def _extract_body(payload: dict) -> str:
    """멀티파트 메일에서 text/plain 본문을 재귀적으로 추출."""
    if payload.get("mimeType") == "text/plain" and "data" in payload.get("body", {}):
        return base64.urlsafe_b64decode(payload["body"]["data"]).decode("utf-8", errors="ignore")

    for part in payload.get("parts", []):
        text = _extract_body(part)
        if text:
            return text
    return ""


def fetch_new_lprglobal_emails(max_results: int = 10) -> list:
    """
    lprglobal 발신 메일 중, 아직 처리되지 않은 메일 목록을 반환.
    반환 형식: [{"id", "subject", "sender", "body"}, ...]
    """
    service = get_gmail_service()
    processed = _load_processed_ids()

    # 발신 도메인/주소 필터링 - 실제 도메인으로 교체 필요
    query = "from:lprglobal newer_than:2d"
    results = service.users().messages().list(
        userId="me", q=query, maxResults=max_results
    ).execute()

    messages = results.get("messages", [])
    new_emails = []

    for msg_meta in messages:
        msg_id = msg_meta["id"]
        if msg_id in processed:
            continue

        msg = service.users().messages().get(
            userId="me", id=msg_id, format="full"
        ).execute()

        headers = msg["payload"]["headers"]
        subject = _get_header(headers, "Subject")
        sender = _get_header(headers, "From")
        body = _extract_body(msg["payload"])

        new_emails.append({
            "id": msg_id,
            "subject": subject,
            "sender": sender,
            "body": body,
        })

    return new_emails


def mark_email_processed(message_id: str):
    _mark_processed(message_id)


if __name__ == "__main__":
    emails = fetch_new_lprglobal_emails()
    print(f"신규 메일 {len(emails)}건 발견")
    for e in emails:
        print(f"- [{e['id']}] {e['subject']} (from: {e['sender']})")
