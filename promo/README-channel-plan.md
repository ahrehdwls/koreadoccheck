# KoreaDocCheck AI 커뮤니티 홍보 채널 계획 (2026-12-22)

원칙: 자본 0원, 유료 등록·결제·새 계정 개설 금지, 스팸·자기홍보 규칙 위반·
투표 조작·중복 게시 금지, 만든 사람임을 밝히기. 브라우저 로그인 게시는
부모 에이전트/모크가 실행하고, 이 폴더 원고는 그 실행용 완성본이다.

## 현재 상태 확인 (2026-12-22 08:51 KST, 공개 경로)

- awesome-x402 PR #2738 (xpaysh/awesome-x402): **open, 미병합, mergeable,
  리뷰 0, 댓글 0, 체크 0**, 2026-12-19 생성 후 무반응. 제목이 한국어
  "KoreaDocCheck 추가"이고 본문·항목 설명도 한국어라, 기여 규칙의
  `Add [Resource Name]` 형식·영어 설명으로 다듬는 것이 병합 확률을 높인다.
  항목 내용도 구버전(/v1/check $0.01만)이라 11종·판정 번들로 갱신 권장.
- dev.to 기존 글 (ahrehdwls, 2026-12-19 게시): **반응 0, 댓글 0**,
  조회수는 공개 API에서 제공되지 않음(null). 태그 ai/api/webdev/showdev.
  한국어 글이라 도달이 제한적 — 영어 벤치마크 글이 별도로 필요하다.
- PayAPI Market: live 7종 유지, pending 3건(html-to-markdown,
  rag-preflight, payload-preflight)이라 evm-calldata-check는 슬롯 대기 유지.
- YourAITools sub_f98xq766id: pending_review 유지 (수동 검토 대기).
- x402gle(OpenDexter): 호스트 페이지 셸은 있으나 skills.json/SKILL.md 404로
  **미색인·미채점** 상태. audition이 필요하다(아래 P1).
- 이미 등재 완료(재제출 금지, 중복 방지): CDP Bazaar/Agentic.Market,
  x402scan(11종), Agent402(routable, health 1), x402dash(verified),
  402 Index, 402directory.com(11종), the402.dev(11종), PayAPI(7 live+3 pending),
  settled.tools, agent-tools.cloud, x402-trust.

## 우선순위 채널

### P1 — 지금 실행 가능 (기존 계정 또는 폼, 무료)

| 채널 | 도달/근거 | 자기홍보 규칙 | 계정 | 실행 |
|---|---|---|---|---|
| x402 공식 Slack (slack.x402.org) | 프로토콜 공식 커뮤니티. 기여 가이드가 "질문·토론·프로젝트 쇼케이스는 Slack으로" 명시 | 쇼케이스 허용 채널에서 만든 사람 밝히고 1회 소개, 이후 질문 답변으로 평판 축적. 반복 홍보 금지 | Slack 워크스페이스 가입 필요 = 새 계정이라 **모크 승인 필요** | 승인 후 03-pack의 Slack 문안 1회 게시 |
| Circle Agent Marketplace | USDC 발행사의 큐레이션 카탈로그, Discovery API로 에이전트 검색에 노출. 수백 개 서비스 등재 | 공식 intake 폼 제출, 수동 심사, 지급 지갑 제재 스크리닝. 폼 규칙 준수 시 자기홍보 문제 없음 | Google 로그인 폼 = **모크/부모 브라우저** | 03-pack 필드 그대로 제출 |
| x402gle / OpenDexter audition | MCP 에이전트가 검색하는 카탈로그. 통과 시 SKILL.md·MCP 도구 정의 자동 생성 | 공식 온보딩 경로. 단 제3자 CLI(npx) 실행 + 검증자가 실제 유료 호출로 채점 | 계정 없음. 단 **제3자 코드 실행이라 모크 승인 + 비밀 없는 환경** 필요 | 승인 후 audition 실행, 점수·fixInstructions 기록 |
| dev.to 영어 벤치마크 글 (기존 ahrehdwls) | 기존 글 반응 0의 원인인 언어·가치 부족을 해소. x402 분석 글 수요 실재(유사 글 다수) | 실질 콘텐츠 필수, 홍보 목적 글 금지. **AI 보조 글은 AI 사용 공개 + 자기 사업 홍보 금지** 조항이 있어 모크가 자기 문장으로 다듬고 공개 문구 유지 필수 | 기존 계정 | 01 원고, 모크 검토 후 게시 |
| awesome-x402 PR #2738 다듬기 | 기존 PR 활용, 병합 시 영구 링크 | 기여 규칙: 항목 1개, 형식 `[Name](link) - Description.`, 제목 `Add [Resource Name]` | 기존 GitHub ahrehdwls | 03-pack의 영어 제목·본문·항목으로 수정 |
| michielpost/x402-dev PR | x402dev.com Awesome Projects에 게시. 2026-12-21 푸시로 활성, 포크 255 | README가 PR 기여를 명시적으로 초대. Projects.md에 이름·링크·한줄 설명 | 기존 GitHub | 03-pack 항목으로 PR 1건 |
| DevHunt 무료 등재 | 개발자 도구 전용, 뉴스레터 약 53,000 구독 주장. 무료 등재는 영구 페이지(nofollow), 런칭 주 대기는 수개월~수년 | 개발자 도구만, 투표 구매 금지. 무료만 사용($49 런칭 금지) | GitHub 로그인(기존 계정 연동) = 부모 브라우저 | 03-pack 필드로 무료 등재만 |

### P2 — 조건 충족 시

| 채널 | 조건/규칙 |
|---|---|
| Console.dev 뉴스레터 제보 | 무료, 편집자 선별(주당 2~3개), 구독자 30k+ 주장. 개발자 도구·셀프서비스·문서 기준. 이메일 제보 = 외부 연락이라 모크 승인 필요. 03-pack 초안 준비됨 |
| GeekNews Show GN | 본인 프로젝트는 Show로만, 직접 체험 가능해야 함. **AI 에이전트 자동 게시 금지**, 신규 계정 일정 기간 제한. 모크 기존 계정으로 본인이 직접 게시할 때만. 한국어 원고 03-pack 준비됨 |
| Reddit r/x402 | 약 605명(2026-10 크롤). 사이트 규칙: 자기홍보 비율 9:1 권장, 서브레딧 규칙 우선, 투표 조작 금지. 기존 계정이 있을 때만, 사이드바 규칙 확인 후 1회 |
| Indie Hackers | 신규 계정은 댓글로 게시 권한 획득까지 대기. 숫자·교훈 중심 글만 반응. 벤치마크 글 소재는 적합하나 계정·시간 필요 |
| Product Hunt | 무료지만 개인 계정+1주 대기, 로고·갤러리 이미지 필요, 업보트 요청 금지. 랜딩/자산 준비 후로 연기 |
| awesome-mcp-servers (스타 99,456) / Glama / Smithery / Official MCP Registry | 원격 MCP 엔드포인트 또는 공개 패키지가 없어 현재 등재 불가. x402 게이트 원격 MCP를 만들면 최우선 채널이 됨(모크 결정 대기 중) |
| Ampersend discover | CDP 카탈로그 기반 자동 수집으로 알려짐. 공개 API 경로 확인 실패(404) — 별도 제출 없이 CDP 색인 유지로 충분 |

### 제외 (규칙·비용·계정)

- Hacker News Show HN: 신규 계정 필요, 생성 텍스트 게시 금지, 홍보 주용도 금지.
  모크가 기존 계정으로 직접 쓸 때만 재검토.
- Changelog News: 상업 제품·서비스는 무료 제출 제외(스폰서십 유도), 계정 필요.
- Uneed: 계정 필요, 무료 라인은 자체 도메인 요구(onrender 서브도메인 부적합),
  대기 50일 이상, 업보트 점수 미달 시 삭제.
- Agent Wonderland: 워크스페이스 계정 + Stripe Connect 연결 필요.
- x402.org ecosystem 페이지: 폐지됨(파운데이션 멤버+큐레이션 예시만).
  옛 PR 가이드를 따르지 말 것.
- x402-list.com: 무료 호스트 $1 심사료 — 유료 금지로 제외 유지.
- PayAI Bazaar: PayAI facilitator 정산분만 색인, 구조상 불가.
- Nevermined: 계정/이메일 심사 필요.
- 대형 AI 뉴스레터(TLDR AI 등): 검증된 무료 편집 제보 경로 없음, 광고만 확인됨.
- sircharli3/awesome-agentic-commerce, shawnhvac/x402.eco: 스타 0, 수개월째
  비활성이라 PR 실익 없음.

## 평판 쌓기 운영 원칙

1. 한 채널에 한 번만, 만든 사람임을 첫 문장에 밝힌다.
2. 글은 링크 없이도 읽을 가치가 있게: 수치, 방법, 한계를 먼저 쓴다.
3. 댓글·질문에는 제품 링크 없이 답하고, 물어볼 때만 링크를 준다.
4. 매출은 정직하게: 누적 0.043 USDC, 그중 검증(canary) 결제 0.032,
   출처 미확정 0.011, 확정 유기적 매출 0, 피드백 0건 (2026-12-22 기준).
5. 같은 글을 여러 채널에 복붙하지 않는다. 채널마다 각도를 바꾼다
   (벤치마크 인사이트 / 판정 번들 소개 / 한국어 Show).
