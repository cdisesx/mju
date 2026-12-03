from __future__ import annotations
import copy
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "fixtures" / "virtual-project"
sys.path.insert(0, str(ROOT / "tools"))
from common.core import digest, local_markers, text_hash
from common.loading import plan_reads


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True)+"\n", encoding="utf-8")


class AcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp_obj = tempfile.TemporaryDirectory(prefix="comic-skill-tests-")
        self.tmp = Path(self.tmp_obj.name)

    def tearDown(self):
        self.tmp_obj.cleanup()

    def tool(self, name, *args, expect=0):
        cmd = [sys.executable, str(ROOT / "tools" / name / "main.py"), *map(str, args)]
        cp = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
        if expect is not None:
            self.assertEqual(cp.returncode, expect, msg=f"{cmd}\nSTDOUT:{cp.stdout}\nSTDERR:{cp.stderr}")
        self.assertTrue(cp.stdout.strip(), msg=f"无 JSON 输出: {cp.stderr}")
        return json.loads(cp.stdout.strip().splitlines()[-1])

    def focus_begin(self):
        work = self.tmp / "focus-work"
        state = self.tmp / "state.json"
        shutil.copy(FIX / "narrative" / "state.json", state)
        result = self.tool("focus-loop", "begin", "--input", FIX / "focus" / "packet.json", "--work", work, "--state", state)
        return work, state, result

    def candidate(self, **changes):
        value = load(FIX / "focus" / "candidate.json")
        value.update(changes)
        return value

    def review(self, candidate, name="review.json"):
        path = self.tmp / name
        save(path, {"candidate_hash": digest(candidate), "checker": "human-test", "verdict": "pass",
                    "issues": [], "resolutions": [], "reviewed_at": "test-time"})
        return path

    def commit(self, work, state, candidate, review=None, key="focus-key", extra=(), expect=0):
        cpath = self.tmp / "candidate-run.json"
        save(cpath, candidate)
        review = review or self.review(candidate)
        return self.tool("focus-loop", "commit", "--input", cpath, "--work", work, "--state", state,
                         "--review", review, "--idempotency-key", key, *extra, expect=expect)

    def registry(self, source="empty.json"):
        path = self.tmp / "registry.json"
        shutil.copy(FIX / "registry" / source, path)
        return path

    def ensure_req(self, key="req-1", semantic="character_a.identity", payload="sha256:a", **changes):
        req = {"project_id":"VIRTUAL","kind":"character","semantic_key":semantic,"entity_id":"character_a",
               "parent_id":"parent_a","payload_hash":payload,"id_required":True,"image_required":"yes",
               "derived_from":[],"requester":"test","idempotency_key":key,"classification_confidence":0.9}
        req.update(changes)
        path = self.tmp / f"{key}.json"
        save(path, req)
        return path

    def production_req(self, ident, version=1, key="prod-1"):
        path = self.tmp / f"{key}.json"
        save(path, {"id":ident,"expected_record_version":version,"intake_type":"new","lifecycle":"accepted",
                    "artifact_refs":[{"uri":"memory://artifact","hash":"sha256:artifact"}],
                    "external_mappings":[{"adapter":"fake","id":"NODE_A"}],"verification_ref":"VERIFY_A","idempotency_key":key})
        return path

    def test_L01_single_owner_and_focus_tool(self):
        dispatch = load(FIX / "runtime" / "dispatch.json")
        self.assertEqual(dispatch["skill_id"], "story")
        self.assertEqual(dispatch["tool"], "focus-loop")
        self.assertTrue((ROOT / "tools" / "focus-loop" / "main.py").exists())
        self.assertFalse((ROOT / "skills" / "focus-loop").exists())

    def test_L02_metadata_discovery(self):
        skills = list((ROOT / "skills").iterdir())
        self.assertEqual(len(skills), 7)
        for folder in skills:
            text = (folder / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn(f"name: {folder.name}", text)
            self.assertRegex(text, r"description: .{10,}")

    def test_L03_context_switch_reloads_once(self):
        reads = plan_reads(skill_id="story", skill_version="0.1.0", config_sections=["narrative", "narrative"], active_loads=["story@0.1.0"], context_changed=True)
        self.assertEqual(reads, ["skills/story/SKILL.md", "project-config#narrative"])

    def test_L04_shared_tool_does_not_load_owner(self):
        reads = plan_reads(skill_id="story", skill_version="0.1.0", active_loads=["story@0.1.0"], focus_tool=True)
        self.assertEqual(reads, [])

    def test_L05_version_and_same_context_dedup(self):
        self.assertEqual(plan_reads(skill_id="story", skill_version="0.1.0", active_loads=["story@0.1.0"]), [])
        self.assertEqual(plan_reads(skill_id="story", skill_version="0.2.0", active_loads=["story@0.1.0"]), ["skills/story/SKILL.md"])

    def test_L06_creative_focus_mechanical_batch(self):
        for skill in ("story", "board", "ops"):
            self.assertIn("focus", load(ROOT / "skills" / skill / "contract.yaml")["work_modes"])
        for skill in ("canvas", "ledger", "prompt"):
            self.assertIn("batch", load(ROOT / "skills" / skill / "contract.yaml")["work_modes"])

    def test_F01_begin_binds_required_anchors(self):
        work, _, result = self.focus_begin()
        packet = load(work / "packets" / "PK_U001.json")
        self.assertEqual(result["packet_id"], "PK_U001")
        self.assertEqual(packet["required"], ["REQ_ACTION", "REQ_SYSTEM"])
        self.assertEqual(len(packet["canon_anchors"]), 2)

    def test_F02_valid_candidate_hard_check(self):
        work, _, _ = self.focus_begin()
        result = self.tool("focus-loop", "check", "--input", FIX / "focus" / "candidate.json", "--work", work)
        self.assertEqual(result["hard_status"], "pass")
        self.assertTrue(result["semantic_required"])

    def test_F03_missing_coverage_rejected(self):
        work, _, _ = self.focus_begin()
        candidate = self.candidate(coverage=[])
        path = self.tmp / "bad.json"; save(path, candidate)
        result = self.tool("focus-loop", "check", "--input", path, "--work", work)
        self.assertEqual(result["hard_status"], "fail")

    def test_F04_future_boundary_rejected(self):
        work, _, _ = self.focus_begin()
        candidate = self.candidate()
        candidate["artifact_candidates"][0]["text"] += "未来禁句"
        path = self.tmp / "future.json"; save(path, candidate)
        self.assertEqual(self.tool("focus-loop", "check", "--input", path, "--work", work)["hard_status"], "fail")

    def test_F05_unintentional_repeat_rejected(self):
        work, _, _ = self.focus_begin()
        candidate = self.candidate()
        candidate["artifact_candidates"][0]["text"] = "角色甲抬手。角色甲抬手。系统提示出现。"
        path = self.tmp / "repeat.json"; save(path, candidate)
        self.assertEqual(self.tool("focus-loop", "check", "--input", path, "--work", work)["hard_status"], "fail")

    def test_F06_unknown_knowledge_anchor_rejected(self):
        work, _, _ = self.focus_begin()
        candidate = self.candidate(claims=["UNKNOWN_CANON"])
        path = self.tmp / "unknown.json"; save(path, candidate)
        self.assertEqual(self.tool("focus-loop", "check", "--input", path, "--work", work)["hard_status"], "fail")

    def test_F07_bad_review_hash_does_not_pollute(self):
        work, state, _ = self.focus_begin()
        candidate = self.candidate()
        before = load(state)
        review = self.tmp / "bad-review.json"
        save(review, {"candidate_hash":"sha256:bad","checker":"human-test","verdict":"pass","issues":[],"resolutions":[],"reviewed_at":"test"})
        result = self.commit(work, state, candidate, review=review, expect=1)
        self.assertEqual(result["error"]["code"], "review_hash_mismatch")
        self.assertEqual(load(state), before)
        self.assertFalse((work / "formal").exists())

    def test_F08_atomic_commit_updates_state_and_artifact(self):
        work, state, _ = self.focus_begin()
        result = self.commit(work, state, self.candidate())
        self.assertEqual(result["state_version"], "2")
        self.assertEqual(load(state)["characters"]["角色甲"]["level"], 2)
        self.assertTrue(Path(result["artifact"]["uri"]).exists())

    def test_F09_immutable_candidate_rejected(self):
        work, state, _ = self.focus_begin()
        self.commit(work, state, self.candidate())
        changed = self.candidate()
        changed["artifact_candidates"][0]["text"] += "角色乙点头。"
        result = self.commit(work, state, changed, key="changed-key", expect=1)
        self.assertEqual(result["error"]["code"], "immutable_candidate")

    def test_F10_state_version_conflict_rejected(self):
        work, state, _ = self.focus_begin()
        value = load(state); value["state_version"] = "2"; save(state, value)
        result = self.commit(work, state, self.candidate(), expect=1)
        self.assertEqual(result["error"]["code"], "state_conflict")

    def test_F11_commit_idempotency(self):
        work, state, _ = self.focus_begin()
        first = self.commit(work, state, self.candidate(), key="same-key")
        second = self.commit(work, state, self.candidate(), key="same-key")
        self.assertFalse(first["idempotent"])
        self.assertTrue(second["idempotent"])
        self.assertEqual(load(state)["state_version"], "2")

    def test_F12_interruption_resume_recovers(self):
        work, state, _ = self.focus_begin()
        failed = self.commit(work, state, self.candidate(), extra=("--fail-point", "staged"), expect=1)
        self.assertEqual(failed["error"]["code"], "injected_interruption")
        self.assertEqual(load(state)["state_version"], "1")
        result = self.tool("focus-loop", "resume", "--work", work, "--state", state)
        self.assertTrue(result["recovered"])
        self.assertEqual(load(state)["state_version"], "2")

    def test_F13_resume_returns_next_legal_action(self):
        work, _, _ = self.focus_begin()
        result = self.tool("focus-loop", "resume", "--work", work, "--state", self.tmp / "state.json")
        self.assertEqual(result["next_action"], "submit_candidate")

    def test_F14_anchor_query_cannot_invent_source(self):
        work, _, _ = self.focus_begin()
        result = self.tool("focus-loop", "query", "--work", work, "--packet-id", "PK_U001", "--keys", "unknown_domain", expect=1)
        self.assertEqual(result["error"]["code"], "invalid_anchor_query")

    def test_F15_variant_not_silently_committed_or_counted(self):
        units = load(FIX / "narrative" / "story-units.json")
        variant = next(u for u in units if u["canon_status"] == "variant")
        self.assertFalse(variant["selected"])
        out = self.tmp / "metrics.json"
        result = self.tool("board-metrics", "metrics", "--input", FIX / "storyboard" / "board.json", "--config", FIX / "project.json", "--scope", "U001", "--out", out)
        self.assertEqual(result["shot_count"], 2)
        self.assertNotIn("U_VARIANT", load(out)["scope"])

    def test_F16_registered_anchor_query(self):
        work, _, _ = self.focus_begin()
        result = self.tool("focus-loop", "expand", "--work", work, "--packet-id", "PK_U001", "--keys", "canon_anchors", "state_before")
        self.assertEqual(len(result["anchors"]["canon_anchors"]), 2)
        self.assertEqual(result["invented_anchors"], [])

    def test_R01_existing_id_reuse(self):
        reg = self.registry()
        first = self.tool("registry-engine", "ensure", "--registry", reg, "--input", self.ensure_req("r1a"))
        second = self.tool("registry-engine", "ensure", "--registry", reg, "--input", self.ensure_req("r1b"))
        self.assertEqual(first["outcome"], "new_id")
        self.assertEqual(second["outcome"], "existing_id")
        self.assertEqual(first["id"], second["id"])

    def test_R02_semantic_version_keeps_id(self):
        reg = self.registry()
        first = self.tool("registry-engine", "ensure", "--registry", reg, "--input", self.ensure_req("r2a"))
        second = self.tool("registry-engine", "ensure", "--registry", reg, "--input", self.ensure_req("r2b", payload="sha256:b"))
        self.assertEqual(second["outcome"], "version_only")
        self.assertEqual(first["id"], second["id"])

    def test_R03_parent_conflict_needs_review(self):
        reg = self.registry()
        self.tool("registry-engine", "ensure", "--registry", reg, "--input", self.ensure_req("r3a"))
        result = self.tool("registry-engine", "ensure", "--registry", reg, "--input", self.ensure_req("r3b", parent_id="parent_b"))
        self.assertEqual(result["outcome"], "needs_review")
        self.assertIn("禁止自动改引用", result["review_reason"])

    def test_R04_deferred_semantics(self):
        reg = self.registry()
        result = self.tool("registry-engine", "ensure", "--registry", reg, "--input", self.ensure_req("r4", semantic="temporary_fx", kind="effect", id_required=False, image_required="undecided"))
        self.assertEqual(result["outcome"], "deferred")
        self.assertIsNone(result["id"])

    def test_R05_high_confidence_new_id(self):
        reg = self.registry()
        result = self.tool("registry-engine", "ensure", "--registry", reg, "--input", self.ensure_req("r5"))
        self.assertEqual(result["outcome"], "new_id")
        self.assertEqual(result["id"], "X01")

    def test_R06_low_confidence_needs_review(self):
        reg = self.registry()
        result = self.tool("registry-engine", "ensure", "--registry", reg, "--input", self.ensure_req("r6", classification_confidence=0.1))
        self.assertEqual(result["outcome"], "needs_review")

    def test_R07_concurrent_allocation_has_no_duplicate(self):
        reg = self.registry()
        paths = [self.ensure_req(f"r7-{i}", semantic=f"character_{i}.identity", entity_id=f"character_{i}") for i in range(6)]
        def run(path):
            return self.tool("registry-engine", "ensure", "--registry", reg, "--input", path)
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(run, paths))
        ids = [r["id"] for r in results]
        self.assertEqual(len(set(ids)), 6)
        self.assertEqual(len(load(reg)["records"]), 6)

    def test_R08_production_optimistic_lock(self):
        reg = self.registry()
        ident = self.tool("registry-engine", "ensure", "--registry", reg, "--input", self.ensure_req("r8"))["id"]
        result = self.tool("registry-engine", "commit-production", "--registry", reg, "--input", self.production_req(ident, version=0), expect=1)
        self.assertEqual(result["error"]["code"], "record_conflict")

    def test_R09_production_commit_idempotency(self):
        reg = self.registry()
        ident = self.tool("registry-engine", "ensure", "--registry", reg, "--input", self.ensure_req("r9"))["id"]
        req = self.production_req(ident, key="prod-same")
        first = self.tool("registry-engine", "commit-production", "--registry", reg, "--input", req)
        second = self.tool("registry-engine", "commit-production", "--registry", reg, "--input", req)
        self.assertFalse(first["idempotent"])
        self.assertTrue(second["idempotent"])
        self.assertEqual(load(reg)["records"][ident]["record_version"], 2)

    def test_R10_unknown_write_recovers_by_request_key(self):
        reg = self.registry()
        req = self.ensure_req("r10-same")
        first = self.tool("registry-engine", "ensure", "--registry", reg, "--input", req)
        second = self.tool("registry-engine", "ensure", "--registry", reg, "--input", req)
        self.assertTrue(second["idempotent"])
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(len(load(reg)["records"]), 1)

    def test_R11_reconcile_reports_missing_false_complete_stray(self):
        reg = self.registry()
        ident = self.tool("registry-engine", "ensure", "--registry", reg, "--input", self.ensure_req("r11"))["id"]
        self.tool("registry-engine", "commit-production", "--registry", reg, "--input", self.production_req(ident))
        actual = self.tmp / "actual.json"; save(actual, {"artifacts":{"STRAY":{"hash":"sha256:stray"}}})
        result = self.tool("registry-engine", "reconcile", "--registry", reg, "--input", actual, "--mode", "inspect", "--out", self.tmp / "reconcile.json")
        self.assertEqual(result["missing"], 1)
        self.assertEqual(result["false_complete"], 1)
        self.assertEqual(result["stray"], 1)

    def test_R12_reviewed_deferred_can_allocate_without_reuse(self):
        reg = self.registry()
        req = self.ensure_req("r12", classification_confidence=0.1)
        self.tool("registry-engine", "ensure", "--registry", reg, "--input", req)
        review = self.tmp / "registry-review.json"; save(review, {"request_key":"r12","approved":True,"reviewer":"human-test","requested_id":"X09"})
        result = self.tool("registry-engine", "apply-review", "--registry", reg, "--input", review)
        self.assertEqual(result["id"], "X09")
        self.assertEqual(self.tool("registry-engine", "get", "--registry", reg, "--id", "X09")["record_version"], 1)

    def test_T01_runtime_capability_gate(self):
        result = self.tool("prompt-ir", "render", "--input", FIX / "prompt" / "ir.json", "--style", FIX / "assets" / "style-profile.json", "--capability", FIX / "runtime" / "capability-b.json", "--out", self.tmp / "render.json", expect=1)
        self.assertEqual(result["error"]["code"], "unsupported_mode")

    def test_T02_fake_store_authorization_and_unknown_recovery(self):
        spec = importlib.util.spec_from_file_location("fake_store", FIX / "runtime" / "fake_node_store.py")
        module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        store = module.FakeNodeStore()
        node = {"id":"NODE_A","x":0,"y":0,"width":100,"height":100}
        with self.assertRaises(PermissionError): store.create_node(node, idempotency_key="w0", write_authorized=False)
        store.create_node(node, idempotency_key="w1", write_authorized=True)
        with self.assertRaises(module.UnknownWriteResult): store.create_node({**node,"id":"NODE_B"}, idempotency_key="w2", write_authorized=True, fail_after_write=True)
        self.assertEqual(store.recover("w2")["external_refs"], ["NODE_B"])
        with self.assertRaises(PermissionError): store.generate(["NODE_A"], {"approved_node_ids":[],"max_tasks":1,"batch_id":"B1","model":"model-a"})
        self.assertEqual(store.generate(["NODE_A"], {"approved_node_ids":["NODE_A"],"max_tasks":1,"batch_id":"B1","model":"model-a"})["status"], "waiting")

    def test_T03_unknown_reference_rejected(self):
        ir = load(FIX / "prompt" / "ir.json"); ir["refs"][0]["entity_or_asset_ref"] = "R99"
        path = self.tmp / "bad-ir.json"; save(path, ir)
        result = self.tool("prompt-ir", "validate", "--input", path, "--registry", FIX / "registry" / "assets.json", expect=1)
        self.assertEqual(result["error"]["code"], "prompt_ir_invalid")

    def test_T04_visible_character_mismatch_rejected(self):
        ir = load(FIX / "prompt" / "ir.json"); ir["refs"][1]["visible_characters"] = ["角色乙"]
        path = self.tmp / "visible-ir.json"; save(path, ir)
        self.assertEqual(self.tool("prompt-ir", "validate", "--input", path, expect=1)["error"]["code"], "prompt_ir_invalid")

    def test_T05_dialogue_hash_mismatch_rejected(self):
        ir = load(FIX / "prompt" / "ir.json"); ir["dialogue"][0]["text_hash"] = "sha256:bad"
        path = self.tmp / "hash-ir.json"; save(path, ir)
        self.assertEqual(self.tool("prompt-ir", "validate", "--input", path, expect=1)["error"]["code"], "prompt_ir_invalid")

    def test_T06_ir_versions_and_references_validate(self):
        result = self.tool("prompt-ir", "validate", "--input", FIX / "prompt" / "ir.json", "--registry", FIX / "registry" / "assets.json")
        self.assertEqual(result["reference_count"], 2)
        self.assertEqual(result["dialogue_count"], 1)

    def test_T08_m_background_without_reason_rejected(self):
        ir = load(FIX / "prompt" / "ir.json"); ir["refs"][0]["entity_or_asset_ref"] = "M01"
        path = self.tmp / "m-bg-ir.json"; save(path, ir)
        result = self.tool("prompt-ir", "validate", "--input", path, expect=1)
        self.assertIn("m_reason", result["error"]["message"])

    def test_T09_multi_camera_requires_layout(self):
        ir = load(FIX / "prompt" / "ir.json")
        ir["extensions"]["scene_meta"] = {"true_cameras": 2, "layout_ref": "L10"}
        path = self.tmp / "multi-ir.json"; save(path, ir)
        result = self.tool("prompt-ir", "validate", "--input", path, expect=1)
        self.assertIn("平面布局", result["error"]["message"])

    def test_T10_missing_scene_meta_rejected(self):
        ir = load(FIX / "prompt" / "ir.json"); ir["extensions"].pop("scene_meta")
        path = self.tmp / "nometa-ir.json"; save(path, ir)
        result = self.tool("prompt-ir", "validate", "--input", path, expect=1)
        self.assertIn("scene_meta", result["error"]["message"])

    def test_T11_single_camera_must_mark_no_layout(self):
        ir = load(FIX / "prompt" / "ir.json")
        ir["extensions"]["scene_meta"] = {"true_cameras": 1, "layout_ref": "L10"}
        path = self.tmp / "onecam-ir.json"; save(path, ir)
        result = self.tool("prompt-ir", "validate", "--input", path, expect=1)
        self.assertIn("单机位", result["error"]["message"])

    def test_T12_image_reference_cap_ten(self):
        ir = load(FIX / "prompt" / "ir.json")
        for i in range(9):
            ir["refs"].append({"entity_or_asset_ref": "P0%d" % i, "slot": "prop_%d" % i, "role": "prop",
                               "source_role": "selected_version", "inherit": [], "exclude": [],
                               "visible_characters": []})
        path = self.tmp / "many-refs-ir.json"; save(path, ir)
        result = self.tool("prompt-ir", "validate", "--input", path, expect=1)
        self.assertIn("超过上限", result["error"]["message"])

    def test_T07_snapshot_and_diff_match(self):
        expected = self.tmp / "expected.json"; actual = self.tmp / "actual.json"
        self.tool("prompt-ir", "render", "--input", FIX / "prompt" / "ir.json", "--style", FIX / "assets" / "style-profile.json", "--capability", FIX / "runtime" / "capability-a.json", "--out", expected)
        self.tool("prompt-ir", "render", "--input", FIX / "prompt" / "ir.json", "--style", FIX / "assets" / "style-profile.json", "--capability", FIX / "runtime" / "capability-a.json", "--out", actual)
        self.assertEqual(self.tool("prompt-ir", "diff", "--expected", expected, "--actual", actual)["diff_status"], "match")
        snapshot = self.tool("prompt-ir", "snapshot", "--input", FIX / "prompt" / "ir.json", "--render", expected, "--out", self.tmp / "snapshot.json")
        self.assertIn("rendered_text_hash", snapshot)

    def test_T08_layout_plan_uses_real_geometry_without_write(self):
        plan = self.tmp / "layout.json"
        result = self.tool("tv-integrity", "plan-layout", "--input", FIX / "runtime" / "canvas-plan.json", "--out", plan)
        self.assertTrue(result["plan_only"])
        nodes = load(plan)["nodes"]
        self.assertTrue(all("x" in n and "y" in n for n in nodes))
        check = self.tool("tv-integrity", "check-layout", "--input", plan, "--out", self.tmp / "layout-report.json")
        self.assertEqual(check["layout_status"], "pass")

    def test_T09_text_reference_and_binding_mismatch(self):
        result = self.tool("tv-integrity", "verify-text", "--input", FIX / "runtime" / "text-integrity.json", "--out", self.tmp / "text-report.json")
        self.assertEqual(result["text_status"], "mismatch")
        self.assertFalse(result["reference_order_match"])
        self.assertFalse(result["bindings_match"])

    def test_T10_unmodified_prompt_hash_match(self):
        render = self.tmp / "render.json"
        self.tool("prompt-ir", "render", "--input", FIX / "prompt" / "ir.json", "--style", FIX / "assets" / "style-profile.json", "--capability", FIX / "runtime" / "capability-a.json", "--out", render)
        value = load(render)
        request = self.tmp / "text-match.json"
        save(request, {"source_text":value["text"],"expected_text":value["text"],"actual_text":value["text"],"expected_reference_order":["scene","character_a"],"actual_reference_order":["scene","character_a"]})
        self.assertEqual(self.tool("tv-integrity", "verify-text", "--input", request, "--out", self.tmp / "text-match-report.json")["text_status"], "match")

    def test_T13_canvas_plan_requires_space_id(self):
        plan = load(FIX / "runtime" / "canvas-plan.json")
        plan.pop("space_id", None)
        path = self.tmp / "no-space-plan.json"; save(path, plan)
        result = self.tool("tv-integrity", "plan-layout", "--input", path, "--out", self.tmp / "x.json", expect=1)
        self.assertEqual(result["error"]["code"], "space_unconfigured")

    def test_T14_canvas_plan_rejects_non_numeric_space_id(self):
        plan = load(FIX / "runtime" / "canvas-plan.json")
        plan["space_id"] = "FOLDER_16533502"
        path = self.tmp / "bad-space-plan.json"; save(path, plan)
        result = self.tool("tv-integrity", "plan-layout", "--input", path, "--out", self.tmp / "y.json", expect=1)
        self.assertEqual(result["error"]["code"], "space_invalid")

    def test_T15_reference_cap_is_nine(self):
        ir = load(FIX / "prompt" / "ir.json")
        for i in range(8):
            ir["refs"].append({"entity_or_asset_ref": "P0%d" % i, "slot": "prop_%d" % i, "role": "prop",
                               "source_role": "selected_version", "inherit": [], "exclude": [],
                               "visible_characters": []})
        path = self.tmp / "ten-refs-ir.json"; save(path, ir)
        result = self.tool("prompt-ir", "validate", "--input", path, expect=1)
        self.assertIn("超过上限 9", result["error"]["message"])

    def test_T16_density_rejects_far_apart_groups(self):
        plan_path = self.tmp / "dense-plan.json"
        self.tool("tv-integrity", "plan-layout", "--input", FIX / "runtime" / "canvas-plan.json", "--out", plan_path)
        plan = load(plan_path)
        plan["nodes"] = [dict(n, group="asset") for n in plan["nodes"]]
        plan["nodes"].append({"id": "VID_FAR", "width": 620, "height": 350, "x": 0, "y": 18000, "group": "video"})
        plan["edges"] = [["NODE_A", "VID_FAR"]]
        bad = self.tmp / "far-plan.json"; save(bad, plan)
        result = self.tool("tv-integrity", "check-layout", "--input", bad, "--out", self.tmp / "far-report.json")
        self.assertEqual(result["layout_status"], "fail")
        report = load(self.tmp / "far-report.json")
        kinds = {v["kind"] for v in report["density_violations"]}
        self.assertIn("inter_group_gap", kinds)
        self.assertIn("edge_too_long", kinds)

    def test_T17_two_shot_must_not_face_camera(self):
        board = load(FIX / "storyboard" / "board.json")
        board["shots"][0]["asset_refs"] = ["C01", "C02", "M01"]
        board["shots"][0]["visual_action"] = "角色甲面向镜头说话，角色乙站在旁边"
        path = self.tmp / "board-facing-camera.json"; save(path, board)
        result = self.tool("board-metrics", "validate", "--input", path, expect=1)
        self.assertEqual(result["error"]["code"], "board_invalid")

    def test_T18_two_shot_orientation_is_accepted(self):
        board = load(FIX / "storyboard" / "board.json")
        board["shots"][0]["asset_refs"] = ["C01", "C02", "M01"]
        board["shots"][0]["visual_action"] = "角色甲侧身 45° 面向角色乙、背对镜头；角色乙越肩面向甲"
        path = self.tmp / "board-oriented.json"; save(path, board)
        self.assertEqual(self.tool("board-metrics", "validate", "--input", path)["board_status"], "pass")

    def test_T19_two_shot_without_orientation_rejected(self):
        board = load(FIX / "storyboard" / "board.json")
        board["shots"][0]["asset_refs"] = ["C01", "C02", "M01"]
        board["shots"][0]["visual_action"] = "角色甲说话，角色乙听着"
        path = self.tmp / "board-no-orient.json"; save(path, board)
        report = self.tmp / "board-no-orient-report.json"
        self.tool("board-metrics", "validate", "--input", path, "--out", report, expect=1)
        issues = " ".join(load(report)["issues"])
        self.assertIn("缺朝向", issues)

    def test_T20_hand_written_mixed_placeholder_rejected(self):
        prompt = "首帧：{{Image 1}}\n人物：角色甲={{Image 2}}\n声音：角色甲={{Mixed 6}}"
        request = self.tmp / "mixed-text.json"
        save(request, {"source_text": prompt, "expected_text": prompt, "actual_text": prompt,
                       "expected_reference_order": ["KF01", "C01"], "actual_reference_order": ["KF01", "C01"]})
        result = self.tool("tv-integrity", "verify-text", "--input", request, "--out", self.tmp / "mixed-report.json")
        self.assertEqual(result["text_status"], "mismatch")
        self.assertEqual(result["placeholder_status"], "fail")
        self.assertEqual(result["mixed_placeholder_count"], 1)
        self.assertIn("{{Mixed 6}}", load(self.tmp / "mixed-report.json")["mixed_placeholders"])

    def test_T21_mixed_behind_zero_width_still_caught(self):
        prompt = "声音：角色甲={{\u2060Mixed 6}}"
        request = self.tmp / "zw-mixed-text.json"
        save(request, {"source_text": prompt, "expected_text": prompt, "actual_text": prompt,
                       "expected_reference_order": [], "actual_reference_order": []})
        result = self.tool("tv-integrity", "verify-text", "--input", request, "--out", self.tmp / "zw-report.json")
        self.assertEqual(result["placeholder_status"], "fail")
        self.assertEqual(result["mixed_placeholder_count"], 1)

    def _ir_with_meta(self, **meta):
        ir = load(FIX / "prompt" / "ir.json")
        ir.setdefault("extensions", {}).setdefault("scene_meta", {}).update(meta)
        return ir

    def test_T22_closeup_with_full_background_rejected(self):
        ir = self._ir_with_meta(shot_scale="近景")
        ir["refs"][0]["scope"] = "full"  # 背景行挂了整场全景
        path = self.tmp / "closeup-full-bg.json"; save(path, ir)
        result = self.tool("prompt-ir", "validate", "--input", path, expect=1)
        self.assertIn("局部背景板", result["error"]["message"])

    def test_T23_closeup_with_local_background_accepted(self):
        ir = self._ir_with_meta(shot_scale="近景")
        ir["refs"][0]["scope"] = "local"
        path = self.tmp / "closeup-local-bg.json"; save(path, ir)
        self.assertEqual(self.tool("prompt-ir", "validate", "--input", path)["ir_version"], "1")

    def test_T24_onscreen_count_mismatch_rejected(self):
        ir = self._ir_with_meta(required_on_screen=3)  # 只挂了一个人物
        path = self.tmp / "onscreen-mismatch.json"; save(path, ir)
        result = self.tool("prompt-ir", "validate", "--input", path, expect=1)
        self.assertIn("同框人数不符", result["error"]["message"])

    def test_T25_strict_requires_single_first_frame(self):
        path = self.tmp / "no-kf-ir.json"; save(path, load(FIX / "prompt" / "ir.json"))
        result = self.tool("prompt-ir", "validate", "--input", path, "--strict", expect=1)
        self.assertIn("首帧", result["error"]["message"])

    def test_T26_audio_cap_and_character_r_rejected(self):
        ir = load(FIX / "prompt" / "ir.json")
        for i in range(4):
            ir["refs"].append({"entity_or_asset_ref": "Voice%02d" % i, "slot": "voice_%d" % i,
                               "role": "audio", "source_role": "selected_version",
                               "inherit": [], "exclude": [], "visible_characters": []})
        path = self.tmp / "audio-over.json"; save(path, ir)
        self.assertIn("音频引用", self.tool("prompt-ir", "validate", "--input", path, expect=1)["error"]["message"])

        ir = load(FIX / "prompt" / "ir.json")
        ir["refs"][1]["entity_or_asset_ref"] = "R01"  # 人物行挂 R
        path = self.tmp / "character-r.json"; save(path, ir)
        self.assertIn("只许挂 C", self.tool("prompt-ir", "validate", "--input", path, expect=1)["error"]["message"])

    def test_T27_one_shot_effect_must_not_be_attached(self):
        ir = load(FIX / "prompt" / "ir.json")
        ir["refs"].append({"entity_or_asset_ref": "U01-01", "slot": "effect", "role": "effect",
                           "source_role": "selected_version", "inherit": [], "exclude": [],
                           "visible_characters": [], "one_shot": True})
        path = self.tmp / "one-shot-effect.json"; save(path, ir)
        self.assertIn("一次性光效不得挂板", self.tool("prompt-ir", "validate", "--input", path, expect=1)["error"]["message"])

    def test_T28_dialogue_overflow_rejected(self):
        board = load(FIX / "storyboard" / "board.json")
        board["shots"][0]["duration_ms"] = 500  # 5 个字装不进 0.5 秒
        board["shots"][0]["dialogue"][0]["text"] = "一二三四五。"
        board["shots"][0]["dialogue"][0]["text_hash"] = text_hash("一二三四五。")
        path = self.tmp / "dialogue-overflow.json"; save(path, board)
        report = self.tmp / "dialogue-overflow-report.json"
        self.tool("board-metrics", "validate", "--input", path, "--out", report, expect=1)
        self.assertIn("台词超出时长", " ".join(load(report)["issues"]))

    def test_T29_two_unlinked_effect_plates_rejected(self):
        ir = load(FIX / "prompt" / "ir.json")
        ir["refs"].append({"entity_or_asset_ref": "U01-01", "slot": "effect_a", "role": "effect",
                           "source_role": "selected_version", "inherit": [], "exclude": [],
                           "visible_characters": []})
        ir["refs"].append({"entity_or_asset_ref": "U01-02", "slot": "effect_b", "role": "effect",
                           "source_role": "selected_version", "inherit": [], "exclude": [],
                           "visible_characters": []})
        path = self.tmp / "two-effect.json"; save(path, ir)
        self.assertIn("一镜一特效主体", self.tool("prompt-ir", "validate", "--input", path, expect=1)["error"]["message"])

    def test_T30_derived_effect_plate_accepted(self):
        ir = load(FIX / "prompt" / "ir.json")
        ir["refs"].append({"entity_or_asset_ref": "U01-01", "slot": "effect_a", "role": "effect",
                           "source_role": "selected_version", "inherit": [], "exclude": [],
                           "visible_characters": []})
        ir["refs"].append({"entity_or_asset_ref": "U01-02", "slot": "effect_b", "role": "effect",
                           "source_role": "selected_version", "derived_from": "U01-01",
                           "inherit": [], "exclude": [], "visible_characters": []})
        path = self.tmp / "derived-effect.json"; save(path, ir)
        self.assertEqual(self.tool("prompt-ir", "validate", "--input", path)["ir_version"], "1")

    def test_T31_effect_link_must_point_inside_node(self):
        ir = load(FIX / "prompt" / "ir.json")
        ir["refs"].append({"entity_or_asset_ref": "U01-01", "slot": "effect_a", "role": "effect",
                           "source_role": "selected_version", "inherit": [], "exclude": [],
                           "visible_characters": []})
        ir["refs"].append({"entity_or_asset_ref": "U01-02", "slot": "effect_b", "role": "effect",
                           "source_role": "selected_version", "paired_with": "U09-09",
                           "inherit": [], "exclude": [], "visible_characters": []})
        path = self.tmp / "effect-link-outside.json"; save(path, ir)
        self.assertIn("不是本节点的另一块特效板",
                      self.tool("prompt-ir", "validate", "--input", path, expect=1)["error"]["message"])

    def test_S01_full_protocol_validation(self):
        result = self.tool("protocol-validator", "validate-skills", "--root", ROOT, "--out", self.tmp / "protocol.json")
        self.assertEqual(result["skill_count"], 7)
        self.assertEqual(result["responsibility_count"], 130)

    def test_S02_no_placeholders_and_valid_reference_links(self):
        for folder in (ROOT / "skills").iterdir():
            text = (folder / "SKILL.md").read_text(encoding="utf-8")
            self.assertNotIn("TODO", text)
            self.assertFalse((folder / "scripts" / "example.py").exists())
            self.assertFalse((folder / "references" / "api_reference.md").exists())
            self.assertTrue(any((folder / "references").glob("*.md")))

    def test_S03_no_original_project_or_retired_python(self):
        markers = ["Y:\\wpWorkBuddy", "C:\\Users\\", "/Users/", "check_prompt.py", "retime_storyboard.py"] + local_markers(ROOT)
        for path in (ROOT / "skills").rglob("*"):
            if path.is_file():
                self.assertEqual(path.suffix.lower() != ".py", True)
                if path.suffix.lower() in (".md", ".yaml"):
                    text = path.read_text(encoding="utf-8")
                    for marker in markers: self.assertNotIn(marker, text)

    def test_S04_metadata_and_body_budgets(self):
        report = self.tool("protocol-validator", "validate-skills", "--root", ROOT,
                           "--out", self.tmp / "protocol.json")
        self.assertLessEqual(report["metadata_chars"], 2400)
        self.assertLessEqual(report["skill_body_chars"], 45000)
        self.assertEqual(report["status"], "pass")

    def test_S05_schema_inventory_and_no_hidden_project_defaults(self):
        schemas = list((ROOT / "schemas").rglob("*.schema.json"))
        self.assertEqual(len(schemas), 55)
        for path in schemas: load(path)
        config = (ROOT / "project.example.yaml").read_text(encoding="utf-8")
        self.assertIn("shot_max_ms: null", config)
        self.assertIn("dialogue_chars_per_second: null", config)
        self.assertNotIn("tuer-nijinguanxiu", config)

    def test_C01_character_and_scene_workflows_complete(self):
        for ref in ("r-identity.md","c-look.md","m-master.md","s-shot.md","spatial-derivation.md"):
            self.assertTrue((ROOT / "skills" / "asset" / "references" / ref).exists())
        ids = [r["id"] for r in load(ROOT / "skills" / "asset" / "contract.yaml")["responsibilities"]]
        self.assertEqual(sum(1 for i in ids if i.startswith("F-CHR-")), 8)
        self.assertEqual(sum(1 for i in ids if i.startswith("F-ENV-")), 10)
        self.assertEqual(sum(1 for i in ids if i.startswith("F-STY-")), 5)

    def test_C02_style_gate_blocks_unapproved_render(self):
        style = load(FIX / "assets" / "style-profile.json"); style["status"] = "draft"
        path = self.tmp / "draft-style.json"; save(path, style)
        result = self.tool("prompt-ir", "render", "--input", FIX / "prompt" / "ir.json", "--style", path, "--capability", FIX / "runtime" / "capability-a.json", "--out", self.tmp / "draft-render.json", expect=1)
        self.assertEqual(result["error"]["code"], "style_not_approved")

    def test_C03_character_derivative_is_external_handoff(self):
        value = load(FIX / "visual" / "character-derivative.json")
        self.assertEqual(value["status"], "planned")
        responsibilities = load(ROOT / "skills" / "asset" / "contract.yaml")["responsibilities"]
        self.assertEqual(next(r for r in responsibilities if r["id"] == "F-CHR-07")["delivery"], "contract_only")

    def test_C04_scene_derivation_preserves_m_and_s_boundaries(self):
        scene = load(FIX / "visual" / "scene-contract.json")
        assets = load(FIX / "assets" / "asset-semantics.json")
        self.assertEqual(scene["geometry_ref"], "M01")
        self.assertEqual(next(a for a in assets if a["asset_type"] == "S")["derived_from"], ["M01"])
        self.assertNotEqual(scene["blocking"], [])

    def test_C05_prop_temporary_and_effect_semantics(self):
        assets = load(FIX / "assets" / "asset-semantics.json")
        self.assertEqual({a["asset_type"] for a in assets}, {"R","C","M","S","P","F","U"})
        self.assertEqual(next(a for a in assets if a["asset_type"] == "F")["image_required"], "undecided")
        self.assertEqual(next(a for a in assets if a["asset_type"] == "U")["image_required"], "undecided")

    def test_C06_zero_kf_designed_kf_and_tail_join(self):
        result = self.tool("plan-validator", "validate", "--input", FIX / "planning" / "plan.json")
        self.assertEqual(result["plan_status"], "pass")
        plans = load(FIX / "planning" / "frame-plans.json")
        self.assertFalse(plans[0]["kf_required"])
        self.assertTrue(plans[1]["kf_required"])
        self.assertIn("尾帧", plans[2]["reason"])

    def test_C07_system_event_and_character_exception_anchors(self):
        canon = load(FIX / "narrative" / "canon.json")
        state = load(FIX / "narrative" / "state.json")
        self.assertTrue(any(c["canon_id"] == "CANON_SYSTEM" for c in canon))
        self.assertTrue(any(c["kind"] == "character_exception" for c in canon))
        self.assertTrue(state["system"]["active"])

    def test_C08_dialogue_and_sound_are_structured(self):
        result = self.tool("board-metrics", "validate", "--input", FIX / "storyboard" / "board.json")
        self.assertEqual(result["board_status"], "pass")
        board = load(FIX / "storyboard" / "board.json")
        cue = board["shots"][0]["dialogue"][0]
        self.assertEqual(cue["text_hash"], text_hash(cue["text"]))
        self.assertEqual(board["shots"][0]["sounds"][0]["kind"], "silence")

    def test_C09_metrics_scope_and_board_projection(self):
        out = self.tmp / "reading.md"
        result = self.tool("board-metrics", "render-reading", "--input", FIX / "storyboard" / "board.json", "--out", out)
        self.assertFalse(result["source_mutated"])
        text = out.read_text(encoding="utf-8")
        self.assertIn("## U001", text)
        self.assertNotIn("## U_VARIANT", text)

    def test_C10_blocking_geometry_and_p2_contract(self):
        scene = load(FIX / "visual" / "scene-contract.json")
        self.assertIn("blocking", scene)
        self.assertEqual(scene["geometry_ref"], "M01")
        responsibilities = load(ROOT / "skills" / "board" / "contract.yaml")["responsibilities"]
        self.assertEqual(next(r for r in responsibilities if r["id"] == "F-BLK-06")["delivery"], "external_interface_only")

    def test_C11_single_primary_critical_check(self):
        plan = load(FIX / "planning" / "plan.json")
        plan["nodes"][0]["primary_critical_check"] = [{"id":"A"},{"id":"B"}]
        path = self.tmp / "bad-plan.json"; save(path, plan)
        result = self.tool("plan-validator", "validate", "--input", path, expect=1)
        self.assertEqual(result["error"]["code"], "plan_invalid")

    def test_C12_action_contact_effect_boundaries(self):
        action = load(FIX / "visual" / "action-score.json")
        contact = load(FIX / "visual" / "contact-pose.json")
        self.assertEqual(action["keyframe_anchors"], ["CONTACT_A"])
        self.assertIn("effect_requests", action)
        self.assertEqual(contact["contacts"][0]["a"], "角色甲右手")

    def test_C13_action_variant_contract_only(self):
        value = load(FIX / "visual" / "action-variant.json")
        self.assertFalse(value["selected"])
        responsibilities = load(ROOT / "skills" / "board" / "contract.yaml")["responsibilities"]
        self.assertEqual(next(r for r in responsibilities if r["id"] == "F-ACT-07")["delivery"], "contract_only")

    def test_C14_character_derivative_contract_only(self):
        value = load(FIX / "visual" / "character-derivative.json")
        self.assertIn("handoff_ref", value)
        self.assertNotIn("artifact_ref", value)
        self.assertTrue((ROOT / "skills" / "asset" / "references" / "derivatives.md").exists())

    def test_C15_impact_and_final_video_acceptance_degrade(self):
        impact = load(FIX / "visual" / "impact-frame-plan.json")
        self.assertEqual(impact["status"], "planned")
        for skill, rid in (("canvas","F-KF-09"),("prompt","F-VP-10")):
            responsibilities = load(ROOT / "skills" / skill / "contract.yaml")["responsibilities"]
            self.assertEqual(next(r for r in responsibilities if r["id"] == rid)["delivery"], "contract_only")
        self.assertTrue((ROOT / "skills" / "canvas" / "references" / "text-integrity.md").exists())

    def test_T32_model_default_resolution_allowlist_and_enforce(self):
        prefs = FIX / "runtime" / "model-preferences.json"
        result = self.tool("plan-validator", "check-models", "--preferences", prefs, "--usage", "video")
        self.assertEqual(result["resolved_model"], "model-video")
        self.assertEqual(result["source"], "default:video")
        explicit = self.tool("plan-validator", "check-models", "--preferences", prefs,
                             "--usage", "video", "--model", "model-a")
        self.assertEqual(explicit["resolved_model"], "model-a")
        blocked = self.tool("plan-validator", "check-models", "--preferences", prefs,
                            "--model", "model-x", expect=1)
        self.assertEqual(blocked["error"]["code"], "model_gate_failed")
        self.assertIn("model_not_allowed", blocked["error"]["message"])
        # 非 enforce：未知用途解析不出只告警，不失败。
        warned = self.tool("plan-validator", "check-models", "--preferences", prefs, "--usage", "custom")
        self.assertEqual(warned["model_status"], "warn")
        # enforce：解析不出模型直接失败。
        enforced = self.tmp / "enforced-prefs.json"
        save(enforced, {"enforce": True, "allowed": [], "defaults": {}})
        failed = self.tool("plan-validator", "check-models", "--preferences", enforced,
                           "--usage", "kf", expect=1)
        self.assertEqual(failed["error"]["code"], "model_gate_failed")
        self.assertIn("model_unresolved", failed["error"]["message"])
        # 完整 project 配置：自动提取 runtime.model_preferences。
        project = self.tmp / "project.json"
        save(project, {"runtime": {"model_preferences": load(prefs)}})
        wrapped = self.tool("plan-validator", "check-models", "--project-config", project,
                            "--usage", "kf")
        self.assertEqual(wrapped["resolved_model"], "model-a")

    def test_T33_authorization_coverage_and_model_consistency(self):
        prefs = FIX / "runtime" / "model-preferences.json"
        cap = FIX / "runtime" / "capability-a.json"
        nodes = {"node_specs": [
            {"node_id": "N1", "node_type": "video", "parameters": {"duration_ms": 1000}},
            {"node_id": "N2", "node_type": "video", "parameters": {"duration_ms": 2000}},
        ]}
        npath = self.tmp / "nodes.json"
        save(npath, nodes)

        def authorization(ids=("N1", "N2"), model="model-a", params=None):
            return {"batch_id": "B1", "model": model, "approved_node_ids": list(ids),
                    "parameters": params or {"duration_ms": 2000}, "max_tasks": 2,
                    "budget": "test", "approved_by": "t", "approved_at": "t"}

        apath = self.tmp / "auth.json"
        save(apath, authorization())
        ok = self.tool("plan-validator", "check-models", "--preferences", prefs,
                       "--nodes", npath, "--authorization", apath, "--capability", cap)
        self.assertEqual(ok["model_status"], "pass")
        self.assertEqual({m["model"] for m in ok["models"]}, {"model-a"})
        self.assertTrue(all(m["source"] == "authorization" for m in ok["models"]))

        save(apath, authorization(ids=("N1",)))
        denied = self.tool("plan-validator", "check-models", "--preferences", prefs,
                           "--nodes", npath, "--authorization", apath, "--capability", cap, expect=1)
        self.assertIn("node_not_approved", denied["error"]["message"])

        mismatched_nodes = copy.deepcopy(nodes)
        mismatched_nodes["node_specs"][0]["model"] = "model-b"
        save(npath, mismatched_nodes)
        save(apath, authorization())
        mismatch = self.tool("plan-validator", "check-models", "--preferences", prefs,
                             "--nodes", npath, "--authorization", apath, "--capability", cap, expect=1)
        self.assertIn("authorization_model_mismatch", mismatch["error"]["message"])

    def test_T34_capability_duration_reference_and_mode_gate(self):
        prefs = FIX / "runtime" / "model-preferences.json"
        cap = FIX / "runtime" / "capability-a.json"
        apath = self.tmp / "auth.json"

        def run_auth(params, *extra, expect=1):
            save(apath, {"batch_id": "B1", "model": "model-a", "approved_node_ids": [],
                         "parameters": params, "max_tasks": 1, "budget": "x",
                         "approved_by": "t", "approved_at": "t"})
            return self.tool("plan-validator", "check-models", "--preferences", prefs,
                             "--authorization", apath, "--capability", cap, *extra, expect=expect)

        duration = run_auth({"duration_ms": 99999})
        self.assertIn("duration_out_of_domain", duration["error"]["message"])
        refs = run_auth({"duration_ms": 1000, "reference_count": 9})
        self.assertIn("too_many_references", refs["error"]["message"])
        mode = run_auth({"duration_ms": 1000}, "--semantic-mode", "audio")
        self.assertIn("unsupported_mode", mode["error"]["message"])
        valid = run_auth({"duration_ms": 1000, "reference_count": 2}, expect=0)
        self.assertEqual(valid["model_status"], "pass")

    def test_T35_prompt_package_init_scan_soft_default_and_enforce(self):
        pkg = self.tmp / "pkg"
        pkg.mkdir()
        plan = FIX / "planning" / "plan.json"
        created = self.tool("prompt-ir", "init-manifest", "--package-dir", pkg,
                            "--ep", "E58", "--plan", plan)
        self.assertEqual(created["items"], 3)
        self.assertEqual(created["counts"].get("missing"), 3)

        (pkg / "video").mkdir()
        (pkg / "video" / "VP-E58-N01.md").write_text(
            "首帧：{{Node KF58-01}}\n人物：甲={{Node 角色甲C}}\n\n正文\n", encoding="utf-8")
        merged = self.tool("prompt-ir", "init-manifest", "--package-dir", pkg,
                           "--ep", "E58", "--plan", plan)
        self.assertEqual(merged["counts"].get("drafted"), 1)
        manifest = load(pkg / "manifest.json")
        n1 = next(x for x in manifest["items"] if x["node_ref"] == "N001")
        self.assertEqual(n1["path"], "video/VP-E58-N01.md")
        self.assertIn("KF58-01", n1["placeholders"])

        # 默认软策略：missing+drafted 也只 warn，退出码 0。
        warned = self.tool("prompt-ir", "scan", "--package-dir", pkg, "--plan", plan)
        self.assertEqual(warned["package_status"], "warn")
        self.assertFalse(warned["enforce"])
        self.assertGreaterEqual(warned["incomplete"], 1)

        # --strict 与 project.prompt_package.enforce 才硬阻断。
        strict = self.tool("prompt-ir", "scan", "--package-dir", pkg, "--strict", expect=1)
        self.assertEqual(strict["error"]["code"], "prompt_package_incomplete")
        cfg = self.tmp / "project.json"
        save(cfg, {"prompt_package": {"enforce": True}})
        enforced = self.tool("prompt-ir", "scan", "--package-dir", pkg,
                             "--project-config", cfg, expect=1)
        self.assertEqual(enforced["error"]["code"], "prompt_package_incomplete")

    def test_T36_prompt_package_bind_export_and_mixed_detection(self):
        pkg = self.tmp / "pkg"
        pkg.mkdir()
        plan = FIX / "planning" / "plan.json"
        self.tool("prompt-ir", "init-manifest", "--package-dir", pkg, "--ep", "E58", "--plan", plan)
        (pkg / "video").mkdir()
        src = pkg / "video" / "VP-E58-N01.md"
        src.write_text("首帧：{{Node KF58-01}}\n人物：甲={{Node 角色甲C}}\n", encoding="utf-8")
        self.tool("prompt-ir", "init-manifest", "--package-dir", pkg, "--ep", "E58", "--plan", plan)

        bindings = self.tmp / "bindings.json"
        save(bindings, {"KF58-01": "i-kf00000001", "角色甲C": "a-c0000000001"})
        bound = self.tool("prompt-ir", "bind", "--package-dir", pkg,
                          "--bindings", bindings, "--node", "N001")
        self.assertEqual(bound["bound"], 1)
        self.assertEqual(bound["unresolved"], {})
        bound_text = (pkg / "bound" / "VP-E58-N01.txt").read_text(encoding="utf-8")
        self.assertIn("{{Node i-kf00000001}}", bound_text)
        self.assertNotIn("KF58-01", bound_text)

        scanned = self.tool("prompt-ir", "scan", "--package-dir", pkg, "--plan", plan)
        n1 = next(x for x in scanned["items"] if x["node_ref"] == "N001")
        self.assertEqual(n1["status"], "ready")

        exported = self.tmp / "export-N001.txt"
        self.tool("prompt-ir", "export", "--manifest", pkg / "manifest.json",
                  "--node", "N001", "--out", exported)
        self.assertIn("i-kf00000001", exported.read_text(encoding="utf-8"))

        render_json = self.tmp / "render.json"
        save(render_json, {"text": "[STYLE x]\n正文"})
        from_render = self.tmp / "from-render.txt"
        self.tool("prompt-ir", "export", "--input", render_json, "--out", from_render)
        self.assertEqual(from_render.read_text(encoding="utf-8").strip(), "[STYLE x]\n正文")

        # 带 JSON meta 头的创作文件导出时剥除注释。
        meta_md = self.tmp / "with-meta.md"
        meta_md.write_text(
            '<!-- prompt-meta\n{"schema": "prompt-item/v1"}\n-->\n正文不含元数据\n', encoding="utf-8")
        stripped = self.tmp / "stripped.txt"
        self.tool("prompt-ir", "export", "--input", meta_md, "--out", stripped)
        self.assertNotIn("prompt-meta", stripped.read_text(encoding="utf-8"))

        # 出现 {{Mixed n}}：非 strict 仍派生但标记；strict 直接报错且不写。
        src.write_text("首帧：{{Node KF58-01}}\n{{Mixed 6}}\n", encoding="utf-8")
        mixed = self.tool("prompt-ir", "bind", "--package-dir", pkg, "--node", "N001")
        self.assertIn("E58-N01", mixed["mixed"])
        strict_mixed = self.tool("prompt-ir", "bind", "--package-dir", pkg,
                                 "--node", "N001", "--strict", expect=1)
        self.assertEqual(strict_mixed["error"]["code"], "prompt_unbound")

    def test_T37_prompt_package_stale_source_and_bundle_sections(self):
        pkg = self.tmp / "pkg"
        pkg.mkdir()
        plan = load(FIX / "planning" / "plan.json")
        plan_path = self.tmp / "plan.json"
        save(plan_path, plan)
        self.tool("prompt-ir", "init-manifest", "--package-dir", pkg,
                  "--ep", "E58", "--plan", plan_path)
        (pkg / "video").mkdir()
        (pkg / "video" / "VP-E58-N01.md").write_text("首帧：{{Node KF58-01}}\n", encoding="utf-8")
        self.tool("prompt-ir", "init-manifest", "--package-dir", pkg,
                  "--ep", "E58", "--plan", plan_path)

        changed = copy.deepcopy(plan)
        changed["nodes"][0]["duration_ms"] = 9999
        changed_path = self.tmp / "plan-changed.json"
        save(changed_path, changed)
        stale = self.tool("prompt-ir", "scan", "--package-dir", pkg, "--plan", changed_path)
        n1 = next(x for x in stale["items"] if x["node_ref"] == "N001")
        self.assertEqual(n1["status"], "stale")
        self.assertIn("plan", n1["stale_sources"])

        bundle_dir = self.tmp / "bundle"
        bundle_dir.mkdir()
        (bundle_dir / "05_video.md").write_text(
            "# 视频提示词\n\n## N01 开场\n首帧 {{Node KF70-01}}\n\n## N02 对峙\n首帧 {{Node KF70-02}}\n",
            encoding="utf-8")
        split = self.tool("prompt-ir", "init-manifest", "--package-dir", bundle_dir,
                          "--ep", "E70", "--split-headings")
        self.assertEqual(split["items"], 2)
        manifest = load(bundle_dir / "manifest.json")
        self.assertTrue(all(x["heading"] for x in manifest["items"]))
        scanned = self.tool("prompt-ir", "scan", "--package-dir", bundle_dir)
        self.assertEqual(scanned["counts"].get("drafted"), 2)
        bodies = {x["id"]: x["placeholders"] for x in scanned["items"]}
        self.assertEqual(bodies.get("E70-N01"), ["KF70-01"])
        self.assertEqual(bodies.get("E70-N02"), ["KF70-02"])


if __name__ == "__main__":
    unittest.main()
