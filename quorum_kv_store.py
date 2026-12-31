"""
Simulated Quorum-Based Key-Value Store with Versioned Replicas & Console Tracing.

Implements read/write quorum execution following Gifford's voting rules:
  - Write (PUT): read max version from NW replicas, then write (val, max_v + 1) to NW.
  - Read  (GET): read (val, version) from NR replicas, return highest version,
                 detect concurrent version-tie conflicts, and optionally perform read repair.

Course: INT1405 He thong Phan tan - Lecture 06 (PTITHCM)
Author: Nguyen Quoc Duong (N23DCCN150)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from quorum_validator import (
    QuorumConfig,
    QuorumValidationResult,
    format_validation_detail,
    validate_quorum,
)


class InvalidQuorumError(ValueError):
    """Raised when attempting to construct a strict store with invalid NR/NW/N."""

    def __init__(self, validation: QuorumValidationResult) -> None:
        self.validation = validation
        super().__init__(format_validation_detail(validation))


@dataclass(frozen=True)
class VersionedValue:
    """Value stored at a replica along with monotonic version metadata."""

    value: str
    version: int
    writer: str

    def short_str(self) -> str:
        return f"{self.value} (v{self.version}, {self.writer})"


@dataclass
class ReplicaNode:
    """Single simulated storage replica."""

    replica_id: str
    alive: bool = True
    partition_group: str = "DEFAULT"
    data: Dict[str, VersionedValue] = field(default_factory=dict)

    def status_label(self) -> str:
        if not self.alive:
            return "DOWN"
        if self.partition_group != "DEFAULT":
            return f"UP({self.partition_group})"
        return "UP"


@dataclass(frozen=True)
class WriteResult:
    """Outcome of a quorum PUT operation."""

    success: bool
    key: str
    value: str
    version: Optional[int]
    quorum_used: Tuple[str, ...]
    observed_versions: Dict[str, int]
    overlap_with_prev_write: Tuple[str, ...]
    stale_replicas: Tuple[str, ...]
    simulated_cost_units: int
    error: str = ""


@dataclass(frozen=True)
class ReadResult:
    """Outcome of a quorum GET operation."""

    success: bool
    key: str
    value: Optional[str]
    version: Optional[int]
    quorum_used: Tuple[str, ...]
    responses: Dict[str, Optional[VersionedValue]]
    overlap_with_last_write: Tuple[str, ...]
    repaired_replicas: Tuple[str, ...]
    conflict_detected: bool
    stale_read: bool
    simulated_cost_units: int
    error: str = ""


class QuorumKVStore:
    """
    Simulated replicated key-value store executing Gifford read/write quorums.

    By default (enforce_quorum=True), refuses invalid configurations.
    Set enforce_quorum=False ONLY to demonstrate anomalies (stale reads or
    write-write conflicts) when Gifford's inequalities are violated.
    """

    def __init__(
        self,
        config: QuorumConfig,
        enforce_quorum: bool = True,
        verbose: bool = True,
        read_repair_enabled: bool = True,
    ) -> None:
        self.validation = validate_quorum(config, exhaustive=True)
        if enforce_quorum and not self.validation.is_valid:
            raise InvalidQuorumError(self.validation)

        self.config = config
        self.enforce_quorum = enforce_quorum
        self.verbose = verbose
        self.read_repair_enabled = read_repair_enabled
        self.replicas: Dict[str, ReplicaNode] = {
            rid: ReplicaNode(replica_id=rid) for rid in config.replica_ids()
        }
        # Ground-truth tracker purely for anomaly detection/educational trace output.
        self._ground_truth_latest: Dict[str, VersionedValue] = {}
        self._last_write_quorum: Dict[str, Tuple[str, ...]] = {}
        self._event_log: List[str] = []

    def _emit(self, message: str) -> None:
        self._event_log.append(message)
        if self.verbose:
            print(message)

    @property
    def event_log(self) -> List[str]:
        return list(self._event_log)

    def _reachable_nodes(self, partition_group: Optional[str]) -> List[ReplicaNode]:
        nodes: List[ReplicaNode] = []
        for node in self.replicas.values():
            if not node.alive:
                continue
            if partition_group is not None and node.partition_group != partition_group:
                continue
            nodes.append(node)
        return nodes

    def _select_quorum(
        self,
        required: int,
        target_replicas: Optional[Sequence[str]],
        partition_group: Optional[str],
    ) -> Tuple[Optional[List[ReplicaNode]], str]:
        reachable = {n.replica_id: n for n in self._reachable_nodes(partition_group)}

        if target_replicas is not None:
            if len(set(target_replicas)) != len(target_replicas):
                return None, "Duplicate replica IDs specified in target_replicas."
            if len(target_replicas) != required:
                return (
                    None,
                    f"Target quorum size {len(target_replicas)} != required {required}.",
                )
            unavailable = [rid for rid in target_replicas if rid not in reachable]
            if unavailable:
                return (
                    None,
                    f"Target replica(s) unreachable/down: {unavailable}",
                )
            return [reachable[rid] for rid in target_replicas], ""

        if len(reachable) < required:
            scope = f" in partition '{partition_group}'" if partition_group else ""
            return (
                None,
                f"Insufficient reachable replicas{scope}: "
                f"{len(reachable)} UP < required quorum {required}",
            )
        selected = list(reachable.values())[:required]
        return selected, ""

    def crash_replica(self, replica_id: str) -> None:
        node = self.replicas[replica_id]
        node.alive = False
        self._emit(f"[CRASH]   {replica_id} -> DOWN")

    def recover_replica(self, replica_id: str) -> None:
        node = self.replicas[replica_id]
        node.alive = True
        self._emit(f"[RECOVER] {replica_id} -> UP (data retained, may be lagging)")

    def set_partition(self, groups: Dict[str, str]) -> None:
        """Assign replicas to named network partition groups."""
        for rid, node in self.replicas.items():
            node.partition_group = groups.get(rid, "DEFAULT")
        summary = ", ".join(
            f"{rid}:{node.partition_group}" for rid, node in self.replicas.items()
        )
        self._emit(f"[PART]    Network partitions set -> {summary}")

    def heal_partitions(self) -> None:
        for node in self.replicas.values():
            node.partition_group = "DEFAULT"
        self._emit("[HEAL]    All network partitions healed -> DEFAULT")

    def put(
        self,
        key: str,
        value: str,
        writer: str = "C1",
        target_replicas: Optional[Sequence[str]] = None,
        partition_group: Optional[str] = None,
    ) -> WriteResult:
        """Execute a quorum write (PUT) contacting NW replicas."""
        nw = self.config.nw
        quorum, err = self._select_quorum(nw, target_replicas, partition_group)
        if quorum is None:
            self._emit(
                f"[WRITE]   ABORT  key='{key}' val='{value}' ({writer}) | {err}"
            )
            return WriteResult(
                success=False,
                key=key,
                value=value,
                version=None,
                quorum_used=(),
                observed_versions={},
                overlap_with_prev_write=(),
                stale_replicas=(),
                simulated_cost_units=0,
                error=err,
            )

        quorum_ids = tuple(n.replica_id for n in quorum)
        prev_wq = set(self._last_write_quorum.get(key, ()))
        overlap_ww = tuple(sorted(prev_wq & set(quorum_ids)))

        # Phase 1: discover highest version among the NW replicas in this quorum.
        observed_versions: Dict[str, int] = {}
        max_ver = 0
        for node in quorum:
            entry = node.data.get(key)
            ver = entry.version if entry is not None else 0
            observed_versions[node.replica_id] = ver
            if ver > max_ver:
                max_ver = ver

        # Phase 2: commit new versioned value to every replica in the write quorum.
        new_ver = max_ver + 1
        record = VersionedValue(value=value, version=new_ver, writer=writer)
        for node in quorum:
            node.data[key] = record

        stale_ids = tuple(
            rid for rid in self.replicas.keys() if rid not in set(quorum_ids)
        )
        self._last_write_quorum[key] = quorum_ids
        gt = self._ground_truth_latest.get(key)
        if gt is None or new_ver >= gt.version:
            self._ground_truth_latest[key] = record

        overlap_note = ""
        if prev_wq:
            if overlap_ww:
                overlap_note = f" | W-W overlap={list(overlap_ww)}"
            else:
                overlap_note = " | W-W overlap=NONE [SPLIT-BRAIN RISK]"

        obs_str = ", ".join(f"{k}:v{v}" for k, v in observed_versions.items())
        self._emit(
            f"[WRITE]   OK     key='{key}' val='{value}' -> v{new_ver} ({writer}) | "
            f"W={list(quorum_ids)} ({nw}/{self.config.n}) | seen=[{obs_str}]"
            f"{overlap_note}"
        )

        # Simulated message cost: 2 phases (read version + write commit) across NW nodes.
        return WriteResult(
            success=True,
            key=key,
            value=value,
            version=new_ver,
            quorum_used=quorum_ids,
            observed_versions=observed_versions,
            overlap_with_prev_write=overlap_ww,
            stale_replicas=stale_ids,
            simulated_cost_units=2 * nw,
        )

    def get(
        self,
        key: str,
        reader: str = "C2",
        target_replicas: Optional[Sequence[str]] = None,
        partition_group: Optional[str] = None,
        read_repair: Optional[bool] = None,
    ) -> ReadResult:
        """Execute a quorum read (GET) contacting NR replicas."""
        nr = self.config.nr
        do_repair = self.read_repair_enabled if read_repair is None else read_repair

        quorum, err = self._select_quorum(nr, target_replicas, partition_group)
        if quorum is None:
            self._emit(f"[READ]    ABORT  key='{key}' ({reader}) | {err}")
            return ReadResult(
                success=False,
                key=key,
                value=None,
                version=None,
                quorum_used=(),
                responses={},
                overlap_with_last_write=(),
                repaired_replicas=(),
                conflict_detected=False,
                stale_read=False,
                simulated_cost_units=0,
                error=err,
            )

        quorum_ids = tuple(n.replica_id for n in quorum)
        last_wq = set(self._last_write_quorum.get(key, ()))
        overlap_rw = tuple(sorted(last_wq & set(quorum_ids)))

        responses: Dict[str, Optional[VersionedValue]] = {
            n.replica_id: n.data.get(key) for n in quorum
        }
        present = [val for val in responses.values() if val is not None]

        if not present:
            gt = self._ground_truth_latest.get(key)
            stale_read = gt is not None
            resp_str = ", ".join(f"{k}:<empty>" for k in quorum_ids)
            tag = "STALE!" if stale_read else "MISS  "
            self._emit(
                f"[READ]    {tag} key='{key}' -> None ({reader}) | "
                f"R={list(quorum_ids)} ({nr}/{self.config.n}) | seen=[{resp_str}]"
            )
            return ReadResult(
                success=True,
                key=key,
                value=None,
                version=None,
                quorum_used=quorum_ids,
                responses=responses,
                overlap_with_last_write=overlap_rw,
                repaired_replicas=(),
                conflict_detected=False,
                stale_read=stale_read,
                simulated_cost_units=nr,
            )

        max_ver = max(v.version for v in present)
        top_entries = [v for v in present if v.version == max_ver]
        distinct_top_vals = sorted({v.value for v in top_entries})
        conflict = len(distinct_top_vals) > 1
        winner = top_entries[0]

        gt = self._ground_truth_latest.get(key)
        stale_read = (
            not conflict
            and gt is not None
            and (
                winner.version < gt.version
                or (winner.version == gt.version and winner.value != gt.value)
            )
        )

        # Read repair only when there is no conflicting tie at max_ver.
        repaired: List[str] = []
        if do_repair and not conflict:
            for node in quorum:
                cur = node.data.get(key)
                if cur is None or cur.version < winner.version:
                    node.data[key] = winner
                    repaired.append(node.replica_id)

        resp_parts = [
            f"{rid}:{val.value}@v{val.version}" if val else f"{rid}:<empty>"
            for rid, val in responses.items()
        ]
        overlap_note = ""
        if last_wq:
            overlap_note = (
                f" | R-W overlap={list(overlap_rw)}"
                if overlap_rw
                else " | R-W overlap=NONE"
            )

        if conflict:
            tag = "CONFL!"
            val_desc = f"TIE {distinct_top_vals} @v{max_ver}"
        elif stale_read:
            tag = "STALE!"
            val_desc = (
                f"'{winner.value}' (v{winner.version}) "
                f"[expected '{gt.value}' (v{gt.version})]"
            )
        else:
            tag = "OK    "
            val_desc = f"'{winner.value}' (v{winner.version})"

        self._emit(
            f"[READ]    {tag} key='{key}' -> {val_desc} ({reader}) | "
            f"R={list(quorum_ids)} ({nr}/{self.config.n}) | "
            f"seen=[{', '.join(resp_parts)}]{overlap_note}"
        )
        if repaired:
            self._emit(
                f"[REPAIR]  Read-repair propagated '{winner.value}' (v{winner.version}) "
                f"to {repaired}"
            )

        return ReadResult(
            success=True,
            key=key,
            value=winner.value,
            version=winner.version,
            quorum_used=quorum_ids,
            responses=responses,
            overlap_with_last_write=overlap_rw,
            repaired_replicas=tuple(repaired),
            conflict_detected=conflict,
            stale_read=stale_read,
            simulated_cost_units=nr + len(repaired),
        )

    def format_snapshot(self, keys: Optional[Sequence[str]] = None) -> str:
        """Render an ASCII table of replica states and stored key-value versions."""
        if keys is None:
            key_set = set()
            for node in self.replicas.values():
                key_set.update(node.data.keys())
            keys = sorted(key_set)
        if not keys:
            return "  (all replicas empty)"

        col_w = 18
        header = f"  {'Node':<5} {'Status':<10} | " + " | ".join(
            f"{k:<{col_w}}" for k in keys
        ) + " |"
        sep = "  " + "-" * (len(header) - 2)
        lines = [sep, header, sep]
        for rid, node in self.replicas.items():
            cells = []
            for k in keys:
                entry = node.data.get(k)
                cell = f"{entry.value}@v{entry.version}({entry.writer})" if entry else "<empty>"
                cells.append(f"{cell:<{col_w}}")
            lines.append(
                f"  {rid:<5} {node.status_label():<10} | " + " | ".join(cells) + " |"
            )
        lines.append(sep)
        return "\n".join(lines)

    def print_snapshot(self, keys: Optional[Sequence[str]] = None) -> None:
        print(self.format_snapshot(keys))
