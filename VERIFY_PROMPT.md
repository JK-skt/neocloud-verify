# NeoCloud 4-Tier 데이터 동기화 검증 프롬프트 (재발 방지 런북)

> 목적: 콘솔(:8090) → NOCP(:8000) → NICo(:9000) → AI-Infra(:9100) 4계층 사이,
> 그리고 **한 화면 안의 표들끼리** 데이터가 어긋나는 문제를 매번 동일한 기준으로
> 검증한다. 2026-07-16 발견된 "AI-Infra Provisioning 페이지에서 상단 부트 상태
> 표(선택 랙 기준)와 하단 DHCP 리스 표(전역 1440개)가 불일치" 계열의 버그가
> 다시 새어나가지 않게 하는 것이 1차 목표다.

## 0. 언제 실행하나
- 4계층 중 하나라도 새로 기동/재기동한 직후
- AI-Infra / NICo / NOCP 정적 페이지·라우터 코드를 수정한 뒤
- 데모(딜 전환→승인 게이트→클러스터 전달) 전
- "데이터가 안 맞는다"는 리포트를 받았을 때

## 1. 실행 방법
```bash
python3 /Users/jhkoo/neocloud-verify/verify_sync.py
# 종료코드 0 = 전부 PASS, 1 = FAIL 존재 (CI/데모 게이트로 사용 가능)
```
보조: 백엔드 전체 체인 증명(내장 12-check)
```bash
cd /Users/jhkoo/NeoCloud-Control-Plane && PYTHONPATH=. .venv/bin/python scripts/e2e_full_chain.py
```

## 2. 검증 불변식(Invariants) — 반드시 모두 참이어야 함

### A. 서비스 가용성
- [ ] :8090 / :8000 / :9000 / :9100 모두 HTTP 200
- [ ] NOCP `/api/v1/integration/nico` : `reachable=true`, `adapter_active=true`(http 어댑터), `ai_infra_reachable=true`

### B. 교차계층 규모 정합 (숫자가 계층마다 같아야 함)
- [ ] AI-Infra twin: `racks=140`, `gpus=10080`
- [ ] NOCP가 보는 물리 요약: `compute_trays=2520`, `gpus=10080`, `dpus=2520`
- [ ] NICo bridge 호스트 수 = `2520` (NOCP에 노출되는 fleet 전체)
- [ ] NICo 사이트 = `gasan`+`ansan`, 각 사이트 service_ok == service_total

### C. 인트라-페이지 스코프 정합 (**이번 버그의 핵심**)
한 페이지 안에서 "선택 랙 기준" 표와 "전역" 표를 함께 보여줄 때, 전역 표는
반드시 선택 컨텍스트로 **필터**되어야 한다.
- [ ] `/emulator/v1/dhcp/leases` 는 전역(여러 랙, 다수 리스)을 반환한다 → 그러므로
      화면은 절대 이 응답을 그대로 렌더하면 안 된다.
- [ ] 임의의 랙 R에 대해: 전역 리스 중 R에 속한 tray의 리스 개수 = R의 프로비저닝된
      tray 개수와 일치하고, R의 tray_detail 개수를 넘지 않는다.
- [ ] 어떤 리스의 tray_id도 클러스터에 없는 랙으로 매핑되지 않는다(유령 랙 없음).

### D. 코드 가드 (회귀 방지 — 정적 검사)
HTTP만으로는 JS 렌더 버그를 못 잡으므로, 수정이 코드에 남아 있는지 직접 확인한다.
- [ ] `AI-Infra-Emulator/static/index.html` 의 `provLeases` 대입부가 선택 랙의
      tray 집합(`trayIds.has(l.tray_id)`)으로 필터한다. (전역 응답 직대입 금지)

## 3. 골드 스탠더드 — 브라우저 육안 확인(수동, 자동검사 보완)
`verify_sync.py`가 전부 PASS해도, 실제 화면은 사람이 한 번 본다:
1. http://127.0.0.1:9100/ → **Provisioning** 탭
2. Rack 드롭다운에서 **su-4-rack-03** 선택
3. 상단 "18 host(s) on su-4-rack-03" 의 tray 접두어(`su-4-rack-03-...`)와
   하단 DHCP Leases 표의 Hostname/Tray 접두어가 **동일한지** 확인
4. 다른 랙으로 바꿔도 두 표의 랙이 항상 함께 바뀌는지 확인

## 4. 상태 드리프트 리셋(계층 간 불일치가 누적됐을 때)
각 계층은 독립 in-memory 상태라 테넌트 등이 어긋날 수 있다. 전체 리셋:
```bash
# NICo가 하위 AI-Infra까지 cascade 리셋 (E2E 런북 참조)
curl -s -X POST "http://127.0.0.1:8000/api/v1/... (reset)"   # NOCP main.py 리셋 훅 참조
# 또는 각 서비스 재기동 후 verify_sync.py 재실행
```

## 5. 발견 시 대응 원칙
- 전역 API를 화면 컨텍스트로 필터하지 않은 표가 또 있으면 같은 방식으로 수정
  (표시 중인 엔티티 집합으로 클라이언트 필터).
- 새 표/패널을 추가할 때 이 런북의 C·D 항목에 그 표의 스코프 규칙을 추가한다.
