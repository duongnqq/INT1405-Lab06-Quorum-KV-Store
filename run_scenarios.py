"""
End-to-end console demonstration for Lecture 06:
Quorum-Based Key-Value Store (Gifford's Voting Rules).

Sections:
  validation : Gifford rule validation table, N=5 matrix, and edge checks
  valid      : Balanced, Read-Heavy, ROWA, and Write-Favored quorum traces
  crash      : Crash-tolerance comparisons across balanced/read-heavy/ROWA
  anomalies  : Rejected invalid configs + simulated stale-read & split-brain
  summary    : Concise trade-off comparison table

Course: INT1405 He thong Phan tan - Lecture 06 (PTITHCM)
Author: Nguyen Quoc Duong (N23DCCN150)
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import List, Optional

from quorum_kv_store import InvalidQuorumError, QuorumKVStore
from quorum_validator import (
    QuorumConfig,
    configure_stdio_utf8,
    format_quorum_matrix,
    format_validation_detail,
    format_validation_table,
    load_configs_from_json,
    validate_quorum,
    validate_weighted_quorum,
)

WIDTH = 86


def banner(title: str) -> None:
    print()
    print("=" * WIDTH)
    print(f"  {title}")
    print("=" * WIDTH)


def subheader(title: str) -> None:
    print()
    print(f"--- {title} " + "-" * max(0, WIDTH - len(title) - 5))


def run_validation_section() -> None:
    banner("PART 1: GIFFORD QUORUM INEQUALITY VALIDATION (NR + NW > N and NW > N/2)")
    cfg_path = Path(__file__).resolve().parent / "configs" / "quorum_configs.json"
    configs = load_configs_from_json(cfg_path)
    results = [validate_quorum(c, exhaustive=True) for c in configs]
    print(f"\nLoaded {len(configs)} configurations from {cfg_path.name}:\n")
    print(format_validation_table(results))

    subheader("Exhaustive Proof Highlights (Valid vs Boundary-Invalid)")
    highlights = [
        QuorumConfig(5, 3, 3, "balanced_5", "Balanced majority quorum"),
        QuorumConfig(5, 2, 4, "read_heavy_5", "Read-heavy quorum"),
        QuorumConfig(4, 3, 2, "even_boundary_4", "NR+NW>4 passes, NW=2 NOT > 2"),
        QuorumConfig(5, 2, 2, "both_invalid_5", "Fails both overlap inequalities"),
    ]
    for cfg in highlights:
        print()
        print(format_validation_detail(validate_quorum(cfg, exhaustive=True)))

    subheader("General Weighted Voting Check (Gifford 1979 Bonus)")
    wv_ok = validate_weighted_quorum(weights=[2, 2, 1, 1, 1], vr=3, vw=5)
    wv_bad = validate_weighted_quorum(weights=[2, 2, 1, 1, 1], vr=4, vw=3)
    print(
        f"  Weights={wv_ok['weights']} (V={wv_ok['total_votes']}), VR={wv_ok['vr']}, "
        f"VW={wv_ok['vw']} => valid={wv_ok['is_valid']} "
        f"(R-W overlap={wv_ok['min_rw_overlap_votes']}, "
        f"W-W overlap={wv_ok['min_ww_overlap_votes']})"
    )
    print(
        f"  Weights={wv_bad['weights']} (V={wv_bad['total_votes']}), VR={wv_bad['vr']}, "
        f"VW={wv_bad['vw']} => valid={wv_bad['is_valid']} "
        f"(R+W>V: {wv_bad['rw_rule_passed']}, 2*VW>V: {wv_bad['ww_rule_passed']})"
    )

    print()
    print(format_quorum_matrix(5))


def run_valid_scenarios() -> None:
    banner("PART 2: VALID READ/WRITE CONFIGURATION TRACES")

    # Scenario 1: Balanced (N=5, NR=3, NW=3)
    subheader("Scenario 1: Balanced Majority (N=5, NR=3, NW=3) + Read Repair")
    store_bal = QuorumKVStore(QuorumConfig(5, 3, 3, "balanced_5"))
    store_bal.put("user:1", "Alice", writer="C1", target_replicas=["R1", "R2", "R3"])
    store_bal.put("user:1", "Bob", writer="C2", target_replicas=["R3", "R4", "R5"])
    store_bal.get("user:1", reader="C3", target_replicas=["R1", "R2", "R4"])
    print("\n  Replica state after Read Repair:")
    store_bal.print_snapshot(["user:1"])

    # Scenario 2: Read-Heavy (N=5, NR=2, NW=4)
    subheader("Scenario 2: Read-Heavy (N=5, NR=2, NW=4) vs ROWA (N=5, NR=1, NW=5)")
    store_rh = QuorumKVStore(QuorumConfig(5, 2, 4, "read_heavy_5"))
    store_rh.put("cfg:mode", "v1-alpha", writer="C1", target_replicas=["R1", "R2", "R3", "R4"])
    store_rh.put("cfg:mode", "v2-prod", writer="C2", target_replicas=["R2", "R3", "R4", "R5"])
    # Disjoint-looking small read of size 2 must STILL hit the latest write (R1 is stale).
    store_rh.get("cfg:mode", reader="C3", target_replicas=["R1", "R5"])
    store_rh.print_snapshot(["cfg:mode"])

    print()
    store_rowa = QuorumKVStore(QuorumConfig(5, 1, 5, "rowa_5"))
    store_rowa.put("price:sku1", "100k", writer="C1")
    store_rowa.get("price:sku1", reader="C2", target_replicas=["R5"])
    print("  Observation: ROWA reads ANY 1 node (min latency), writes ALL 5 nodes.")

    # Scenario 3: Write-Heavy attempt (rejected) vs Valid Write-Favored (NW=min majority)
    subheader("Scenario 3: Write-Heavy (Invalid NW<=N/2) vs Valid Write-Favored")
    unsafe_wh = QuorumConfig(5, 4, 2, "unsafe_write_heavy_5")
    try:
        QuorumKVStore(unsafe_wh, enforce_quorum=True)
    except InvalidQuorumError as exc:
        print("  [REJECTED] Strict store refused unsafe write-heavy config:")
        for line in str(exc).splitlines():
            print("    " + line)

    print()
    print("  Valid Write-Favored config: N=7, NR=5, NW=4 (NW = min strict majority)")
    store_wf = QuorumKVStore(QuorumConfig(7, 5, 4, "write_favored_7"))
    store_wf.put("log:seq", "tx-101", writer="C1", target_replicas=["R1", "R2", "R3", "R4"])
    store_wf.put("log:seq", "tx-102", writer="C2", target_replicas=["R4", "R5", "R6", "R7"])
    store_wf.get("log:seq", reader="C3", target_replicas=["R1", "R2", "R3", "R5", "R6"])
    store_wf.print_snapshot(["log:seq"])


def run_crash_scenarios() -> None:
    banner("PART 3: CRASH-TOLERANCE & AVAILABILITY SCENARIOS (CP BEHAVIOR)")

    # Scenario 4: Balanced N=5, NR=3, NW=3 tolerates 2 crashes, blocks on 3rd
    subheader("Scenario 4: Balanced (N=5, NR=3, NW=3) - Crash 2 vs Crash 3 Replicas")
    store = QuorumKVStore(QuorumConfig(5, 3, 3, "balanced_5"))
    store.put("acct:42", "500", writer="C1")
    store.crash_replica("R4")
    store.crash_replica("R5")
    store.put("acct:42", "750", writer="C2")
    store.get("acct:42", reader="C3")
    store.crash_replica("R3")
    store.put("acct:42", "999", writer="C2")
    store.get("acct:42", reader="C3")
    store.recover_replica("R3")
    store.recover_replica("R4")
    store.recover_replica("R5")
    store.get("acct:42", reader="C3", target_replicas=["R1", "R4", "R5"])
    store.print_snapshot(["acct:42"])

    # Scenario 5: Side-by-side failure matrix for N=5 configs
    subheader("Scenario 5: Crash-Tolerance Matrix Across N=5 Profiles (0..3 Crashes)")
    profiles = [
        QuorumConfig(5, 1, 5, "ROWA"),
        QuorumConfig(5, 2, 4, "Read-Heavy"),
        QuorumConfig(5, 3, 3, "Balanced"),
        QuorumConfig(5, 4, 3, "Write-Favored"),
        QuorumConfig(5, 5, 5, "Strict-All"),
    ]
    header = (
        f"  {'Profile (NR,NW)':<21} | {'0 down':^9} | {'1 down':^9} | "
        f"{'2 down':^9} | {'3 down':^9} | {'MaxFT(R/W)'}"
    )
    sep = "  " + "-" * (len(header) - 2)
    print()
    print(header)
    print(sep)
    for cfg in profiles:
        cells = []
        for down_count in range(4):
            s = QuorumKVStore(cfg, verbose=False)
            s.put("k", "init", writer="C0")
            for i in range(cfg.n, cfg.n - down_count, -1):
                s.crash_replica(f"R{i}")
            r_ok = s.get("k", reader="C1").success
            w_ok = s.put("k", f"d{down_count}", writer="C1").success
            label = f"R:{'OK' if r_ok else 'NO'} W:{'OK' if w_ok else 'NO'}"
            cells.append(f"{label:^9}")
        ft_r, ft_w = cfg.n - cfg.nr, cfg.n - cfg.nw
        name = f"{cfg.name} ({cfg.nr},{cfg.nw})"
        print(
            f"  {name:<21} | " + " | ".join(cells) + f" | {ft_r}/{ft_w}"
        )
    print(sep)
    print("  Takeaway: ROWA blocks writes on 1 crash; Read-Heavy reads survive 3 crashes.")


def run_anomaly_scenarios() -> None:
    banner("PART 4: ANOMALY DEMOS WHEN GIFFORD INEQUALITIES ARE VIOLATED")

    # Scenario 6: Pure stale read when NR + NW <= N while NW > N/2 passes (N=5, NR=2, NW=3)
    subheader("Scenario 6: Stale Read Violation (N=5, NR=2, NW=3; NR+NW=5 <= 5, NW=3 > 2.5)")
    bad_rw = QuorumConfig(5, 2, 3, "invalid_rw_only_5")
    try:
        QuorumKVStore(bad_rw, enforce_quorum=True)
    except InvalidQuorumError:
        print("  [GUARD] enforce_quorum=True BLOCKED initialization of N=5, NR=2, NW=3.")
    print("  Running with enforce_quorum=False to isolate Rule 1 failure (NW>N/2 passes):")
    store_stale = QuorumKVStore(bad_rw, enforce_quorum=False)
    store_stale.put("session", "OLD", writer="C1", target_replicas=["R1", "R2", "R3"])
    store_stale.put("session", "NEW", writer="C2", target_replicas=["R3", "R4", "R5"])
    res_stale = store_stale.get("session", reader="C3", target_replicas=["R1", "R2"])
    print(f"  => Result: stale_read={res_stale.stale_read} (R1,R2 missed v2 on R3,R4,R5!)")
    store_stale.print_snapshot(["session"])

    # Scenario 7: Split-brain write-write conflict (N=4, NR=3, NW=2)
    subheader("Scenario 7: Write-Write Conflict / Split-Brain (N=4, NR=3, NW=2; NW=2 <= 2)")
    bad_ww = QuorumConfig(4, 3, 2, "invalid_even_boundary_4")
    try:
        QuorumKVStore(bad_ww, enforce_quorum=True)
    except InvalidQuorumError:
        print("  [GUARD] enforce_quorum=True BLOCKED initialization of N=4, NR=3, NW=2.")
    print("  Running with enforce_quorum=False under network partition {R1,R2} | {R3,R4}:")
    store_sb = QuorumKVStore(bad_ww, enforce_quorum=False)
    store_sb.put("doc:1", "v1-base", writer="C0", target_replicas=["R1", "R3"])
    store_sb.set_partition({"R1": "A", "R2": "A", "R3": "B", "R4": "B"})
    store_sb.put("doc:1", "v2-Alice", writer="C1", partition_group="A")
    store_sb.put("doc:1", "v2-Bob", writer="C2", partition_group="B")
    store_sb.heal_partitions()
    res_sb = store_sb.get("doc:1", reader="C3", target_replicas=["R1", "R2", "R3"])
    print(f"  => Result: conflict_detected={res_sb.conflict_detected} (two v2 values!)")
    store_sb.print_snapshot(["doc:1"])


def run_summary_section() -> None:
    banner("PART 5: QUORUM TRADE-OFF SUMMARY")
    rows = [
        QuorumConfig(5, 1, 5, "ROWA"),
        QuorumConfig(5, 2, 4, "Read-Heavy"),
        QuorumConfig(5, 3, 3, "Balanced"),
        QuorumConfig(5, 4, 3, "Write-Favored"),
        QuorumConfig(5, 5, 5, "Strict-All"),
        QuorumConfig(7, 5, 4, "Write-Favored-7"),
        QuorumConfig(5, 2, 2, "Invalid-Stale"),
        QuorumConfig(4, 3, 2, "Invalid-Tie-NW"),
    ]
    print()
    print(format_validation_table([validate_quorum(c, exhaustive=False) for c in rows]))
    print(
        "\nKey Trade-offs:\n"
        "  1. Read vs Write Cost : Decreasing NR speeds up reads but forces higher NW\n"
        "                          to keep NR + NW > N (slowing writes & hurting W-FT).\n"
        "  2. Strict Majority    : Gifford Rule 2 bounds NW >= floor(N/2) + 1. Valid\n"
        "                          write-favored configs minimize NW and absorb higher NR.\n"
        "  3. Consistency vs Av. : When live replicas fall below NR or NW, the store\n"
        "                          aborts instead of serving stale data (CP over AP).\n"
        "  4. Read Repair        : Overlapping reads heal lagging replicas lazily\n"
        "                          without slowing the original write quorum."
    )
    print("=" * WIDTH)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run Lecture 06 Quorum-Based Key-Value Store demonstrations."
    )
    parser.add_argument(
        "--section",
        choices=["all", "validation", "valid", "crash", "anomalies", "summary"],
        default="all",
        help="Run a specific section or all sections (default: all).",
    )
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    configure_stdio_utf8()
    args = build_arg_parser().parse_args(argv)

    print("INT1405 Distributed Systems | Lecture 06: Quorum-Based Key-Value Store")
    print("Student: Nguyen Quoc Duong (N23DCCN150) | PTITHCM")

    if args.section in ("all", "validation"):
        run_validation_section()
    if args.section in ("all", "valid"):
        run_valid_scenarios()
    if args.section in ("all", "crash"):
        run_crash_scenarios()
    if args.section in ("all", "anomalies"):
        run_anomaly_scenarios()
    if args.section in ("all", "summary"):
        run_summary_section()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
