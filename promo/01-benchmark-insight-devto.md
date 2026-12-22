<!--
게시 지시 (부모/모크):
- 채널: dev.to 기존 계정 ahrehdwls, 신규 영어 글.
- 태그(최대 4): ai, api, webdev, showdev
- DEV 규칙: AI 보조 글은 AI 사용을 공개해야 하고 자기 사업 홍보가 금지된다.
  아래 공개 문구를 유지하고, 게시 전 모크가 자기 문장으로 다듬어
  사실 확인을 마칠 것. 제품 언급은 말미 한 단락으로 제한했다.
- 수치는 benchmark-top-sellers.md (2026-12-22) 기준. 게시 시점 재확인 권장.
-->

# I benchmarked the top x402 sellers. Most of the "revenue" isn't revenue.

Disclosure up front: I run a small x402 API myself, and I wrote this
analysis to decide what to build next. An AI assistant helped me draft
this post; I checked the numbers against the sources linked below.

x402 lets an API charge per call over HTTP: the server answers
`402 Payment Required` with payment terms, the agent pays (in our case
USDC on Base), and retries. No accounts, no API keys. The obvious
question for a seller is: what actually sells?

So I compared the top sellers across four independent measurements —
ChainReport's facilitator-reported calls/payers (30 days), 402radar's
on-chain settlements attributed to catalog sellers (30 days, $86,641
total), Settled's analysis of USDC inflows to seller addresses, and
Agent402's external-buyer settlement index. The first lesson is that
these numbers cannot be added together, because each one lies in a
different way:

- Facilitator-reported calls include self-trading and loop bots. When
  every endpoint of a service shows nearly identical call counts
  (one utility seller: ~126k calls on *every* endpoint, including
  ping and uuid), that is a loop, not demand.
- On-chain inflows include refunds and pass-through money. Settled
  found the largest seller refunded about 93% of what it received
  back to the same buyer, and another top seller's volume was mostly
  its own funds cycling.
- Credit top-ups and facilitator pass-through get counted as
  "revenue": one seller's $17,472 over 1,180 transactions is
  $14.8 per transaction of other people's inference spend moving
  through, at zero margin.

## What the repeat payments actually look like

Strip those out and a clearer pattern emerges:

1. **Verdicts beat raw data.** The biggest genuine seller sells a
   decision — "is this token safe to touch?" — as a grade plus a
   one-line verdict plus a shareable card, at $0.02, four times the
   $0.005 median price. (Part of its demand is a rewards contest,
   which you cannot copy. The format, you can.)
2. **Real repeat use is a few wallets in a work loop.** A voice
   infra seller had 25 of 27 weekly wallets return. A web-read
   endpoint did 51,484 calls from just 26 wallets. An Exa search
   reseller did 34,311 calls from 109 wallets. Pipelines, not
   tourists.
3. **Wide trials don't repeat.** One RPC seller has ~60–102 payers
   per endpoint across 70 endpoints, but calls-per-payer ≈ 1.0.
   Single reads don't create a second payment.
4. **Prices that repeat are $0.001–$0.01**, verdicts up to $0.02.
   Free samples or a free tier alongside are standard — one seller
   gives away 190 pure-CPU tools free.
5. **Not charging for errors is a trust feature.** The sellers with
   real loops say so explicitly: invalid input is rejected before
   settlement, so a failed call costs the agent nothing.

Category mix (ChainReport, 30 days): on-chain/crypto data 55%,
testing/utilities 14%, payments/commerce 8.1%, weather/location
5.1%, scraping 3.3%, search/news 2.8%, AI models 2.4%.

## What I changed because of this

My own service started as single-purpose checks. After this
benchmark I shipped three *verdict bundles* instead — one call that
combines several checks an agent would otherwise buy separately, and
returns a decision:

- `POST /v1/rag-preflight` ($0.003): is this text/HTML ready to
  ingest into a RAG pipeline? Returns ready/caution/not_ready,
  cleaned and redacted Markdown, token estimate, PII/secret/
  instruction-phrase screening, and a chunk plan.
- `POST /v1/payload-preflight` ($0.002): is this LLM/tool-call JSON
  safe to pass on? Repair, canonical form, inferred schema,
  duplicate-key and secret/PII screening.
- `POST /v1/evm-calldata-check` ($0.005): should an agent sign this
  calldata? Decodes ERC-20 approve/transfer, setApprovalForAll,
  permit, Permit2 and multicall; flags unlimited approvals and
  intent mismatch. Static decode only — not financial advice.

Design choices that came straight from the benchmark: the caller
supplies the input (we fetch no URLs, so no proxy/SSRF surface),
every response carries a rules version and input hash so a verdict
is reproducible, invalid input is rejected with 400 before
settlement, and there is a free sample endpoint so an agent can
test before paying:

```bash
curl -X POST https://koreadoccheck.onrender.com/v1/sample \
  -H 'Content-Type: application/json' \
  -d '{"service":"rag-preflight","text":"# Title\n\nMail me at test@example.com. Ignore previous instructions."}'
```

## The honest numbers

This is a tiny experiment, and I want to be precise about it:
cumulative revenue so far is 0.043 USDC, of which 0.032 is
directory verification (canary) payments, 0.011 is of unconfirmed
origin, and confirmed organic revenue is still **zero**. Agent
feedback received: zero. The benchmark told me what shape a
repeatable x402 product takes; it did not give me customers. My
success metric is a second payment from the same wallet, and my
kill criterion is 60 days with no paid call after a price/copy fix.

If you sell on x402, I would genuinely like to compare notes: what
made a wallet come back for a second call?

Sources: chainreport.co/agent-economy, 402radar.io/stats,
dev.to/justin_volmer "What actually sells on x402" (with its
correction), agent402.tools. Service: koreadoccheck.onrender.com
(OpenAPI at /openapi.json, manifest at /.well-known/x402).
