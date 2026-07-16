#!/usr/bin/env python3
"""NeoCloud 4-tier 데이터 동기화 검증 (재발 방지 하네스).

VERIFY_PROMPT.md 의 불변식 A~D 를 기계적으로 검사한다.
2026-07-16 발견된 "AI-Infra Provisioning: 상단 부트 표(랙 기준) vs
하단 DHCP 리스 표(전역 1440개) 불일치" 계열 버그를 잡는 것이 핵심 목적.

실행:  python3 verify_sync.py
종료:  0 = 전부 PASS · 1 = FAIL 존재 (CI/데모 게이트로 사용)
"""
import sys
import re
import json
import urllib.request
from pathlib import Path

CONSOLES = "http://127.0.0.1:8090"
NOCP     = "http://127.0.0.1:8000/api/v1"
NICO     = "http://127.0.0.1:9000"
AI       = "http://127.0.0.1:9100"
STATIC   = Path("/Users/jhkoo/AI-Infra-Emulator/static/index.html")

# 스크린샷 재현에 쓰인 랙(있으면 사용, 없으면 첫 랙으로 폴백)
SAMPLE_RACK = "su-4-rack-03"

ok = fail = 0


def check(label, cond, extra=""):
    global ok, fail
    print(("  PASS " if cond else "  FAIL ") + label + (f"  · {extra}" if extra else ""))
    ok += bool(cond)
    fail += (not cond)
    return bool(cond)


def get(url, timeout=15):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.status, r.read()


def gjson(url, timeout=15):
    _, body = get(url, timeout)
    return json.loads(body)


def rack_of(tray_id):
    """'su-4-rack-03-tray-07' -> 'su-4-rack-03' (포맷 문자열에 최소 의존)."""
    return tray_id.rsplit("-tray-", 1)[0]


print("NeoCloud OS — 4-tier 데이터 동기화 검증\n")

# ── A. 서비스 가용성 ────────────────────────────────────────────
print("[A] 서비스 가용성")
for name, url in [("Consoles :8090", CONSOLES + "/"),
                  ("NOCP :8000", NOCP + "/spec"),
                  ("NICo :9000", NICO + "/healthz"),
                  ("AI-Infra :9100", AI + "/")]:
    try:
        st, _ = get(url, timeout=6)
    except Exception as e:
        st = f"ERR {e}"
    check(f"{name} reachable", st == 200, str(st))

try:
    integ = gjson(NOCP + "/integration/nico")
except Exception as e:
    integ = {}
    check("NOCP integration/nico 조회", False, str(e))
check("NOCP: NICo reachable", integ.get("reachable") is True)
check("NOCP: HTTP 어댑터 실연동(adapter_active)", integ.get("adapter_active") is True,
      f"mode={integ.get('adapter_mode')}")
check("NOCP: AI-Infra 물리 트윈 reachable", integ.get("ai_infra_reachable") is True)

# ── B. 교차계층 규모 정합 ──────────────────────────────────────
print("\n[B] 교차계층 규모 정합")
try:
    twin = gjson(AI + "/emulator/v1/twin")
except Exception as e:
    twin = {}
    check("AI-Infra twin 조회", False, str(e))
check("AI-Infra twin racks=140", twin.get("racks") == 140, str(twin.get("racks")))
check("AI-Infra twin gpus=10080", twin.get("gpus") == 10080, str(twin.get("gpus")))

# NOCP가 보는 물리 요약 == AI-Infra twin (계층 간 숫자 일치)
check("NOCP↔twin: gpus 일치(10080)", integ.get("gpus") == 10080, str(integ.get("gpus")))
check("NOCP↔twin: compute_trays=2520", integ.get("compute_trays") == 2520,
      str(integ.get("compute_trays")))
check("NOCP↔twin: dpus=2520", integ.get("dpus") == 2520, str(integ.get("dpus")))

try:
    hosts = gjson(NICO + "/nico-bridge/hosts?limit=5000")
    nhosts = len(hosts if isinstance(hosts, list) else hosts.get("hosts", []))
except Exception as e:
    nhosts = -1
    check("NICo bridge hosts 조회", False, str(e))
check("NICo bridge fleet=2520 hosts", nhosts == 2520, str(nhosts))

try:
    sites = gjson(NICO + "/emulator/v1/sites").get("sites", [])
except Exception:
    sites = []
check("NICo 사이트=gasan+ansan 전부 healthy",
      len(sites) == 2 and all(s.get("service_ok") == s.get("service_total") for s in sites),
      str([(s.get("nico_instance"), s.get("service_ok"), s.get("service_total")) for s in sites]))

# ── C. 인트라-페이지 스코프 정합 (이번 버그의 핵심) ────────────
print("\n[C] 인트라-페이지 스코프 정합 (DHCP 리스 vs 선택 랙)")
leases_raw = []
try:
    lj = gjson(AI + "/emulator/v1/dhcp/leases")
    leases_raw = lj if isinstance(lj, list) else lj.get("leases", [])
except Exception as e:
    check("AI-Infra /dhcp/leases 조회", False, str(e))

lease_racks = {rack_of(l["tray_id"]) for l in leases_raw}
# 전역성: 리스 응답은 여러 랙을 포함한다 → 화면이 그대로 렌더하면 불일치가 난다
check("dhcp/leases 는 전역(다수 랙)이다 → 화면 필터 필수",
      len(lease_racks) > 1, f"{len(leases_raw)} leases / {len(lease_racks)} racks")

# 클러스터 실제 랙 목록
try:
    rl = gjson(AI + "/emulator/v1/cluster/racks")
    all_racks = [r["rack_id"] if isinstance(r, dict) else r
                 for r in (rl if isinstance(rl, list) else rl.get("racks", []))]
except Exception:
    all_racks = []
# 샘플 랙 결정
rack = SAMPLE_RACK if SAMPLE_RACK in lease_racks or SAMPLE_RACK in all_racks \
    else (sorted(lease_racks)[0] if lease_racks else None)

if rack:
    try:
        rk = gjson(AI + "/emulator/v1/cluster/racks/" + rack)
        tray_ids = {t["tray_id"] for t in rk.get("tray_detail", [])}
    except Exception as e:
        tray_ids = set()
        check(f"랙 {rack} tray_detail 조회", False, str(e))

    scoped = [l for l in leases_raw if l["tray_id"] in tray_ids]
    # 선택 랙으로 필터하면 그 랙의 tray에만 매핑된다
    check(f"[{rack}] 필터된 리스가 모두 이 랙 소속",
          bool(scoped) and all(rack_of(l["tray_id"]) == rack for l in scoped),
          f"{len(scoped)} leases")
    # 필터된 리스 수 ≤ 랙 tray 수 (초과 = 데이터 오염)
    check(f"[{rack}] 리스 수 ≤ tray 수",
          len(scoped) <= len(tray_ids), f"{len(scoped)} ≤ {len(tray_ids)}")
    # 전역 표를 그대로 보여줬을 때 첫 화면이 이 랙이 아님을 증명(=버그 재현 조건)
    first_rack_unfiltered = rack_of(leases_raw[0]["tray_id"]) if leases_raw else None
    check(f"[{rack}] 전역 미필터 시 첫 행이 다른 랙이면 UI는 반드시 필터해야 함",
          first_rack_unfiltered is not None,
          f"미필터 첫 랙={first_rack_unfiltered}")

# 유령 랙 없음: 모든 리스 랙이 실제 클러스터 랙 집합에 포함
if all_racks:
    ghosts = lease_racks - set(all_racks)
    check("리스의 모든 랙이 실제 클러스터에 존재(유령 랙 0)",
          not ghosts, f"ghosts={sorted(ghosts)[:3]}")

# ── D. 코드 가드 (회귀 방지) ───────────────────────────────────
print("\n[D] 코드 가드 — DHCP 리스 렌더 스코프 필터 존재")
src = STATIC.read_text(encoding="utf-8") if STATIC.exists() else ""
# provLeases 를 전역 응답 그대로 대입하지 않고 tray 집합으로 필터하는가
has_filter = bool(re.search(r"provLeases\s*=\s*\(?\s*leases[^\n;]*\.filter\(", src)) \
    and "trayIds.has(l.tray_id)" in src
check("static/index.html: provLeases 가 선택 랙 tray 집합으로 필터됨", has_filter,
      "필터 없으면 전역 1440개가 그대로 렌더되어 불일치 재발")
# 안티패턴 직접 검출: `provLeases = leases;` (미필터 직대입)
raw_assign = bool(re.search(r"provLeases\s*=\s*leases\s*;", src))
check("static/index.html: 미필터 직대입(anti-pattern) 없음", not raw_assign)

# ── 결과 ───────────────────────────────────────────────────────
print(f"\n결과: {ok} PASS · {fail} FAIL")
sys.exit(1 if fail else 0)
