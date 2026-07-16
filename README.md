# neocloud-verify

NeoCloud 4-tier 스택(Consoles :8090 → NOCP :8000 → NICo :9000 → AI-Infra :9100)의
기동 오케스트레이션과 **데이터 동기화 검증** 하네스.

## 구성
- **[stack.sh](stack.sh)** — 4계층을 올바른 순서로 기동(멱등)하고, 헬스체크 후
  검증을 자동 실행하는 오케스트레이터. `up | verify | status | down | restart`.
- **[verify_sync.py](verify_sync.py)** — 계층 간/화면 내 데이터 정합 불변식을
  기계적으로 검사(종료코드 0/1로 CI·데모 게이트). 서비스 가용성, 교차계층 규모
  정합(140 racks / 10,080 GPU / 2,520 tray·DPU), 인트라-페이지 스코프 정합
  (DHCP 리스가 선택 랙으로 필터되는지), 회귀 방지 코드 가드.
- **[VERIFY_PROMPT.md](VERIFY_PROMPT.md)** — 위 검사를 사람이 따라 하거나 확장할 수
  있는 재사용 검증 런북(불변식 A~D + 브라우저 육안 골드스탠더드 + 드리프트 리셋).

## 사용
```bash
./stack.sh up        # 정순 기동 → 검증 자동
./stack.sh verify    # 검증만
```

배경: AI-Infra Provisioning 페이지에서 상단 부트 상태 표(선택 랙)와 하단 DHCP 리스
표(전역)가 어긋난 스코프 버그를 계기로, 같은 계열 문제가 재발하지 않도록 만든
검증 도구다.
