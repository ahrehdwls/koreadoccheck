# Bazaar / Agentic Market 등록용 문구

등록은 별도 제출 폼이 아니라, Bazaar discovery 메타데이터를 선언한 엔드포인트에
CDP Facilitator로 첫 결제가 정산될 때 자동 색인되는 방식이다. 아래 문구는
그 메타데이터와 외부 디렉터리 제출에 그대로 쓰는 원본이다. 설명은 500자 이하,
에이전트에게 지시하는 문장이 아니라 엔드포인트를 설명하는 문장으로 유지한다
(메타데이터 콘텐츠 정책).

## 런칭 무료 티어 (2026-12-22 ~ 2027-01-19)
Launch free tier: POST /v1/free with {"service": "<key>", ...same
fields as the paid endpoint} returns the FULL result for any of the 11
services - no signup, no API key, no wallet. Limits: input up to 4000
chars, 20 calls/day per IP. Larger inputs and higher volume use the
paid x402 endpoints ($0.001-$0.01/call, Base mainnet USDC); input
errors return 400 before settlement. Try the verdict bundles free:
rag-preflight, payload-preflight, evm-calldata-check, x402-quote-check.

## 서비스 이름
KoreaDocCheck

## 짧은 설명 (resource.description, 500자 이하)
Deterministic checks for Korean business document text: business registration number checksum, supply amount/VAT/total arithmetic, calendar date validity, Korean mojibake hints, and PII redaction. Returns structured JSON findings. Checksum validity does not prove a business exists or is active. Free summary sample at POST /v1/sample; full check at POST /v1/check.

## 긴 설명 (디렉터리·랜딩용)
KoreaDocCheck validates Korean business documents (invoices, quotes, contract
excerpts) for AI agents in a single deterministic API call. It verifies the
business registration number checksum, checks supply amount + VAT (10%) = total
arithmetic, validates calendar dates, detects broken Korean encoding
(mojibake) with repair candidates, and returns a PII-redacted copy of the text.
No LLM and no external data are involved, so results are reproducible.
A free summary sample is available at POST /v1/sample; the full check costs
$0.01 USDC per call via x402. Document text is processed in memory and never
stored. Note: checksum validity does not prove a business exists or is active.

한국어: 한국 사업문서(견적서·거래명세서·계약서 텍스트)를 처리하는 에이전트가
사업자등록번호 체크섬, 부가세 산술, 날짜 유효성, 한글 깨짐, 개인정보 가리기를
한 번의 호출로 점검하는 API입니다. 무료 샘플을 먼저 써 보고, 전체 점검은
호출당 $0.01 USDC(x402)로 결제합니다. 문서 원문은 저장하지 않습니다.

## 태그
korea, document-check, vat, business-number, pii-redaction

## 가격
$0.01 USDC / call (x402 exact, Base mainnet eip155:8453). Free sample:
POST /v1/sample (summary only, text up to 2000 chars). Directory probe:
GET/HEAD /v1/check returns the 402 payment requirements (accepts in header
and body) without charge.

## 입력 예시
{"text": "견적서\n사업자등록번호 123-45-67891\n공급가액 1,000,000원\n부가세 100,000원\n합계금액 1,100,000원\n발행일 2026-12-19", "reference_date": "2026-12-19"}

## 출력 예시 (요약)
{"ok": true, "summary": {"business_numbers_found": 1, "business_numbers_checksum_valid": 1, "amount_checks_passed": 2, "amount_checks_total": 2, "dates_found": 1, "findings": 0, "errors": 0, "warnings": 0}}

## 무료 샘플 안내 문구
Try before paying: POST /v1/sample with the same JSON body returns the summary
and findings for text up to 2000 characters at no charge and without a wallet.
The paid POST /v1/check adds the full structured result and redacted_text for
text up to 20000 characters.


## 배치 1 확장 엔드포인트 (2026-12-20, 배포 대기)

같은 호스트에 유료 엔드포인트 3개를 추가한다. 각 설명은 catalog.py의
resource.description 원본이며 500자 이하다. 무료 샘플은 POST /v1/sample에
service 키를 넣어 호출하고, 에이전트 피드백은 POST /v1/feedback(무료)으로 받는다.

### KoreaDocCheck Extract — POST /v1/extract, $0.01 USDC/call
Structured extraction from Korean business document text: amounts (만원/억원 units converted to KRW), dates, phone numbers, emails, business registration numbers with checksum validity, and postal codes, each with character spans. Deterministic pattern matching, no LLM. Free counts-only sample at POST /v1/sample with service=extract.
태그: korea, extraction, document, structured-data, invoice

### KoreaDocCheck Korean Text — POST /v1/korean-text, $0.002 USDC/call
Korean text utilities for agents generating Korean: josa (particle) attachment by batchim rules (은/는, 이/가, 을/를, 으로/로 incl. rieul exception), contract-style amount in Korean words (금일백일십만원정), character and UTF-8/EUC-KR byte counts, and number formatting. Deterministic, no LLM. Free sample at POST /v1/sample with service=korean-text.
태그: korea, korean-text, josa, particles, text-utility

### KoreaDocCheck Business Days — POST /v1/business-days, $0.002 USDC/call
Korean business-day arithmetic using confirmed public holidays incl. substitute holidays (2026-2027): check a date, add/subtract N business days, count business days in a range, or adjust to the next/previous business day. Unconfirmed years are refused, never guessed. Free sample at POST /v1/sample with service=business-days.
태그: korea, business-days, holidays, calendar, scheduling


## 배치2 범용 엔드포인트 (2026-12-20 추가, 미배포)

범용 도구를 앞세우고 한국 특화 4종은 틈새로 유지한다. 각 엔드포인트
설명은 catalog.py가 단일 원본이며 500자 이하를 유지한다.

- `POST /v1/html-to-markdown` $0.002 — Agent HTML to Markdown: supplied
  HTML to clean Markdown/text/metadata/links/tables; no URL fetching.
  Tags: html, markdown, web-content, extraction, tokens
- `POST /v1/json-fix` $0.001 — Agent JSON Repair: repair LLM JSON
  failures and validate a JSON-Schema subset with error paths.
  Tags: json, repair, llm-output, validation, structured-data
- `POST /v1/csv-check` $0.002 — Agent CSV Preflight: delimiter, ragged
  and duplicate rows, column types/null rates, typed JSON records.
  Tags: csv, data-quality, validation, tabular, conversion

Free samples: POST /v1/sample with service=html-to-markdown|json-fix|csv-check.
Directory probes: GET/HEAD on each paid path returns the 402 quote.


## 배치3 판정형 엔드포인트 (2026-12-20 추가, 미배포)

검증 유틸리티에서 판정형으로 전환하는 첫 상품. 에이전트가 결제 직전
받은 402 견적(PAYMENT-REQUIRED 페이로드)을 입력받아 pay/caution/
do_not_pay 판정과 신호별 근거를 반환한다. URL을 가져오지 않아 SSRF
표면이 없고, 신호 기반이며 안전을 보장하지 않음을 응답에 명시한다.
설명은 catalog.py가 단일 원본이며 500자 이하를 유지한다.

- `POST /v1/x402-quote-check` $0.003 — Agent x402 Quote Safety Check:
  pre-payment safety verdict for a supplied x402 402 quote (canonical
  USDC asset per network, amount vs max/advertised price, recipient/
  network mismatch, testnet, timeout, metadata-instruction signals).
  Tags: x402, payment-safety, verification, risk, agents

Free sample: POST /v1/sample with service=x402-quote-check (first
option only, signal codes only). Directory probe: GET/HEAD on the paid
path returns the 402 quote.


## 배치4 벤치마크 판정 번들 (2026-12-22 추가, 미배포)

상위 판매자 벤치마크 반영: 원자료가 아닌 판정을, 번들로 한 번에.
전부 제공 입력만 처리하고 URL·RPC·업스트림을 가져오지 않는다.
입력 오류(400)는 정산 전에 차단되어 과금되지 않는다.
설명은 catalog.py가 단일 원본이며 500자 이하를 유지한다.

- `POST /v1/rag-preflight` $0.003 — Agent RAG Ingest Preflight:
  ready/caution/not_ready verdict for supplied text/HTML with cleaned
  and redacted Markdown, token estimate, PII/secret/instruction
  screening and a chunk plan. No URL fetched.
  Tags: rag, ingest, markdown, pii, preflight
- `POST /v1/payload-preflight` $0.002 — Agent Payload Preflight:
  ready/caution/not_ready verdict for LLM/tool-call JSON with repair,
  canonical JSON, inferred schema, duplicate-key and secret/PII
  screening. Tags: json, tool-call, validation, preflight, llm-output
- `POST /v1/evm-calldata-check` $0.005 — Agent EVM Calldata Safety
  Check: sign/caution/do_not_sign verdict decoding ERC-20
  approve/transfer, setApprovalForAll, permit, Permit2 and multicall;
  flags unlimited approvals and intent mismatch. Static decode only.
  Tags: evm, calldata, approval, payment-safety, agents

Free samples: POST /v1/sample with
service=rag-preflight|payload-preflight|evm-calldata-check.
Discovery manifest: GET /.well-known/x402 lists all 11 paid routes.
Directory probes: GET/HEAD on each paid path returns the 402 quote.
