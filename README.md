# KoreaDocCheck

AI 에이전트가 한국 사업문서(견적서·거래명세서·계약서 텍스트)를 처리할 때
호출하는 결정적 점검 API/MCP 도구입니다. 외부 데이터·LLM 호출 없이 동작하고,
문서 원문은 저장하지 않습니다.

점검 항목:
- 사업자등록번호 체크섬 (실존·휴폐업 여부는 보장하지 않음)
- 공급가액·부가세(10%)·합계금액 산술 관계
- 달력 날짜 유효성, 기준일 대비 일수
- 한글 인코딩 깨짐(모지바케) 탐지와 복구 후보
- 전화·이메일 추출, 주민등록번호로 보이는 패턴 등 개인정보 가리기

## 구성

| 파일 | 용도 |
|---|---|
| `core.py` | 점검 로직 (표준 라이브러리만) |
| `app.py` | **프로덕션 앱**: FastAPI + 공식 x402 SDK 미들웨어, facilitator 검증·정산 |
| `config.py` | 설정과 결제 안전장치 (플레이스홀더 지갑·키 없음·메인넷 무단 전환 시 시작 거부) |
| `server.py` | 로컬 목업 서버 (의존성 없음, 가짜 결제 게이트) |
| `mcp_server.py` | MCP stdio 서버 (`check_korean_document` 도구) |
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

전체 점검: `POST /v1/check`, 호출당 $0.01 USDC (x402 exact).
미결제 요청은 `402`와 `PAYMENT-REQUIRED` 헤더(Bazaar discovery 메타데이터 포함)를
받고, `PAYMENT-SIGNATURE`로 재요청하면 facilitator 검증·정산 후 결과가 옵니다.
프로덕션에서는 무료 쿼터가 없습니다(무료 체험은 샘플이 담당).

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
| `PRICE_USD` | 호출당 가격 (기본 0.01) |
| `RATE_LIMIT_PER_MINUTE`, `MAX_BODY_BYTES`, `MAX_TEXT_CHARS` | 남용 방지 상한 |

## 개인정보

- 문서 텍스트는 메모리에서만 처리하고 저장하지 않음
- 사용량 로그(stdout)에는 시각·엔드포인트·길이·해시 앞부분·결제 결과만 기록
- 응답의 `redacted_text`는 전화·이메일·주민등록번호 유사 패턴을 가린 버전

배포 절차와 mok 승인 항목은 `DEPLOYMENT.md` 참조.
