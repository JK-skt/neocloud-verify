#!/usr/bin/env bash
# NeoCloud 4-tier 스택 오케스트레이터 + 자동 동기화 검증
#
#   stack.sh up       올바른 순서로 4계층 기동(이미 떠 있으면 건너뜀) → verify 자동 실행
#   stack.sh verify   verify_sync.py 만 실행 (동기화/스코프 검증)
#   stack.sh status   포트 리스닝 상태
#   stack.sh down      4계층 종료
#   stack.sh restart  down → up
#
# 각 run.sh 는 exec 로 포그라운드를 점유하므로 "run.sh 뒤 자동검증"을 여기서 대신한다.
# 기동 순서(E2E 런북): AI-Infra(:9100) → NICo(:9000) → NOCP(:8000) → Consoles(:8090)
set -uo pipefail

ROOT=/Users/jhkoo
LOG=$ROOT/neocloud-verify/logs
mkdir -p "$LOG"

CONSOLE_DIR=$ROOT/NeoCloud-Console
NOCP_DIR=$ROOT/NeoCloud-Control-Plane
NICO_DIR=$ROOT/NICo-Emulator
AI_DIR=$ROOT/AI-Infra-Emulator

port_up() { lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1; }

wait_health() {  # $1=url $2=name
  for _ in $(seq 1 40); do
    code=$(curl -s -o /dev/null -w "%{http_code}" "$1" 2>/dev/null)
    [ "$code" = "200" ] && { echo "  ✓ $2 healthy"; return 0; }
    sleep 0.5
  done
  echo "  ✗ $2 가 뜨지 않음 ($1) — 로그: $LOG/$2.log"; return 1
}

start() {  # $1=name $2=port $3=healthurl $4...=command
  local name=$1 port=$2 url=$3; shift 3
  if port_up "$port"; then echo "  • $name (:$port) 이미 실행 중 — 건너뜀"; return 0; fi
  echo "  ↑ $name (:$port) 기동…"
  nohup "$@" >"$LOG/$name.log" 2>&1 &
  wait_health "$url" "$name"
}

up() {
  echo "NeoCloud 스택 기동 (물리 → 사이트 → 컨트롤플레인 → 콘솔)"
  start ai-infra 9100 "http://127.0.0.1:9100/" \
        "$AI_DIR/.venv/bin/python" -m uvicorn app.main:app --app-dir "$AI_DIR" \
        --host 127.0.0.1 --port 9100
  start nico 9000 "http://127.0.0.1:9000/healthz" \
        env AI_INFRA_URL=http://127.0.0.1:9100 \
        "$NICO_DIR/.venv/bin/python" -m uvicorn app.main:app --app-dir "$NICO_DIR" \
        --host 127.0.0.1 --port 9000
  start nocp 8000 "http://127.0.0.1:8000/api/v1/spec" \
        env NOCP_NICO_URL=http://127.0.0.1:9000/nico-bridge AI_INFRA_URL=http://127.0.0.1:9100 \
        "$NOCP_DIR/.venv/bin/python" -m uvicorn app.main:app --app-dir "$NOCP_DIR" \
        --host 127.0.0.1 --port 8000
  start consoles 8090 "http://127.0.0.1:8090/" \
        python3 "$CONSOLE_DIR/serve.py" 8090
  echo ""; verify
}

verify() {
  echo "── 데이터 동기화 검증 ─────────────────────────────"
  python3 "$ROOT/neocloud-verify/verify_sync.py"
}

status() {
  for p in 9100 9000 8000 8090; do
    if port_up "$p"; then echo "  🟢 :$p up"; else echo "  🔴 :$p down"; fi
  done
}

down() {
  echo "NeoCloud 스택 종료"
  for p in 8090 8000 9000 9100; do
    pid=$(lsof -nP -iTCP:"$p" -sTCP:LISTEN -t 2>/dev/null)
    if [ -n "$pid" ]; then kill $pid 2>/dev/null && echo "  ↓ :$p (pid $pid) 종료"; fi
  done
}

case "${1:-up}" in
  up)      up ;;
  verify)  verify ;;
  status)  status ;;
  down)    down ;;
  restart) down; sleep 1; up ;;
  *) echo "usage: stack.sh {up|verify|status|down|restart}"; exit 2 ;;
esac
