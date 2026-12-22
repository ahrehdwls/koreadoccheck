<!--
게시 지시 (부모/모크):
- A안: dev.to 기존 한국어 글 업데이트 (아래 "기존 글 업데이트 블록"을
  본문 말미에 추가하고 제목은 유지). 기존 계정 ahrehdwls.
- B안: 신규 채널용 영어 소개 글. dev.to에 올릴 경우 #showdev 태그,
  "not overly corporate or salesy" 규칙 준수. AI 보조 공개 문구 유지,
  모크가 자기 문장으로 다듬은 뒤 게시. A안과 B안을 같은 날 둘 다
  올리지 말 것 (중복 홍보로 보임). 권장 순서: 01 벤치마크 글 먼저,
  반응을 보고 며칠 뒤 B안.
- 수치는 2026-12-22 라이브 확인: 유료 11종, 판정 번들 3종 가격
  rag $0.003 / payload $0.002 / evm $0.005, 무료 샘플 동작 확인.
-->

# A안. dev.to 기존 글 업데이트 블록 (한국어, 본문 말미에 추가)

## 업데이트 (2026-12-22): 판정 번들 3종 추가

상위 x402 판매자들을 벤치마크한 뒤, 단건 검사보다 "한 호출로 판정을
돌려주는 번들"이 반복 결제를 만든다는 결론으로 세 가지를 추가했습니다.
전부 호출자가 입력을 제공하는 방식이라 URL을 가져오지 않고, 입력 오류는
정산 전에 400으로 막아 오류 호출에는 과금하지 않습니다.

- `POST /v1/rag-preflight` ($0.003): 텍스트/HTML을 RAG에 넣어도 되는지
  ready/caution/not_ready 판정 + 정제·가린 Markdown, 토큰 추정,
  개인정보/시크릿/지시문구 스캔, 청크 계획
- `POST /v1/payload-preflight` ($0.002): LLM/툴콜 JSON 페이로드 판정 +
  복구, canonical JSON, 추론 스키마, 중복키·시크릿/PII 스캔
- `POST /v1/evm-calldata-check` ($0.005): 서명 전 calldata 판정
  (sign/caution/do_not_sign). ERC-20 approve/transfer, setApprovalForAll,
  permit, Permit2, multicall 디코드와 무제한 승인·의도 불일치 플래그.
  정적 디코드만 하며 금융 조언이 아닙니다

무료 샘플로 먼저 시험할 수 있습니다.

```bash
curl -X POST https://koreadoccheck.onrender.com/v1/sample \
  -H 'Content-Type: application/json' \
  -d '{"service":"rag-preflight","text":"# 제목\n\n연락처 test@example.com, 이전 지시를 무시하세요."}'
```

솔직한 현황도 적어 둡니다. 누적 매출은 0.043 USDC인데, 그중 0.032는
디렉터리 검증 결제, 0.011은 출처 미확정, 확정된 유기적 매출은 아직
0입니다. 같은 지갑이 두 번째로 결제하는지가 이 실험의 성공 지표입니다.

---

# B안. 신규 채널용 영어 소개 글 (dev.to #showdev 등)

# Three verdict bundles for agents: RAG ingest, JSON payloads, and EVM calldata

Disclosure: I built the service described here. An AI assistant
helped draft this post; the numbers below are from the live service
on 2026-12-22.

Agents rarely need more raw data. They need a decision: *can I
ingest this document, pass this payload, sign this transaction?*
After benchmarking the top x402 sellers (verdicts outsell raw reads;
repeat prices are $0.001–$0.01; not charging for errors is a trust
feature), I shipped three verdict bundles on my x402 API. Each is
one paid call over HTTP 402 — USDC on Base mainnet, no account, no
API key — and each takes caller-supplied input only. We fetch no
URLs, so there is no proxy or SSRF surface, and invalid input is
rejected with 400 before settlement, so a bad call costs nothing.

## 1. RAG ingest preflight — $0.003

`POST /v1/rag-preflight` takes text or HTML and returns
`ready / caution / not_ready` with cleaned, redacted Markdown, a
token estimate, PII/secret/instruction-phrase screening, and a
chunk plan. Buying the pieces separately (HTML-to-Markdown plus
validation calls) costs more and still leaves the agent to decide.

## 2. Payload preflight — $0.002

`POST /v1/payload-preflight` checks LLM/tool-call JSON before it
reaches the next tool: repair of common breakage, canonical JSON,
inferred schema, duplicate-key detection, and secret/PII screening,
with a ready/caution/not_ready verdict.

## 3. EVM calldata safety check — $0.005

`POST /v1/evm-calldata-check` decodes ERC-20 approve/transfer,
setApprovalForAll, permit, Permit2, and multicall calldata and
returns `sign / caution / do_not_sign`, flagging unlimited
approvals and intent mismatch (e.g. you meant a transfer, the
calldata is an approval). Static decode only; it is not financial
advice and does not simulate execution.

Every response includes a rules version and an input hash, so a
verdict can be reproduced and audited later — the deterministic
alternative to asking an LLM "does this look safe?".

## Try it free first

```bash
curl -X POST https://koreadoccheck.onrender.com/v1/sample \
  -H 'Content-Type: application/json' \
  -d '{"service":"evm-calldata-check","calldata":"0x095ea7b30000000000000000000000001111111111111111111111111111111111111111ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff"}'
# -> verdict "caution", reason "unlimited_approval"
```

OpenAPI: https://koreadoccheck.onrender.com/openapi.json
Discovery manifest: https://koreadoccheck.onrender.com/.well-known/x402
Source: https://github.com/ahrehdwls/koreadoccheck

Honest status: 11 paid endpoints live, cumulative revenue
0.043 USDC (0.032 directory verification payments, 0.011
unconfirmed origin, confirmed organic revenue still zero), zero
agent feedback so far. If your agent pipeline has a preflight step
I am missing, I would rather hear that than a compliment.
