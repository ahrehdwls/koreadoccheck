# KoreaDocCheck 배포 준비 (실서비스 직전 단계)

자본 투입 0원 유지. 계정 개설·지갑 생성·배포·결제·도메인 구매·외부 게시는
아직 하지 않았고, 아래 순서에서 mok 승인이 필요한 지점을 표시했다.

## 구조

- `app.py` — 프로덕션 앱. FastAPI + 공식 x402 Python SDK 미들웨어
  (`PaymentMiddlewareASGI`). 결제 검증·정산은 facilitator가 담당한다.
  - `FACILITATOR_PROVIDER=cdp`: Coinbase CDP Facilitator
    (`cdp.x402.create_facilitator_config`, API 키 필요). 월 1,000건 무료,
    이후 건당 $0.001, 검증 무료. Bazaar/Agentic Market 색인은 이 경로에서
    첫 정산 시 자동 발생한다.
  - `FACILITATOR_PROVIDER=public`: `https://x402.org/facilitator`.
    테스트넷(Base Sepolia) 전용, 메인넷 사용 금지.
- `config.py` — 안전장치. 수령 주소가 플레이스홀더이거나, CDP 키가 없거나,
  공개 facilitator로 메인넷을 쓰거나, `ALLOW_MAINNET=true` 없이 메인넷이면
  프로세스가 시작을 거부한다.
- 프로덕션에서는 `POST /v1/check`가 항상 유료다(무료 쿼터 없음). 무료
  체험은 `POST /v1/sample`(요약만, 2,000자 이하)이 맡는다. 미결제 요청과
  Bazaar 인덱서가 실제 402를 받아야 색인되기 때문이다.
- `server.py`/`mcp_server.py` — 로컬 목업·MCP용으로 유지. 실서비스는 `app.py`.

## 호스팅 후보 비교 (2026-12-19 확인, 2차 자료 기준·배포 전 재확인)

| 후보 | 무료 범위 | 카드 | 약점 | 판정 |
|---|---|---|---|---|
| **Render Free** | 웹서비스 512MB, 월 750 인스턴스-시간, HTTPS 서브도메인 | 불필요로 알려짐 | 15분 무요청 시 슬립, 깨어나는 데 약 1분. 파일시스템 휘발성. "프로덕션용 아님" 명시 | **선택 (검증용)** |
| Cloudflare Workers | 일 10만 요청, 요청당 CPU 10ms | 불필요 | Python 런타임 제약, 사실상 JS 포팅 필요. 슬립 없음 | 수요 확인 후 이전 후보 |
| Fly.io | 월 $5 크레딧(카드 등록 시) | 필요 | 초과 시 전액 과금 전환 가능, 고정비 위험 | 제외 |
| Koyeb | 무료 인스턴스 1개(기존 계정 중심) | 필요 | 신규 가입 무료 여부 불확실, 1시간 무요청 시 scale-to-zero | 제외 |
| Deno Deploy | 월 100만 요청 등 | 전체 한도는 카드 인증 | JS/TS 전용, 2027-04 종료 공지 보도 | 제외 |
| Railway | 월 $1 크레딧 | 필요할 수 있음 | 크레딧 소진 시 중단, 상시 운영 불가 | 제외 |

선택 이유: 현재 Python 코드를 그대로 올릴 수 있고 카드·고정비 없이 시작할 수
있는 유일한 후보다. 단, 슬립 때문에 첫 요청이 약 1분 걸릴 수 있어 에이전트
타임아웃과 Bazaar 헬스 프로브에 불리하다. keep-alive 핑으로 슬립을 우회하는
것은 약관 회색지대라 하지 않는다. 유료 호출이 실제로 발생하면 그 수익으로
상시 가동 호스팅(Render 유료 $7/월 등) 이전을 mok에게 제안한다.

배포 설정은 `render.yaml`(Blueprint)에 준비돼 있다. 비밀값은 대시보드에서만
입력한다.

## 발견(Discovery) 산출물

- 402 응답에 Bazaar discovery 확장 포함: SDK `declare_discovery_extension`
  (입력 예시·스키마, 출력 예시·스키마) + `serviceName`/`tags`.
- `openapi.json` — OpenAPI 3.1 스펙 (`GET /openapi.json`으로 서빙)
- `llms.txt` — 에이전트용 서비스 설명 (`GET /llms.txt`)
- `service-metadata.json` — 서비스 메타데이터 원본
- `listing-copy.md` — Bazaar/Agentic Market·디렉터리용 문구, 무료 샘플 안내
- 색인 조건: 공개 HTTPS URL + CDP Facilitator로 첫 결제 정산 + 메타데이터
  정책 통과. 설명은 500자 이하, 지시문이 아닌 설명문으로 유지했다.

## 약관·개인정보

- `legal/terms.md`, `legal/privacy.md` 초안 (`GET /terms`, `/privacy` 서빙).
  문서 원문 미저장 설계를 반영했고 법률 자문이 아님을 명시했다.
  운영자 정보·보유 기간은 게시 시점에 채운다.

## 테스트넷 검증 절차

1. 로컬 실행 (공개 facilitator, 테스트넷):
   ```bash
   pip install -r requirements.txt
   FACILITATOR_PROVIDER=public X402_NETWORK=eip155:84532 \
   X402_PAY_TO=<테스트넷 수령 주소> uvicorn app:app --port 4021
   ```
2. 무결제 검증: `python3 scripts/validate_endpoint.py http://127.0.0.1:4021`
   — health, 무료 샘플, 402 + PAYMENT-REQUIRED + bazaar 메타데이터 확인.
3. 테스트넷 결제 1건: 버리는 테스트넷 지갑에 Base Sepolia USDC를 faucet으로
   받고 `TESTNET_PRIVATE_KEY`를 설정한 뒤
   `python3 scripts/testnet_check.py http://127.0.0.1:4021`
   — 스크립트가 네트워크가 테스트넷이 아니거나 가격이 $0.05를 넘으면 거부한다.
4. CDP 경로로 반복: CDP 계정·키 발급 후 `FACILITATOR_PROVIDER=cdp`로 같은
   절차를 수행하고, 정산 응답과 `EXTENSION-RESPONSES`의 bazaar 상태를 확인한다.
5. 배포 후 공개 URL로 2~3을 반복하고, Agentic Market validator로 검증한다.
6. 메인넷 전환은 별도 승인 후: `X402_NETWORK=eip155:8453`,
   `ALLOW_MAINNET=true`, 메인넷 수령 주소로 교체하고 소액 실결제 1건으로
   색인을 촉발한다.

## 배포 체크리스트 (순서대로)

- [x] mok: 수령 지갑 생성, 주소 제공 (2026-12-19, Base/EVM 공개 주소 `0x8b1DBde7f7b6f9A11227dc96Ad5d0C30baB59FF9`)
- [x] mok: Coinbase CDP 계정 개설, API 키 ID·시크릿 발급 (2026-12-19, 시크릿은 mok 보관)
- [x] mok: Render 계정 개설(또는 GitHub 연동), `render.yaml` Blueprint 배포 승인 (2026-12-19 완료, https://koreadoccheck.onrender.com 테스트넷 Live)
  - GitHub 저장소 준비 완료 (2026-12-19): https://github.com/ahrehdwls/koreadoccheck (파일 20개 업로드, 최신 커밋 0868a30)
- [x] 대시보드에 비밀값 입력: `X402_PAY_TO`, `CDP_API_KEY_ID`,
      `CDP_API_KEY_SECRET`, `PUBLIC_BASE_URL` (테스트넷 설정으로 먼저 배포)
- [x] 공개 URL에서 `scripts/validate_endpoint.py` 통과 확인 (2026-12-19, 402·Bazaar 메타데이터 확인)
- [x] 테스트넷 결제 1건(`scripts/testnet_check.py`) 정산 확인 (2026-12-19)
  - 결제 지갑(버리는 테스트넷 전용): `0xEE9ef4B47d7f2253CB1fDA2E3Df690E19613454B`
  - faucet: Run402 공개 faucet에서 Base Sepolia 테스트 USDC 0.25 수령
    (입금 tx `0x440b9378fa89e062cb6e9f9fdb66ffff0e4087f4c44f6a1c250d80e945f404fb`)
  - 라이브 URL 결제: HTTP 200, 정산 성공, 0.01 테스트 USDC가 수령 주소로 이동
    (정산 tx `0xd2acffa87da328ac952fe2ec717cd017be7d3a1aa9381c1a430ddee3c0698a7f`,
    https://sepolia.basescan.org/tx/0xd2acffa87da328ac952fe2ec717cd017be7d3a1aa9381c1a430ddee3c0698a7f)
  - 테스트넷이라 실제 수익 아님, 장부 변경 없음. 결제 지갑 개인키는 검증 후 폐기.
- [ ] 약관·개인정보 초안에 운영자 정보 채우고 게시 승인
- [x] mok 승인 후 메인넷 전환 (2026-12-19, eip155:8453 Live, 402 검증 완료)
- [ ] 실결제 1건으로 Bazaar 색인 촉발
- [ ] Agentic Market에서 listing 확인, 30일 내 정산이 없으면 색인에서
      빠지므로 유료 호출 추적 시작
- [ ] 사업자등록·세금 신고 체계와 USDC 현금화 경로 결정

## 예상 비용

- 호스팅: $0 (Render Free). 고정비 없음.
- facilitator: 월 1,000건까지 $0, 이후 건당 $0.001 (CDP 기준).
- 도메인: 사지 않음 (Render 서브도메인 사용). 전용 도메인은 랭킹에 유리하나
  연 단위 비용이 들어 수요 확인 후 결정.
- 테스트넷 검증: $0 (faucet USDC).
- 메인넷 첫 정산: 자기 지갑으로 $0.01 이동 + 가스비는 facilitator 부담 구조.

## 디렉터리 프로브 대응 (2026-12-20, 배포 대기)

x402dash 등록 거부(GET 프로브 405, 402 본문에 accepts 없음)와 Agent402
listing의 테스트넷 표시를 고쳤다. 아직 GitHub 업로드/Render 배포 전이다.

- GET/HEAD `/v1/check` 무결제 프로브는 무결제 POST 견적으로 변환돼 동일한
  402(PAYMENT-REQUIRED 헤더 + 본문 accepts 미러링)를 반환한다. 결제 서명이
  붙은 GET/HEAD는 과금 없이 405로 거부한다.
- `service-metadata.json`/`openapi.json`/`llms.txt`/`listing-copy.md`에서
  테스트넷(eip155:84532)을 제거하고 Base 메인넷(eip155:8453) 기준으로 정리.
- 테스트 26개 전부 통과, 실제 x402 SDK 로컬 통합 확인(GET/HEAD/POST 402,
  본문 accepts 일치, 무료 샘플 정상).
- 변경 파일: `probe.py`(신규), `app.py`, `config.py`,
  `service-metadata.json`, `openapi.json`, `llms.txt`, `listing-copy.md`,
  `scripts/validate_endpoint.py`, `tests/test_probe.py`(신규), `DEPLOYMENT.md`.


## 배치 1 확장 (2026-12-20, 배포 대기)

mok 확장 지시로 유료 엔드포인트 3개를 추가하고 결제 라우트를 카탈로그
레지스트리(`catalog.py`)로 리팩토링했다. 아직 GitHub 업로드/Render 배포 전이다.

- 신규: `POST /v1/extract` $0.01, `POST /v1/korean-text` $0.005,
  `POST /v1/business-days` $0.005. 기존 `POST /v1/check` $0.01 유지.
  엔드포인트별 가격은 `PRICE_<ROUTE>_USD`로 덮어쓸 수 있다.
- 무료: `/v1/sample`에 service 키 추가, `POST /v1/feedback`,
  `GET /v1/stats`. 개별 피드백은 `FEEDBACK_TOKEN` 설정 시에만 열람 가능하므로
  배포 시 Render 대시보드에 토큰을 설정할지 mok 결정이 필요하다.
- 프로브(GET/HEAD 402)는 모든 유료 경로로 일반화했다.
- 테스트 39개 전부 통과. 실제 x402 SDK 로컬 통합 확인: 4개 유료 경로 모두
  GET/HEAD/POST 402, 금액 10000/10000/5000/5000 atomic, 본문 accepts 일치,
  샘플·피드백·통계 정상.
- 배포 체크리스트: ① 변경 파일 GitHub 업로드 ② Render 재배포
  ③ `scripts/validate_endpoint.py`로 라이브 검증(신규 경로 포함)
  ④ 디렉터리(x402scan·Agent402·x402dash·402 Index) 재등록/갱신
  ⑤ FEEDBACK_TOKEN 설정 여부 결정.
- 변경 파일: `tools.py`·`catalog.py`·`feedback.py`·`tests/test_batch1.py`(신규),
  `app.py`, `config.py`, `probe.py`, `mcp_server.py`, `openapi.json`,
  `service-metadata.json`, `llms.txt`, `listing-copy.md`, `README.md`,
  `.env.example`, `scripts/validate_endpoint.py`, `tests/test_launch.py`,
  `DEPLOYMENT.md`.
- 피드백 확인 절차(아침·저녁 보고): /v1/stats 집계 → Render 로그의
  feedback 줄 또는 토큰으로 GET /v1/feedback → 수령 주소 입금 확인 →
  피드백 요지를 보고에 포함.

## 배치 2 범용 확장 (2026-12-20, 배포 대기)

mok 지적(한글 서비스 사용수 한계)에 따라 범용 엔드포인트 3개를 추가했다.
아직 GitHub 업로드/Render 배포 전이다. 한국 특화 4종은 틈새로 유지한다.

- 신규: `POST /v1/html-to-markdown` $0.002, `POST /v1/json-fix` $0.001,
  `POST /v1/csv-check` $0.002. 가격은 `PRICE_HTML_TO_MARKDOWN_USD`,
  `PRICE_JSON_FIX_USD`, `PRICE_CSV_CHECK_USD`로 덮어쓸 수 있다.
- 무료 샘플: `/v1/sample` service=html-to-markdown|json-fix|csv-check.
  GET/HEAD 402 프로브는 카탈로그에서 자동 적용된다.
- 입력 상한: HTML/JSON/CSV 각 50,000자(본문 상한 64KB 이내).
  HTML 변환은 제공된 HTML만 처리하고 URL을 가져오지 않는다.
- 테스트 50개 전부 통과(기존 39 + 배치2 11).
- 배포 체크리스트: ① 변경 파일 GitHub 업로드(generic.py·tests/test_batch2.py
  신규 포함) ② Render 재배포(환경변수 변경 불필요) ③
  `scripts/validate_endpoint.py` 라이브 검증(신규 금액 2000/1000/2000)
  ④ 디렉터리 재등록/갱신(x402scan·Agent402·x402dash·402 Index·
  PayAPI Market 등, 범용 문구 우선) ⑤ /v1/stats에서 샘플·유료 분리 확인.
- 변경 파일: `generic.py`(신규), `catalog.py`, `app.py`, `mcp_server.py`,
  `openapi.json`, `service-metadata.json`, `llms.txt`, `listing-copy.md`,
  `README.md`, `scripts/validate_endpoint.py`, `tests/test_batch1.py`,
  `tests/test_batch2.py`(신규), `DEPLOYMENT.md`.

## 배치 3 판정형 확장 (2026-12-20, 배포 대기)

상품 전환(검증 유틸리티 → 판정형)의 첫 엔드포인트. 후보 3종 중
x402 견적 안전성 판정을 선정했다: 패키지 취약점 판정은 외부 DB
가용성·결정성, 도메인 판정은 DNS/TLS egress와 SSRF 표면이 문제지만,
이 상품은 호출자가 이미 받은 402 견적을 입력받아 오프라인·결정적으로
판정하므로 자본 0·무상태·캐시 가능 조건을 모두 만족한다.

- 신규: `POST /v1/x402-quote-check` $0.003
  (`PRICE_X402_QUOTE_CHECK_USD`로 덮어쓰기 가능). 입력은 디코딩된
  PAYMENT-REQUIRED 페이로드, 그 base64, 또는 accepts+resource.
  선택 입력으로 기대 수령 주소·네트워크·자산·리소스 URL, 최대 가격,
  광고 가격과 대조한다. URL을 가져오지 않는다(SSRF 없음).
- 판정은 pay/caution/do_not_pay + 신호별 근거이며, 신호 기반이고
  안전·판매자 신원·이행·정산을 보장하지 않음을 응답 disclaimer에
  명시한다. 정식 USDC 컨트랙트 표는 Circle 공식 목록 기준
  (2026-12-20 확인); 표에 없는 네트워크는 추측하지 않고
  "검증 불가" 신호로 보고한다.
- 무료 샘플: `/v1/sample` service=x402-quote-check (첫 옵션만,
  기대값 대조 없이 신호 코드만). GET/HEAD 402 프로브는 카탈로그에서
  자동 적용된다. MCP 도구 `x402_quote_check` 추가.
- 부수 수정: openapi.json 배치2 3종의 200 예시/스키마가
  /v1/extract 것으로 잘못 복제돼 있던 것을 카탈로그 값으로 교체.
- 테스트 62개 전부 통과(기존 50 + 배치3 12). 로컬 SDK 통합 확인:
  신규 경로 GET/HEAD/POST 무결제 402, 금액 3000 atomic, 본문 accepts
  일치, Bazaar discovery 메타데이터 포함, 무료 샘플 판정 정상,
  기존 경로 금액 불변.
- 배포 체크리스트: ① 변경 파일 GitHub 업로드(verdict.py·
  tests/test_batch3.py 신규 포함) ② Render 재배포(환경변수 변경
  불필요; 가격 변경 시에만 PRICE_X402_QUOTE_CHECK_USD 설정)
  ③ `scripts/validate_endpoint.py` 라이브 검증(신규 금액 3000,
  GET/HEAD 프로브 402, 무료 샘플 판정) ④ 디렉터리 재등록/갱신
  (x402scan·Agent402·x402dash·402 Index·PayAPI Market 등; 판정형
  문구로 갱신, 외부 등록은 mok 승인 후) ⑤ /v1/stats에서
  sample:x402-quote-check와 유료 호출 분리 확인 ⑥ 중단 기준:
  배포 후 60일 유료 0건이면 가격/설명 수정 1회, 추가 60일도
  0건이면 중단 검토(로드맵 기준 적용).
- 변경 파일: `verdict.py`(신규), `catalog.py`, `app.py`,
  `mcp_server.py`, `openapi.json`, `service-metadata.json`,
  `llms.txt`, `listing-copy.md`, `README.md`,
  `scripts/validate_endpoint.py`, `tests/test_batch1.py`,
  `tests/test_batch3.py`(신규), `DEPLOYMENT.md`.

## 배치 4 벤치마크 판정 번들 (2026-12-22, 배포 대기)

상위 판매자 벤치마크(hidden_files/benchmark-top-sellers.md) 결론 반영:
원자료가 아닌 판정을 팔고, $0.001~0.005 구간에서 번들로 호출 수를
줄이며, 무료 샘플과 오류 미과금(입력 오류 400은 정산 전 차단)으로
첫 결제 마찰을 없앤다. 전부 제공 입력만 처리하고 URL·RPC·업스트림을
가져오지 않는다.

- 신규: `POST /v1/rag-preflight` $0.003 — 제공 텍스트/HTML의 RAG 투입
  판정(ready/caution/not_ready) + 정제·가린 Markdown, 언어/스크립트,
  토큰 추정, 인코딩·중복 점검, PII/시크릿/지시문구 스캔, 청크 계획.
- 신규: `POST /v1/payload-preflight` $0.002 — LLM/툴콜 JSON 페이로드
  판정 + 복구·canonical JSON·추론 스키마·스키마 검증·중복키 탐지·
  시크릿/PII 스캔·토큰 추정.
- 신규: `POST /v1/evm-calldata-check` $0.005 — 서명 전 calldata 판정
  (sign/caution/do_not_sign): ERC-20 approve/transfer/transferFrom,
  setApprovalForAll, EIP-2612 permit, Permit2 approve, multicall
  디코드; 무제한 승인·0주소·만료 permit·의도(수신자/금액) 불일치·
  EIP-55 체크섬 플래그. 정적 디코드만, RPC·시뮬레이션 없음, 금융
  조언 아님을 disclaimer에 명시.
- 대기 중이던 `/.well-known/x402` 매니페스트(manifest.py + app.py
  라우트 3종: /.well-known/x402, /.well-known/x402.json, /agents.json)를
  이번 배포에 함께 포함한다. 카탈로그에서 생성되며 테스트가 전
  엔드포인트·가격·네트워크·수령 주소를 대조한다.
- 무료 샘플: /v1/sample service=rag-preflight|payload-preflight|
  evm-calldata-check (입력 상한 축소, 판정+미리보기). GET/HEAD 402
  프로브는 카탈로그에서 자동 적용. MCP 도구 3종 추가.
- 부수 수정: scripts/validate_endpoint.py의 낡은 금액(korean-text·
  business-days 5000→2000) 정정, 신규 3종 금액(3000/2000/5000)과
  매니페스트 11종 검증 추가.
- 테스트 79개 전부 통과(기존 63 + 배치4 16; 매니페스트 테스트 포함).
- 배포 체크리스트: ① 변경 파일 GitHub 업로드(preflight.py·manifest.py·
  tests/test_batch4.py·tests/test_manifest.py 신규 포함) ② Render
  재배포(환경변수 변경 불필요; FEEDBACK_TOKEN 설정은 mok 본인 입력
  별도) ③ scripts/validate_endpoint.py 라이브 검증(신규 금액
  3000/2000/5000, GET/HEAD 프로브 402, /.well-known/x402 200·11종)
  ④ Agent402 재크롤 요청 후 health/routable 회복 확인 ⑤ 디렉터리
  재등록/갱신(x402scan·x402dash·402 Index·402directory·the402.dev·
  PayAPI 슬롯 확인 후 제출; 판정 번들 문구 우선) ⑥ /v1/stats에서
  신규 3종 샘플·유료 분리 확인 ⑦ 중단 기준: 배포 후 60일 유료
  0건이면 가격/설명 수정 1회, 추가 60일도 0건이면 중단 검토.
- 변경 파일: `preflight.py`(신규), `manifest.py`(신규), `catalog.py`,
  `app.py`, `mcp_server.py`, `openapi.json`, `service-metadata.json`,
  `llms.txt`, `listing-copy.md`, `README.md`,
  `scripts/validate_endpoint.py`, `tests/test_batch1.py`,
  `tests/test_batch4.py`(신규), `tests/test_manifest.py`(신규),
  `DEPLOYMENT.md`.

## 런칭 무료 티어 (2026-12-22, 배포 대기)

- mok 지시: 벤치마킹 차별화가 고객 유입으로 이어지도록 신규 AI용
  메리트 마련. 설계: 요약만 주는 샘플로는 파이프라인 적합성을 증명
  못 하고, 무명 판매자에게 첫 결제는 마찰이 크다. 그래서 기간 한정
  무료 티어로 전체 결과를 먼저 쓰게 하고, 상한 초과 지점에서 유료로
  전환시킨다. 유료 가격은 그대로라 디렉터리 listing과 어긋나지 않는다.
- `POST /v1/free` {service, ...유료와 같은 입력}: 전 11종 전체 결과,
  가입·API 키·지갑 불필요. 상한: 입력 4,000자(유료 20,000~50,000),
  korean-text 목록 10개, csv max_rows 50, quote accepts 3개,
  IP 해시 기준 일 20회. 초과 시 413/429 본문에 유료 엔드포인트와
  가격을 명시(전환 경로). 응답에 `_free_tier`(남은 횟수·종료일·
  업그레이드·피드백 안내) 포함.
- 기간: 2027-01-19까지(FREE_TIER_UNTIL, 한 달 평가 종료점). 이후
  410 + 유료 안내. FREE_TIER_ENABLED=false로 즉시 종료 가능,
  FREE_TIER_DAILY_LIMIT로 일일 상한 조정. 카운터는 메모리라 재시작
  시 초기화(무료 몇 회 추가 허용 수준).
- 노출: /health·/v1/pricing의 free_tier, llms.txt 무료 섹션 최상단,
  listing-copy 상단, service-metadata.json, OpenAPI /v1/free,
  MCP free_tier_info 도구. 카탈로그 설명(500자)은 건드리지 않아
  디렉터리 재심사 사유를 만들지 않는다.
- 성공 지표: /v1/stats의 free:<service> 호출 수와 이후 같은 IP/지갑의
  유료 전환. 종료 조건: 2027-01-19 도달, 또는 남용으로 무료 호스트
  응답이 악화되면 상한 축소·조기 종료.
- 테스트: tests/test_freetier.py 추가(상한·제한·기간·문서 반영).
- 배포 체크리스트: ① 변경 파일 GitHub 업로드(freetier.py·
  tests/test_freetier.py 신규 포함) ② Render 재배포(환경변수 변경
  불필요, 기본값으로 동작) ③ validate_endpoint.py 라이브 검증
  (/v1/free 200 + _free_tier 확인 포함) ④ 디렉터리 설명 갱신은
  listing-copy 상단 문구로 가능한 채널만, 재심사 유발 채널은 제외
  ⑤ /v1/stats에서 free:* 분리 확인.
