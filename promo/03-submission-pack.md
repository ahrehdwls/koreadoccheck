<!--
부모/모크 실행용 제출 팩. 각 항목은 그대로 복사해 붙여 넣으면 된다.
공통: 만든 사람임을 밝힐 것, 유료 옵션 선택 금지, 업보트 요청 금지.
-->

# 제출 팩 (2026-12-22)

## 1. awesome-x402 PR #2738 다듬기 (기존 GitHub ahrehdwls)

- 제목 변경: `Add KoreaDocCheck`
- 본문 교체:

```markdown
## Add KoreaDocCheck

**What:** One entry in API Examples for KoreaDocCheck, an x402 API
I built and operate. 11 paid endpoints on Base mainnet
($0.001–$0.01 USDC per call, no account or API key), including
three verdict bundles: RAG ingest preflight ($0.003), JSON payload
preflight ($0.002), and EVM calldata safety check ($0.005).
Caller-supplied input only (no URL fetching), invalid input
rejected before settlement, free sample at POST /v1/sample.

**Why:** A working production example of verdict-style x402
endpoints with a discovery manifest (/.well-known/x402), OpenAPI,
and deterministic, reproducible responses (rules version + input
hash).

**Quality Checklist:**
- [x] Searched existing resources — not already listed
- [x] One resource in this PR, added at the bottom of the category
- [x] Link verified live on 2026-12-22 (health + 402 probes)
- [x] Disclosure: I am the maker/operator of this service

**Category:** API Examples
```

- README 항목 교체 (기존 한국어 항목 한 줄을 아래로):

```markdown
- [KoreaDocCheck](https://koreadoccheck.onrender.com) - Verdict bundles for AI agents over x402 on Base mainnet: RAG ingest preflight ($0.003), JSON payload preflight ($0.002), EVM calldata safety check ($0.005), plus Korean business-document checks. No account or API key, free sample endpoint, invalid input rejected before settlement. ([OpenAPI](https://koreadoccheck.onrender.com/openapi.json)) ([Manifest](https://koreadoccheck.onrender.com/.well-known/x402)) ([GitHub](https://github.com/ahrehdwls/koreadoccheck))
```

## 2. michielpost/x402-dev PR (기존 GitHub, Projects.md)

Projects.md 형식(이름·링크·한줄 설명)에 맞춰 한 항목 추가, PR 제목
`Add KoreaDocCheck to Projects`:

```markdown
- [KoreaDocCheck](https://koreadoccheck.onrender.com) - x402 verdict bundles for AI agents on Base mainnet (RAG ingest, JSON payload, and EVM calldata preflight, $0.002–$0.005/call) plus Korean business-document checks. Free sample, no account or API key. Disclosure: I built it.
```

## 3. Circle Agent Marketplace intake 폼 (Google 로그인, 모크/부모)

폼: https://forms.gle/7YFzvdmMcn1JH5tF6
전제: 402 응답 정상, OpenAPI 공개, 지급 지갑 제재 스크리닝 동의.
연락 이메일은 폼이 요구할 때만 입력.

- Service name: KoreaDocCheck
- Service / endpoint URL: https://koreadoccheck.onrender.com
- OpenAPI: https://koreadoccheck.onrender.com/openapi.json
- Discovery manifest: https://koreadoccheck.onrender.com/.well-known/x402
- Payout wallet (Base): 0x8b1DBde7f7b6f9A11227dc96Ad5d0C30baB59FF9
- Category: Infrastructure (없으면 Other)
- Description:

```text
KoreaDocCheck is an x402 API (USDC on Base mainnet, no account or
API key) with 11 paid endpoints at $0.001–$0.01 per call. Flagship
verdict bundles for agents: RAG ingest preflight ($0.003,
ready/caution/not_ready with redacted Markdown and chunk plan),
JSON payload preflight ($0.002, repair + schema + secret/PII
screening), and EVM calldata safety check ($0.005,
sign/caution/do_not_sign, unlimited-approval and intent-mismatch
flags; static decode only). Also: x402 quote safety check,
HTML-to-Markdown, JSON repair, CSV check, and deterministic Korean
business-document checks. Caller-supplied input only (no URL
fetching); invalid input is rejected before settlement; free
sample at POST /v1/sample. I am the maker/operator.
```

## 4. DevHunt 무료 등재 (GitHub 로그인, 무료만 — $49 런칭 선택 금지)

- Name: KoreaDocCheck
- Website: https://koreadoccheck.onrender.com
- GitHub: https://github.com/ahrehdwls/koreadoccheck
- Slogan (한줄): Verdict bundles for AI agents, paid per call over x402
- Description:

```text
KoreaDocCheck gives AI agents a decision instead of raw data:
is this document safe to ingest into RAG ($0.003), is this JSON
payload safe to pass to the next tool ($0.002), should I sign
this EVM calldata ($0.005)? Paid per call in USDC on Base via the
x402 protocol — no account, no API key. Caller-supplied input
only, invalid input rejected before settlement, free sample
endpoint. 11 endpoints total, including Korean business-document
checks. I built it; feedback on missing preflight checks welcome.
```

- Categories/tags: AI, API, Developer Tools (제공되는 범위에서)
- Maker's first comment: 위 설명 첫 문장 + "I built this. Honest
  status: confirmed organic revenue is still zero; I am looking
  for feedback on which preflight checks agents actually need."
- 업보트 요청 문구 금지. 무료 대기열 그대로 둘 것.

## 5. x402 공식 Slack 소개 (가입은 모크 승인 후, 쇼케이스 채널에서 1회)

```text
Hi all — I built KoreaDocCheck, a small x402 API on Base mainnet
(11 paid endpoints, $0.001–$0.01/call, no account/API key). After
benchmarking top sellers I pivoted to verdict bundles: RAG ingest
preflight ($0.003), JSON payload preflight ($0.002), and EVM
calldata safety check ($0.005, sign/caution/do_not_sign).
Caller-supplied input only, invalid input rejected pre-settlement,
free sample at POST /v1/sample.
https://koreadoccheck.onrender.com (manifest at /.well-known/x402)
Honest status: 0.043 USDC cumulative, mostly directory canary
payments; confirmed organic revenue still zero. Feedback on what
preflight checks your agents actually need would mean a lot.
```

게시 후에는 홍보 반복 없이 질문 답변·다른 빌더 피드백으로 활동할 것.

## 6. Console.dev 제보 이메일 초안 (외부 연락, 모크 승인 후 발송)

수신: hello@console.dev (선정 기준 페이지에 공개된 제보 주소)

```text
Subject: Tool suggestion: KoreaDocCheck — per-call verdict API for AI agents (x402)

Hi Console team,

I built KoreaDocCheck, a developer API that AI agents pay per call
over the x402 protocol (USDC on Base, no account or API key):
RAG ingest preflight ($0.003), JSON payload preflight ($0.002),
and an EVM calldata safety check ($0.005) that flags unlimited
approvals before an agent signs. Caller-supplied input only,
invalid input rejected before settlement, free sample endpoint,
OpenAPI and a /.well-known/x402 discovery manifest.

Try it: https://koreadoccheck.onrender.com
Docs/OpenAPI: https://koreadoccheck.onrender.com/openapi.json
Source: https://github.com/ahrehdwls/koreadoccheck

Honest limits: free-tier hosting (first call after idle can take
~1 minute), static calldata decode only (no simulation), and
confirmed organic revenue is still zero — this is an early
experiment in agent-native pricing.

Thanks for considering it.
```

## 7. GeekNews Show GN (모크 기존 계정으로 본인 직접 게시만, AI 자동 게시 금지)

- 타입: Show (뉴스 아님)
- 제목: `KoreaDocCheck – AI 에이전트가 호출당 결제하는 판정 API (x402)`
- URL: https://koreadoccheck.onrender.com
- 내용:

```markdown
제가 만든 KoreaDocCheck를 소개합니다. AI 에이전트가 가입·API 키 없이
HTTP 402(x402)로 호출당 USDC를 내고 쓰는 검사 API입니다.

상위 x402 판매자를 벤치마크해 보니 단건 데이터보다 "판정"이 반복
결제를 만들길래, 판정 번들 3종을 만들었습니다.

- RAG 투입 판정 ($0.003): 텍스트/HTML을 넣어도 되는지
  ready/caution/not_ready + 정제·가린 Markdown, 청크 계획
- JSON 페이로드 판정 ($0.002): LLM/툴콜 JSON 복구·스키마·시크릿 스캔
- EVM calldata 판정 ($0.005): 서명 전 sign/caution/do_not_sign,
  무제한 승인 플래그 (정적 디코드만, 금융 조언 아님)

입력은 호출자가 제공하고 URL을 가져오지 않으며, 입력 오류는 정산 전에
막아 과금하지 않습니다. 무료 샘플(POST /v1/sample)로 바로 시험할 수
있습니다. 한국 사업 문서 검사(사업자등록번호 체크섬 등)도 있습니다.

솔직한 현황: 누적 매출 0.043 USDC 중 대부분이 디렉터리 검증 결제이고,
확정 유기적 매출은 아직 0입니다. 에이전트 파이프라인에 필요한
preflight 검사가 무엇인지 의견 주시면 감사하겠습니다.
```

## 8. Reddit r/x402 (기존 계정 있을 때만, 사이드바 규칙 확인 후 1회)

제목: `I benchmarked top x402 sellers, then rebuilt my API around verdict bundles`

본문은 01 벤치마크 글의 요약 3~4단락 + 말미에 만든 사람 공개와 링크
1개. 링크만 던지는 글 금지, 댓글 질문에 성실히 답할 것. 자기홍보
비율 9:1 권장 규칙을 지킬 수 없으면 게시하지 말 것.
