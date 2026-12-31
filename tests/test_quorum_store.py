"""Unit tests for Gifford's quorum validator and simulated quorum KV store."""

from __future__ import annotations

import itertools
import unittest
from pathlib import Path

from quorum_kv_store import InvalidQuorumError, QuorumKVStore
from quorum_validator import (
    QuorumConfig,
    enumerate_quorum_space,
    load_configs_from_json,
    validate_quorum,
    validate_weighted_quorum,
)


class TestQuorumValidator(unittest.TestCase):
    def test_valid_classic_configs(self) -> None:
        cases = [
            (3, 2, 2, "Balanced"),
            (5, 3, 3, "Balanced"),
            (5, 2, 4, "Read-Heavy"),
            (5, 1, 5, "ROWA (Extreme Read-Heavy)"),
            (5, 4, 3, "Write-Favored"),
            (5, 5, 5, "Strict All (R=W=N)"),
            (7, 5, 4, "Write-Favored"),
        ]
        for n, nr, nw, expected_profile in cases:
            with self.subTest(n=n, nr=nr, nw=nw):
                res = validate_quorum(QuorumConfig(n, nr, nw), exhaustive=True)
                self.assertTrue(res.is_valid)
                self.assertTrue(res.rw_rule_passed)
                self.assertTrue(res.ww_rule_passed)
                self.assertEqual(res.profile, expected_profile)
                self.assertGreaterEqual(res.min_rw_overlap, 1)
                self.assertGreaterEqual(res.min_ww_overlap, 1)
                self.assertTrue(res.overlap_proof.checked)
                self.assertTrue(res.overlap_proof.rw_all_intersect)
                self.assertTrue(res.overlap_proof.ww_all_intersect)

    def test_invalid_rule_violations_and_witnesses(self) -> None:
        # Fails both rules.
        r_both = validate_quorum(QuorumConfig(5, 2, 2), exhaustive=True)
        self.assertFalse(r_both.is_valid)
        self.assertFalse(r_both.rw_rule_passed)
        self.assertFalse(r_both.ww_rule_passed)
        self.assertIsNotNone(r_both.overlap_proof.rw_counterexample)
        self.assertIsNotNone(r_both.overlap_proof.ww_counterexample)
        rq, wq = r_both.overlap_proof.rw_counterexample
        self.assertEqual(set(rq) & set(wq), set())
        w1, w2 = r_both.overlap_proof.ww_counterexample
        self.assertEqual(set(w1) & set(w2), set())

        # Passes NW > N/2, fails NR + NW > N.
        r_rw = validate_quorum(QuorumConfig(5, 2, 3), exhaustive=True)
        self.assertFalse(r_rw.is_valid)
        self.assertFalse(r_rw.rw_rule_passed)
        self.assertTrue(r_rw.ww_rule_passed)
        self.assertIsNotNone(r_rw.overlap_proof.rw_counterexample)
        self.assertIsNone(r_rw.overlap_proof.ww_counterexample)

        # Even N exact tie boundary: NW == N/2 must fail strict inequality.
        r_tie = validate_quorum(QuorumConfig(4, 3, 2), exhaustive=True)
        self.assertFalse(r_tie.is_valid)
        self.assertTrue(r_tie.rw_rule_passed)
        self.assertFalse(r_tie.ww_rule_passed)
        self.assertIsNone(r_tie.overlap_proof.rw_counterexample)
        self.assertIsNotNone(r_tie.overlap_proof.ww_counterexample)

        # Unsafe write-heavy: NR+NW > N passes, NW > N/2 fails.
        r_wh = validate_quorum(QuorumConfig(5, 4, 2), exhaustive=True)
        self.assertFalse(r_wh.is_valid)
        self.assertTrue(r_wh.rw_rule_passed)
        self.assertFalse(r_wh.ww_rule_passed)

    def test_domain_validation_rejects_bad_bounds_and_types(self) -> None:
        for bad in [
            QuorumConfig(0, 1, 1),
            QuorumConfig(5, 0, 3),
            QuorumConfig(5, 3, 0),
            QuorumConfig(5, 6, 3),
            QuorumConfig(5, 3, 6),
            QuorumConfig(5, True, 3),  # type: ignore[arg-type]
            QuorumConfig(5, 3.0, 3),   # type: ignore[arg-type]
        ]:
            with self.subTest(config=bad):
                res = validate_quorum(bad, exhaustive=True)
                self.assertFalse(res.domain_valid)
                self.assertFalse(res.is_valid)

    def test_enumerate_quorum_space_counts(self) -> None:
        # For N=5: valid NW in {3,4,5}.
        # NW=3 -> NR in {3,4,5} (3); NW=4 -> NR in {2,3,4,5} (4); NW=5 -> NR in {1..5} (5).
        # Total valid = 12 out of 25.
        res_5 = enumerate_quorum_space(5)
        self.assertEqual(len(res_5), 25)
        self.assertEqual(sum(1 for r in res_5 if r.is_valid), 12)

        # For N=4: valid NW in {3,4}.
        # NW=3 -> NR in {2,3,4} (3); NW=4 -> NR in {1,2,3,4} (4). Total valid = 7 out of 16.
        res_4 = enumerate_quorum_space(4)
        self.assertEqual(len(res_4), 16)
        self.assertEqual(sum(1 for r in res_4 if r.is_valid), 7)

    def test_json_sample_configs_match_expectations(self) -> None:
        import json

        cfg_path = Path(__file__).resolve().parent.parent / "configs" / "quorum_configs.json"
        raw = json.loads(cfg_path.read_text(encoding="utf-8"))
        configs = load_configs_from_json(cfg_path)
        self.assertEqual(len(raw), len(configs))
        for item, cfg in zip(raw, configs):
            res = validate_quorum(cfg, exhaustive=True)
            self.assertEqual(res.is_valid, item["expected_valid"], msg=cfg.name)

    def test_weighted_quorum_validation(self) -> None:
        ok = validate_weighted_quorum([2, 2, 1, 1, 1], vr=3, vw=5)
        self.assertTrue(ok["is_valid"])
        self.assertEqual(ok["min_rw_overlap_votes"], 1)
        self.assertEqual(ok["min_ww_overlap_votes"], 3)

        bad = validate_weighted_quorum([2, 2, 1, 1, 1], vr=4, vw=3)
        self.assertFalse(bad["is_valid"])
        self.assertFalse(bad["rw_rule_passed"])
        self.assertFalse(bad["ww_rule_passed"])


class TestQuorumKVStore(unittest.TestCase):
    def test_strict_mode_rejects_invalid_quorum(self) -> None:
        for cfg in [QuorumConfig(5, 2, 2), QuorumConfig(4, 3, 2), QuorumConfig(5, 5, 1)]:
            with self.subTest(cfg=cfg):
                with self.assertRaises(InvalidQuorumError):
                    QuorumKVStore(cfg, enforce_quorum=True, verbose=False)

    def test_all_read_write_combinations_always_linearize_for_valid_config(self) -> None:
        # Exhaustively prove for N=5, NR=2, NW=4 that EVERY read quorum sees the latest write.
        cfg = QuorumConfig(5, 2, 4, "read_heavy_5")
        replicas = cfg.replica_ids()
        for wq in itertools.combinations(replicas, cfg.nw):
            for rq in itertools.combinations(replicas, cfg.nr):
                store = QuorumKVStore(cfg, verbose=False)
                w1 = store.put("k", "v1", writer="C1", target_replicas=wq)
                self.assertTrue(w1.success)
                self.assertEqual(w1.version, 1)
                r1 = store.get("k", reader="C2", target_replicas=rq, read_repair=False)
                self.assertTrue(r1.success)
                self.assertEqual(r1.value, "v1")
                self.assertEqual(r1.version, 1)
                self.assertFalse(r1.stale_read)
                self.assertGreaterEqual(len(r1.overlap_with_last_write), 1)

    def test_balanced_monotonic_versions_and_read_repair(self) -> None:
        store = QuorumKVStore(QuorumConfig(5, 3, 3), verbose=False)
        w1 = store.put("u", "Alice", writer="C1", target_replicas=["R1", "R2", "R3"])
        w2 = store.put("u", "Bob", writer="C2", target_replicas=["R3", "R4", "R5"])
        self.assertEqual(w1.version, 1)
        self.assertEqual(w2.version, 2)
        self.assertEqual(w2.overlap_with_prev_write, ("R3",))

        r = store.get("u", reader="C3", target_replicas=["R1", "R2", "R4"])
        self.assertEqual(r.value, "Bob")
        self.assertEqual(r.version, 2)
        self.assertEqual(set(r.repaired_replicas), {"R1", "R2"})
        self.assertEqual(store.replicas["R1"].data["u"].value, "Bob")
        self.assertEqual(store.replicas["R2"].data["u"].version, 2)

    def test_crash_tolerance_balanced_vs_read_heavy_vs_rowa(self) -> None:
        # ROWA (1, 5): 1 crash breaks writes, reads still work.
        s_rowa = QuorumKVStore(QuorumConfig(5, 1, 5), verbose=False)
        self.assertTrue(s_rowa.put("k", "1").success)
        s_rowa.crash_replica("R5")
        self.assertFalse(s_rowa.put("k", "2").success)
        self.assertTrue(s_rowa.get("k").success)

        # Read-Heavy (2, 4): 2 crashes break writes, reads work even with 3 crashes.
        s_rh = QuorumKVStore(QuorumConfig(5, 2, 4), verbose=False)
        self.assertTrue(s_rh.put("k", "1").success)
        s_rh.crash_replica("R5")
        self.assertTrue(s_rh.put("k", "2").success)
        s_rh.crash_replica("R4")
        self.assertFalse(s_rh.put("k", "3").success)
        self.assertTrue(s_rh.get("k").success)
        s_rh.crash_replica("R3")
        self.assertTrue(s_rh.get("k").success)
        s_rh.crash_replica("R2")
        self.assertFalse(s_rh.get("k").success)

        # Balanced (3, 3): survives 2 crashes for both, blocks on 3rd.
        s_bal = QuorumKVStore(QuorumConfig(5, 3, 3), verbose=False)
        self.assertTrue(s_bal.put("k", "1").success)
        s_bal.crash_replica("R4")
        s_bal.crash_replica("R5")
        self.assertTrue(s_bal.put("k", "2").success)
        self.assertEqual(s_bal.get("k").value, "2")
        s_bal.crash_replica("R3")
        self.assertFalse(s_bal.put("k", "3").success)
        self.assertFalse(s_bal.get("k").success)

    def test_stale_read_anomaly_when_rw_rule_violated(self) -> None:
        # Pure Rule 1 failure (NW=3 > 2.5 passes, NR+NW=5 <= 5 fails): v1 < v2 stale read.
        store_rw = QuorumKVStore(QuorumConfig(5, 2, 3), enforce_quorum=False, verbose=False)
        w1 = store_rw.put("x", "OLD", writer="C1", target_replicas=["R1", "R2", "R3"])
        w2 = store_rw.put("x", "NEW", writer="C2", target_replicas=["R3", "R4", "R5"])
        self.assertEqual(w1.version, 1)
        self.assertEqual(w2.version, 2)
        res_rw = store_rw.get("x", reader="C3", target_replicas=["R1", "R2"])
        self.assertTrue(res_rw.stale_read)
        self.assertEqual(res_rw.value, "OLD")
        self.assertEqual(res_rw.version, 1)
        self.assertEqual(res_rw.overlap_with_last_write, ())

        # Combined Rule 1 + Rule 2 failure (N=5, NR=2, NW=2): disjoint writes both v1.
        store_both = QuorumKVStore(QuorumConfig(5, 2, 2), enforce_quorum=False, verbose=False)
        store_both.put("x", "OLD", writer="C1", target_replicas=["R3", "R4"])
        store_both.put("x", "NEW", writer="C2", target_replicas=["R1", "R2"])
        res_both = store_both.get("x", reader="C3", target_replicas=["R3", "R4"])
        self.assertTrue(res_both.stale_read)
        self.assertEqual(res_both.value, "OLD")
        self.assertEqual(res_both.version, 1)
        self.assertEqual(res_both.overlap_with_last_write, ())

    def test_split_brain_conflict_when_ww_rule_violated(self) -> None:
        store = QuorumKVStore(QuorumConfig(4, 3, 2), enforce_quorum=False, verbose=False)
        store.put("doc", "base", writer="C0", target_replicas=["R1", "R3"])
        store.set_partition({"R1": "A", "R2": "A", "R3": "B", "R4": "B"})
        wa = store.put("doc", "A-edit", writer="C1", partition_group="A")
        wb = store.put("doc", "B-edit", writer="C2", partition_group="B")
        self.assertTrue(wa.success and wb.success)
        self.assertEqual(wa.version, 2)
        self.assertEqual(wb.version, 2)
        store.heal_partitions()
        res = store.get("doc", reader="C3", target_replicas=["R1", "R2", "R3"])
        self.assertTrue(res.conflict_detected)


if __name__ == "__main__":
    unittest.main()
