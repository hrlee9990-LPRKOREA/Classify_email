# LPR Global 무역 메일 자동 분류/알림 파이프라인 (초안 v0.1)

`lprglobal` 발신 메일을 감지 → Claude API로 무역 단계 분류 → Slack 알림 + (안전한 경우만) 시트 자동 반영.

## 구성 파일

| 파일 | 역할 |
|---|---|
| `gmail_fetch.py` | Gmail API로 신규 lprglobal 메일 조회 (폴링 방식) |
| `classify_email.py` | Claude API로 메일을 11단계 taxonomy 중 하나로 분류 (JSON 구조화 출력) |
| `update_sheet.py` | 분류 결과를 `매입매출(2607)` 시트의 실제 컬럼(K/S/U/V/W/Z/AA 등)에 반영 |
| `run_pipeline.py` | 위 세 모듈을 묶는 오케스트레이터 + Slack 알림 + 안전장치 |

## 안전장치 (중요)

- **선금/잔금/통관(DOWN_PAYMENT, BALANCE_DUE, CUSTOMS)** 은 confidence와 무관하게 **시트 자동 반영을 하지 않고 Slack 알림만** 보냅니다. 금전·통관 오탐 비용이 크기 때문입니다.
- 그 외 단계도 **confidence < 0.75**면 자동 반영 대신 "수동 확인 필요"로 처리됩니다.
- PO번호로 시트 행을 못 찾으면 시트를 건드리지 않습니다.

이 기준(대상 단계, 임계값)은 `run_pipeline.py` 상단 상수에서 조정 가능합니다.

## 실행 전 준비물

1. **Anthropic API 키**: `export ANTHROPIC_API_KEY=sk-ant-...`
2. **Gmail API OAuth 클라이언트**: Google Cloud Console → Gmail API 활성화 → OAuth 클라이언트(Desktop app) → `credentials.json` 다운로드
3. **Slack 웹훅(선택)**: `export SLACK_WEBHOOK_URL=https://hooks.slack.com/...`
4. 패키지 설치:
   ```
   pip install anthropic google-auth-oauthlib google-api-python-client openpyxl requests
   ```
5. `gmail_fetch.py`의 검색 쿼리 `from:lprglobal` 을 실제 발신 도메인/주소로 교체
6. `update_sheet.py`의 `SHEET_PATH`를 실제 로컬 파일 경로로 지정 (또는 여러 명이 동시 편집한다면 하단에 있는 Google Sheets(gspread) 버전으로 교체 권장)

## 실행

```bash
python run_pipeline.py
```

최초 실행 시 브라우저가 열리며 Gmail 계정 인증을 요청합니다 (`token.json`이 생성되어 이후엔 자동 갱신).

## 다음 단계 (검증 후)

1. `run_pipeline.py`를 cron 또는 Cloud Scheduler에 5~10분 간격으로 등록해 폴링 자동화
2. 분류 정확도가 안정화되면 Gmail Pub/Sub Push로 전환해 실시간화
3. 여러 인원이 동시에 시트를 쓴다면 `update_sheet.py`를 Google Sheets API(gspread) 버전으로 교체
4. Slack 채널을 단계별로 분리(예: 결제 채널 / 통관 채널)해서 담당자에게 정확히 라우팅

## 알려진 제약 (초안이므로)

- 첨부파일(PDF 인보이스 등) 내용은 아직 분석하지 않음 — 본문 텍스트만 분류에 사용
- 중복 처리 방지는 로컬 텍스트 파일(`processed_email_ids.txt`) 기반 — 서버 재배포 시 유실 가능, 실서비스는 DB 권장
- PO 매칭은 문자열 포함 검사 방식 — PO번호 표기가 일관되지 않으면(예: "683533" vs "PO683533") 매칭 실패 가능성 있음
