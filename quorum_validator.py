"""
Gifford's Quorum Consensus Rule Validator.

Enforces the two core Gifford voting inequalities for N equal-vote replicas:
    Rule 1 (Read-Write overlap):  NR + NW > N
    Rule 2 (Write-Write overlap): NW > N / 2   (checked exactly as 2 * NW > N)

Also supports exhaustive pairwise intersection checking for small clusters
and quorum validity matrix generation.

Course: INT1405 He thong Phan tan - Lecture 06 (PTITHCM)
Author: Nguyen Quoc Duong (N23DCCN150)
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple


def configure_stdio_utf8() -> None:
    """Ensure stdout/stderr never crash on Windows codepages."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except OSError:
                pass


def _is_strict_int(value: object) -> bool:
    """Return True for integers excluding bool."""
    return isinstance(value, int) and not isinstance(value, bool)


@dataclass(frozen=True)
class QuorumConfig:
    """Configuration for a replicated quorum-based key-value store."""

    n: int
    nr: int
    nw: int
    name: str = "custom"
    description: str = ""

    def replica_ids(self) -> Tuple[str, ...]:
        """Return canonical replica identifiers (R1..RN)."""
        return tuple(f"R{i}" for i in range(1, self.n + 1))


@dataclass(frozen=True)
class OverlapProof:
    """Result of exhaustively checking all quorum pairs for intersection."""

    checked: bool
    rw_pairs_checked: int = 0
    ww_pairs_checked: int = 0
    rw_all_intersect: bool = True
    ww_all_intersect: bool = True
    rw_counterexample: Optional[Tuple[Tuple[str, ...], Tuple[str, ...]]] = None
    ww_counterexample: Optional[Tuple[Tuple[str, ...], Tuple[str, ...]]] = None
    skipped_reason: str = ""


@dataclass(frozen=True)
class QuorumValidationResult:
    """Structured validation outcome for a QuorumConfig."""

    config: QuorumConfig
    domain_valid: bool
    rw_rule_passed: bool
    ww_rule_passed: bool
    is_valid: bool
    min_rw_overlap: int
    min_ww_overlap: int
    max_read_failures: int
    max_write_failures: int
    max_both_failures: int
    profile: str
    violations: List[str] = field(default_factory=list)
    overlap_proof: Optional[OverlapProof] = None


def classify_profile(n: int, nr: int, nw: int, is_valid: bool) -> str:
    """Classify a quorum configuration's read/write balance."""
    if not is_valid:
        return "Invalid"
    if nr == 1 and nw == n:
        return "ROWA (Extreme Read-Heavy)"
    if nr == n and nw == n:
        return "Strict All (R=W=N)"
    if nr < nw:
        return "Read-Heavy"
    if nr == nw:
        return "Balanced"
    return "Write-Favored"


def verify_overlap_exhaustively(
    n: int,
    nr: int,
    nw: int,
    max_pairs: int = 250_000,
) -> OverlapProof:
    """
    Exhaustively check every possible (R, W) and (W1, W2) subset pair.

    Returns the first disjoint counterexample pair if an inequality fails.
    Skips exhaustive search if the combinatorial space exceeds max_pairs.
    """
    if not (_is_strict_int(n) and _is_strict_int(nr) and _is_strict_int(nw)):
        return OverlapProof(checked=False, skipped_reason="Non-integer parameters")
    if n < 1 or nr < 1 or nw < 1 or nr > n or nw > n:
        return OverlapProof(checked=False, skipped_reason="Parameters out of range")

    num_r = math.comb(n, nr)
    num_w = math.comb(n, nw)
    total_rw = num_r * num_w
    total_ww = math.comb(num_w, 2) + num_w  # unordered pairs including identical

    if total_rw > max_pairs or total_ww > max_pairs:
        return OverlapProof(
            checked=False,
            skipped_reason=(
                f"Combinatorial space too large (RW={total_rw}, WW={total_ww})"
            ),
        )

    replicas = tuple(f"R{i}" for i in range(1, n + 1))
    read_quorums = [set(q) for q in itertools.combinations(replicas, nr)]
    write_quorums = [set(q) for q in itertools.combinations(replicas, nw)]

    rw_all_intersect = True
    rw_counterexample: Optional[Tuple[Tuple[str, ...], Tuple[str, ...]]] = None
    rw_checked = 0
    for rq in read_quorums:
        for wq in write_quorums:
            rw_checked += 1
            if not (rq & wq):
                rw_all_intersect = False
                rw_counterexample = (tuple(sorted(rq)), tuple(sorted(wq)))
                break
        if not rw_all_intersect:
            break

    ww_all_intersect = True
    ww_counterexample: Optional[Tuple[Tuple[str, ...], Tuple[str, ...]]] = None
    ww_checked = 0
    for i, wq1 in enumerate(write_quorums):
        for wq2 in write_quorums[i + 1 :]:
            ww_checked += 1
            if not (wq1 & wq2):
                ww_all_intersect = False
                ww_counterexample = (tuple(sorted(wq1)), tuple(sorted(wq2)))
                break
        if not ww_all_intersect:
            break

    return OverlapProof(
        checked=True,
        rw_pairs_checked=rw_checked,
        ww_pairs_checked=ww_checked,
        rw_all_intersect=rw_all_intersect,
        ww_all_intersect=ww_all_intersect,
        rw_counterexample=rw_counterexample,
        ww_counterexample=ww_counterexample,
    )


def validate_quorum(
    config: QuorumConfig,
    exhaustive: bool = True,
) -> QuorumValidationResult:
    """Validate a QuorumConfig against domain bounds and Gifford's two rules."""
    n, nr, nw = config.n, config.nr, config.nw
    violations: List[str] = []

    domain_valid = True
    if not (_is_strict_int(n) and _is_strict_int(nr) and _is_strict_int(nw)):
        domain_valid = False
        violations.append("N, NR, and NW must be strict integers (not bool/float).")
    else:
        if n < 1:
            domain_valid = False
            violations.append(f"Domain error: N={n} must be >= 1.")
        if nr < 1 or nr > n:
            domain_valid = False
            violations.append(f"Domain error: NR={nr} must satisfy 1 <= NR <= N ({n}).")
        if nw < 1 or nw > n:
            domain_valid = False
            violations.append(f"Domain error: NW={nw} must satisfy 1 <= NW <= N ({n}).")

    if not domain_valid:
        return QuorumValidationResult(
            config=config,
            domain_valid=False,
            rw_rule_passed=False,
            ww_rule_passed=False,
            is_valid=False,
            min_rw_overlap=0,
            min_ww_overlap=0,
            max_read_failures=0,
            max_write_failures=0,
            max_both_failures=0,
            profile="Invalid",
            violations=violations,
            overlap_proof=OverlapProof(
                checked=False, skipped_reason="Invalid domain parameters"
            ),
        )

    # Exact integer checks avoid floating-point edge issues for odd/even N.
    rw_rule_passed = (nr + nw) > n
    ww_rule_passed = (2 * nw) > n

    if not rw_rule_passed:
        violations.append(
            f"Rule 1 violated: NR + NW = {nr} + {nw} = {nr + nw} <= N ({n}). "
            "Read and write quorums may be disjoint (stale-read risk)."
        )
    if not ww_rule_passed:
        half_str = f"{n / 2:.1f}".rstrip("0").rstrip(".")
        violations.append(
            f"Rule 2 violated: NW = {nw} is NOT > N/2 ({half_str}) "
            f"[2*NW = {2 * nw} <= N ({n})]. "
            "Write quorums may be disjoint (write-write conflict / split-brain risk)."
        )

    is_valid = domain_valid and rw_rule_passed and ww_rule_passed
    min_rw_overlap = max(0, nr + nw - n)
    min_ww_overlap = max(0, 2 * nw - n)
    max_read_failures = n - nr
    max_write_failures = n - nw
    max_both_failures = n - max(nr, nw)
    profile = classify_profile(n, nr, nw, is_valid)
    proof = verify_overlap_exhaustively(n, nr, nw) if exhaustive else None

    return QuorumValidationResult(
        config=config,
        domain_valid=True,
        rw_rule_passed=rw_rule_passed,
        ww_rule_passed=ww_rule_passed,
        is_valid=is_valid,
        min_rw_overlap=min_rw_overlap,
        min_ww_overlap=min_ww_overlap,
        max_read_failures=max_read_failures,
        max_write_failures=max_write_failures,
        max_both_failures=max_both_failures,
        profile=profile,
        violations=violations,
        overlap_proof=proof,
    )


def validate_weighted_quorum(
    weights: List[int],
    vr: int,
    vw: int,
) -> Dict[str, object]:
    """
    Validate general Gifford weighted voting:
        VR + VW > V   and   2 * VW > V, where V = sum(weights).
    """
    if not weights or any(not _is_strict_int(w) or w <= 0 for w in weights):
        raise ValueError("All replica vote weights must be positive integers.")
    if not (_is_strict_int(vr) and _is_strict_int(vw)):
        raise ValueError("VR and VW must be strict integers.")
    total_votes = sum(weights)
    in_bounds = 1 <= vr <= total_votes and 1 <= vw <= total_votes
    rw_ok = in_bounds and (vr + vw > total_votes)
    ww_ok = in_bounds and (2 * vw > total_votes)
    return {
        "weights": list(weights),
        "total_votes": total_votes,
        "vr": vr,
        "vw": vw,
        "rw_rule_passed": rw_ok,
        "ww_rule_passed": ww_ok,
        "is_valid": in_bounds and rw_ok and ww_ok,
        "min_rw_overlap_votes": max(0, vr + vw - total_votes),
        "min_ww_overlap_votes": max(0, 2 * vw - total_votes),
    }


def enumerate_quorum_space(n: int) -> List[QuorumValidationResult]:
    """Return validation results for every (NR, NW) pair in 1..N x 1..N."""
    if not _is_strict_int(n) or n < 1:
        raise ValueError(f"N must be a positive integer, got {n!r}")
    results: List[QuorumValidationResult] = []
    for nr in range(1, n + 1):
        for nw in range(1, n + 1):
            results.append(
                validate_quorum(
                    QuorumConfig(n=n, nr=nr, nw=nw, name=f"N{n}_R{nr}_W{nw}"),
                    exhaustive=False,
                )
            )
    return results


def load_configs_from_json(path: Path) -> List[QuorumConfig]:
    """Load a list of QuorumConfig objects from a JSON file."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    configs: List[QuorumConfig] = []
    for item in raw:
        configs.append(
            QuorumConfig(
                n=item["n"],
                nr=item["nr"],
                nw=item["nw"],
                name=item.get("name", f"N{item['n']}_R{item['nr']}_W{item['nw']}"),
                description=item.get("description", ""),
            )
        )
    return configs


def format_validation_detail(result: QuorumValidationResult) -> str:
    """Render a multi-line human-readable validation report for one config."""
    c = result.config
    status = "VALID" if result.is_valid else "INVALID"
    half_str = f"{c.n / 2:.1f}".rstrip("0").rstrip(".") if _is_strict_int(c.n) else "?"
    lines = [
        f"Config '{c.name}': N={c.n}, NR={c.nr}, NW={c.nw}  =>  [{status}] ({result.profile})",
    ]
    if c.description:
        lines.append(f"  Note     : {c.description}")

    if result.domain_valid:
        rw_tag = "PASS" if result.rw_rule_passed else "FAIL"
        ww_tag = "PASS" if result.ww_rule_passed else "FAIL"
        lines.append(
            f"  Rule 1   : [{rw_tag}] NR + NW > N   "
            f"({c.nr} + {c.nw} = {c.nr + c.nw} vs {c.n})  "
            f"| min R-W overlap = {result.min_rw_overlap}"
        )
        lines.append(
            f"  Rule 2   : [{ww_tag}] NW > N / 2    "
            f"({c.nw} vs {half_str}, 2*NW={2 * c.nw} vs {c.n})  "
            f"| min W-W overlap = {result.min_ww_overlap}"
        )
        lines.append(
            f"  FaultTol : Read crashes <= {result.max_read_failures}, "
            f"Write crashes <= {result.max_write_failures}, "
            f"Both <= {result.max_both_failures}"
        )
    else:
        lines.append("  Domain   : [FAIL] Invalid parameter bounds")

    for msg in result.violations:
        lines.append(f"  Violation: {msg}")

    proof = result.overlap_proof
    if proof and proof.checked:
        rw_p = "ALL intersect" if proof.rw_all_intersect else "DISJOINT FOUND"
        ww_p = "ALL intersect" if proof.ww_all_intersect else "DISJOINT FOUND"
        lines.append(
            f"  Proof    : Checked {proof.rw_pairs_checked} (R,W) pairs [{rw_p}], "
            f"{proof.ww_pairs_checked} (W1,W2) pairs [{ww_p}]"
        )
        if proof.rw_counterexample:
            rq, wq = proof.rw_counterexample
            lines.append(
                f"             R-W witness disjoint pair: "
                f"R={{{','.join(rq)}}} vs W={{{','.join(wq)}}}"
            )
        if proof.ww_counterexample:
            w1, w2 = proof.ww_counterexample
            lines.append(
                f"             W-W witness disjoint pair: "
                f"W1={{{','.join(w1)}}} vs W2={{{','.join(w2)}}}"
            )
    elif proof and proof.skipped_reason:
        lines.append(f"  Proof    : Skipped ({proof.skipped_reason})")

    return "\n".join(lines)


def format_validation_table(results: Iterable[QuorumValidationResult]) -> str:
    """Render a compact ASCII summary table for multiple validation results."""
    header = (
        f"{'Config':<23} {'N':>2} {'NR':>2} {'NW':>2}  "
        f"{'R+W>N':<6} {'W>N/2':<6} {'R-W':>3} {'W-W':>3}  "
        f"{'FT(R/W)':<7} {'Status':<7} {'Profile'}"
    )
    sep = "-" * len(header)
    rows = [header, sep]
    for r in results:
        c = r.config
        rw_s = "PASS" if r.rw_rule_passed else "FAIL"
        ww_s = "PASS" if r.ww_rule_passed else "FAIL"
        status = "VALID" if r.is_valid else "INVALID"
        ft_s = f"{r.max_read_failures}/{r.max_write_failures}" if r.domain_valid else "-/-"
        rows.append(
            f"{c.name:<23} {c.n:>2} {c.nr:>2} {c.nw:>2}  "
            f"{rw_s:<6} {ww_s:<6} {r.min_rw_overlap:>3} {r.min_ww_overlap:>3}  "
            f"{ft_s:<7} {status:<7} {r.profile}"
        )
    return "\n".join(rows)


def format_quorum_matrix(n: int) -> str:
    """Render an NR x NW validity matrix for cluster size N."""
    results = enumerate_quorum_space(n)
    lookup = {(r.config.nr, r.config.nw): r for r in results}

    cell_w = 8
    top_label = f"Quorum Validity Matrix for N={n}  (rows=NR, cols=NW; valid if R+W>{n} and NW>{n/2:g})"
    header = "NR\\NW | " + " | ".join(f"{nw:^{cell_w}}" for nw in range(1, n + 1)) + " |"
    rule = "-" * len(header)
    lines = [top_label, rule, header, rule]

    valid_count = 0
    for nr in range(1, n + 1):
        cells: List[str] = []
        for nw in range(1, n + 1):
            res = lookup[(nr, nw)]
            if res.is_valid:
                valid_count += 1
                cells.append(f"{'OK':^{cell_w}}")
            elif not res.rw_rule_passed and not res.ww_rule_passed:
                cells.append(f"{'X:BOTH':^{cell_w}}")
            elif not res.rw_rule_passed:
                cells.append(f"{'X:R+W':^{cell_w}}")
            else:
                cells.append(f"{'X:W>N/2':^{cell_w}}")
        lines.append(f"{nr:>5} | " + " | ".join(cells) + " |")
    lines.append(rule)
    total = n * n
    lines.append(
        f"Legend: OK = valid ({valid_count}/{total}) | "
        "X:R+W = fails NR+NW>N | X:W>N/2 = fails NW>N/2 | X:BOTH = fails both"
    )
    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Validate Gifford's quorum inequalities (NR + NW > N and NW > N/2)."
    )
    parser.add_argument("--n", type=int, help="Total number of replicas (N).")
    parser.add_argument("--nr", type=int, help="Read quorum size (NR).")
    parser.add_argument("--nw", type=int, help="Write quorum size (NW).")
    parser.add_argument(
        "--matrix",
        type=int,
        metavar="N",
        help="Display the full NR x NW validity matrix for cluster size N.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=Path(__file__).resolve().parent / "configs" / "quorum_configs.json",
        help="Path to JSON file containing quorum configs.",
    )
    parser.add_argument(
        "--no-exhaustive",
        action="store_true",
        help="Skip exhaustive pairwise subset overlap verification.",
    )
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    configure_stdio_utf8()
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    exhaustive = not args.no_exhaustive

    single_args = (args.n, args.nr, args.nw)
    if any(v is not None for v in single_args):
        if any(v is None for v in single_args):
            parser.error("--n, --nr, and --nw must all be provided together.")
        cfg = QuorumConfig(n=args.n, nr=args.nr, nw=args.nw, name="cli_input")
        result = validate_quorum(cfg, exhaustive=exhaustive)
        print(format_validation_detail(result))
        return 0 if result.is_valid else 2

    if args.matrix is not None:
        print(format_quorum_matrix(args.matrix))
        return 0

    if not args.config.exists():
        parser.error(f"Config file not found: {args.config}")

    configs = load_configs_from_json(args.config)
    results = [validate_quorum(c, exhaustive=exhaustive) for c in configs]
    print(f"Loaded {len(results)} configurations from {args.config.name}\n")
    print(format_validation_table(results))
    print()
    print(format_quorum_matrix(5))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
