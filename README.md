# KoreaDocCheck

AI 에이전트가 웹 콘텐츠·LLM 출력·표 데이터와 한국 사업문서를 처리할 때
호출하는 결정적 도구 API/MCP입니다. 범용 도구를 앞세우고 한국 특화는
틈새로 유지합니다. 외부 데이터·LLM 호출 없이 동작하고,
문서 원문은 저장하지 않습니다.

유료 엔드포인트 (x402, Base 메인넷 USDC):
- `POST /v1/check` $0.01 — 사업자등록번호 체크섬, 공급가액·부가세·합계 산술,
  날짜 유효성, 한글 깨짐 탐지, 개인정보 가리기 (체크섬은 실존·휴폐업을 보장하지 않음)
- `POST /v1/extract` $0.01 — 금액(만원·억원 환산)·날짜·전화·이메일·
  사업자등록번호·우편번호를 위치(span)와 함께 구조화 추출
- `POST /v1/korean-text` $0.002 — 조사 결합, 금액 한글 표기(계약서용),
  글자수·UTF-8/EUC-KR 바이트, 숫자 포맷
- `POST /v1/business-days` $0.002 — 2026~2027 확정 공휴일 기준 영업일
  여부·더하기·세기·조정 (미확정 연도는 추측하지 않고 거부)
- `POST /v1/html-to-markdown` $0.002 — 제공된 HTML을 깨끗한 Markdown·
  텍스트·메타데이터·링크·표로 변환 (URL을 직접 가져오지 않음)
- `POST /v1/json-fix` $0.001 — LLM JSON 출력의 흔한 깨짐 복구 +
  JSON Schema 부분집합 검증
- `POST /v1/csv-check` $0.002 — CSV/TSV 사전점검(구분자·행 불일치·
  중복·열 타입·결측률) + 타입 있는 JSON 레코드
- `POST /v1/x402-quote-check` $0.003 — 결제 직전 받은 x402 402 견적의
  안전성 판정(pay/caution/do_not_pay + 신호별 근거; 정식 USDC 자산·
  금액 대조·수령 주소/네트워크 불일치·테스트넷 탐지). 제공된 견적만
  판정하고 URL을 가져오지 않음. 신호 기반이며 안전을 보장하지 않음
- `POST /v1/rag-preflight` $0.003 — 제공 텍스트/HTML의 RAG 투입 판정
  (ready/caution/not_ready) + 정제·가린 Markdown, 토큰 추정,
  PII/시크릿/지시문구 스캔, 청크 계획. URL을 가져오지 않음
- `POST /v1/payload-preflight` $0.002 — LLM/툴콜 JSON 페이로드 판정 +
  복구·canonical JSON·추론 스키마·중복키 탐지·시크릿/PII 스캔
- `POST /v1/evm-calldata-check` $0.005 — 서명 전 EVM calldata 판정
  (sign/caution/do_not_sign): approve/transfer/permit/Permit2/multicall
  디코드, 무제한 승인·의도 불일치 플래그. 정적 디코드만, RPC 없음

무료: `POST /v1/free`(런칭 무료 티어, 2027-01-19까지 — 전 서비스 전체
결과, 입력 4,000자·IP당 일 20회 상한, 가입·키·지갑 불필요),
`POST /v1/sample`(service 키로 각 도구 샘플), `POST /v1/feedback`
(에이전트 피드백), `GET /v1/stats`(집계), `GET /v1/pricing`

## 구성

| 파일 | 용도 |
|---|---|
| `core.py` | 문서 점검 로직 (표준 라이브러리만) |
| `tools.py` | 배치1 도구: 추출·한국어 텍스트·영업일 (공휴일 표 포함) |
| `generic.py` | 배치2 범용 도구: HTML→Markdown·JSON 복구·CSV 점검 |
| `verdict.py` | 배치3 판정 도구: x402 견적 안전성 판정 (URL 미수집) |
| `preflight.py` | 배치4 판정 번들: RAG 투입·JSON 페이로드·EVM calldata 판정 |
| `manifest.py` | `/.well-known/x402` 발견 매니페스트 (카탈로그에서 생성) |
| `catalog.py` | 유료 라우트 레지스트리: 엔드포인트별 가격·설명·스키마 단일 원본 |
| `feedback.py` | 에이전트 피드백 수집·사용량 집계 |
| `freetier.py` | 런칭 무료 티어 상한·일일 제한·프로모션 기간 |
| `app.py` | **프로덕션 앱**: FastAPI + 공식 x402 SDK 미들웨어, facilitator 검증·정산 |
| `config.py` | 설정과 결제 안전장치 (플레이스홀더 지갑·키 없음·메인넷 무단 전환 시 시작 거부) |
| `server.py` | 로컬 목업 서버 (의존성 없음, 가짜 결제 게이트) |
| `mcp_server.py` | MCP stdio 서버 (한국 특화 4종 + 범용 3종 + 판정 4종 도구) |
| `openapi.json`, `llms.txt`, `service-metadata.json` | 에이전트 발견용 산출물 |
| `listing-copy.md` | Bazaar/Agentic Market 등록용 문구 |
| `legal/terms.md`, `legal/privacy.md` | 이용약관·개인정보 처리방침 초안 |
| `render.yaml`, `DEPLOYMENT.md` | 무료 호스팅 배포 설정과 체크리스트 |
| `scripts/validate_endpoint.py` | 무결제 엔드포인트 검증 |
| `scripts/testnet_check.py` | Base Sepolia 테스트넷 결제 1건 검증 |

## 로컬 실행

목업 (의존성 없음):

```bash
python3 server.py            # http://127.0.0.1:4021
python3 mcp_server.py        # MCP stdio 서버
python3 -m unittest discover -s tests -v
```

프로덕션 앱 (테스트넷, 공개 facilitator):

```bash
pip install -r requirements.txt
FACILITATOR_PROVIDER=public X402_NETWORK=eip155:84532 \
X402_PAY_TO=<테스트넷 수령 주소> uvicorn app:app --port 4021
python3 scripts/validate_endpoint.py http://127.0.0.1:4021
```

## API

무료 샘플 (요약만, 2,000자 이하, 지갑 불필요):

```bash
curl -s localhost:4021/v1/sample -H 'Content-Type: application/json' \
  -d '{"text":"사업자등록번호 123-45-67891 공급가액 1,000,000원 부가세 100,000원 합계금액 1,100,000원"}'
```

유료 호출: 위 표의 엔드포인트, 호출당 $0.001~$0.01 USDC (x402 exact).
미결제 요청은 `402`와 `PAYMENT-REQUIRED` 헤더(Bazaar discovery 메타데이터 포함)를
받고, `PAYMENT-SIGNATURE`로 재요청하면 facilitator 검증·정산 후 결과가 옵니다.
프로덕션에서는 무료 쿼터가 없습니다(무료 체험은 샘플이 담당).
샘플은 `{"service":"extract","text":"..."}`처럼 service 키를 넣어 호출합니다.

피드백: `POST /v1/feedback`에 `{"category":"bug|feature_request|pricing|accuracy|other",
"message":"...","endpoint":"/v1/extract","rating":5}`. 개별 피드백 열람은
`FEEDBACK_TOKEN` 설정 시 Bearer 토큰으로만 가능하고, 집계는 `GET /v1/stats`.

기타: `GET /health`, `GET /v1/pricing`, `GET /openapi.json`, `GET /llms.txt`,
`GET /terms`, `GET /privacy`, `GET /service-metadata.json`

## 설정 (환경변수, `.env.example` 참조)

| 변수 | 설명 |
|---|---|
| `FACILITATOR_PROVIDER` | `cdp`(Coinbase CDP, 키 필요) 또는 `public`(x402.org, 테스트넷 전용) |
| `X402_NETWORK` | `eip155:84532` Base Sepolia / `eip155:8453` Base 메인넷 |
| `ALLOW_MAINNET` | 메인넷은 `true`일 때만 허용 (별도 승인 후) |
| `X402_PAY_TO` | 수령 지갑 주소. 플레이스홀더면 시작 거부 |
| `CDP_API_KEY_ID` / `CDP_API_KEY_SECRET` | CDP facilitator 인증 키 |
| `PRICE_USD` | /v1/check 가격 (기본 0.01, 하위 호환) |
| `PRICE_<ROUTE>_USD` | 엔드포인트별 가격 덮어쓰기 (예: `PRICE_KOREAN_TEXT_USD`) |
| `FEEDBACK_TOKEN` | 설정 시에만 `GET /v1/feedback` 열람 허용 |
| `RATE_LIMIT_PER_MINUTE`, `MAX_BODY_BYTES`, `MAX_TEXT_CHARS` | 남용 방지 상한 |

## 개인정보

- 문서 텍스트는 메모리에서만 처리하고 저장하지 않음
- 사용량 로그(stdout)에는 시각·엔드포인트·길이·해시 앞부분·결제 결과만 기록
- 응답의 `redacted_text`는 전화·이메일·주민등록번호 유사 패턴을 가린 버전

배포 절차와 mok 승인 항목은 `DEPLOYMENT.md` 참조.
