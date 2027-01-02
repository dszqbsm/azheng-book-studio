import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from art_review import CHECKS, audit, bind, confirm, inventory, queue
from core import digest, images, init, read, record, save
from production import dashboard


class ImageHandoffTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Path(tmp.name) / "book"
        init(self.p, "测试")
        save(self.p/"creative_pack.json", {"book": {"collection": "正史权谋"},
                                            "opening_video": {"mode": "static"}})
        save(self.p/"STORY_PROJECT.json", {"keep": True})
        for stage in ("script", "captions", "chapter_timeline", "audio"):
            record(self.p, stage, self.p/"script.md", {})
        self.files = {}
        shots = []
        for i in range(9):
            sid = f"s{i}"
            shots.append(dict(id=sid, start=i, end=i+1, event=f"镜头{i}", prompt="画面",
                              planned_reference_shots=["s0"] if i == 1 else []))
            # Only the first and last frames share a similar brightness and dHash.
            self.files[sid] = f"images/原图 {i}.png"
            self.picture(self.files[sid], 1 if i == 8 else i * 30)
        save(self.p/"storyboard.json", dict(duration=9, shots=shots, visual_review_required=True))
        record(self.p, "storyboard", self.p/"storyboard.json", {})

    def picture(self, name, value):
        Image.new("RGB", (160, 90), (value,)*3).save(self.p/name)

    def test_references_unlock_immediately_and_resume_only_missing(self):
        self.assertEqual(len(queue(self.p)), 8)
        self.assertFalse(inventory(self.p)["pilot_pending"])
        with patch("art_review.fingerprint", side_effect=AssertionError("early comparison")):
            jobs = bind(self.p, {"s0": self.files["s0"]})
            self.assertEqual(len(jobs), 8)
            self.assertEqual(next(j for j in jobs if j["id"] == "s1")["references"], [self.files["s0"]])
            self.assertEqual(audit(self.p)["counts"], {"generated": 1, "pending": 8})
            self.assertEqual(audit(self.p, {"paused": True})["next_shots"], [])
            resumed = audit(self.p, {"paused": False})
            self.assertEqual(set(resumed["next_shots"]), set(self.files)-{"s0"})
        self.assertEqual(read(self.p/"images/review.json")["reviews"], {})
        self.assertEqual(dashboard(self.p)["next_step"], "queue")

    def test_resume_and_storyboard_surface_scope_without_adding_a_checkpoint(self):
        from studio import concise_result
        state = dashboard(self.p)
        resumed = concise_result("dashboard", state)
        board = read(self.p/"storyboard.json")
        summary = concise_result("storyboard", board)
        self.assertEqual(resumed["next_step"], "queue")
        self.assertNotIn("checkpoint", resumed)
        self.assertIn("分镜试听台本", resumed["delivery_rule"])
        self.assertEqual(summary["delivery_rule"], resumed["delivery_rule"])
        self.assertNotIn("delivery_rule", state)
        self.assertNotIn("delivery_rule", board)

    def test_compare_across_batches_then_confirm_once_without_synthetic_checks(self):
        bind(self.p, {"s0": self.files["s0"]})
        bind(self.p, {s:n for s,n in self.files.items() if s != "s0"})
        self.assertEqual(dashboard(self.p)["next_step"], "image-audit")
        with self.assertRaisesRegex(ValueError, "image-audit"):
            confirm(self.p, self.p/"missing.json")
        work = audit(self.p)
        self.assertIn(["similar_image", "s0", "s8", 0], work["issues"])
        self.assertEqual(work["comparison"]["pairs"], 1)
        self.assertEqual(work["next_shots"], [])
        self.assertEqual(work["counts"], {"generated": 9})
        preview = (self.p/work["comparison"]["preview"]).read_text(encoding="utf8")
        self.assertIn('0.png', preview)
        self.assertIn('8.png', preview)
        self.assertNotIn('1.png', preview)
        self.assertIn('%20', preview)
        self.assertEqual(preview.count("<img "), 2)
        step = dashboard(self.p)
        self.assertEqual(step["next_step"], step["checkpoint"])
        self.assertEqual(step["stages"]["images"], "awaiting_user")
        with self.assertRaisesRegex(ValueError, "image-confirm"):
            images(self.p)
        with patch("art_review.fingerprint", side_effect=AssertionError("redundant comparison")):
            self.assertEqual(audit(self.p)["comparison"], work["comparison"])
            path = self.p/work["comparison"]["report"]
            result = confirm(self.p, path)
            self.assertEqual(confirm(self.p, path), result)
            self.assertEqual(dashboard(self.p)["next_step"], "draft")
            self.assertEqual(len(images(self.p)["shots"]), 9)
        self.assertEqual(read(self.p/"images/review.json")["reviews"], {})
        self.assertEqual(read(self.p/"STORY_PROJECT.json"),
                         {"keep": True, "images_checked_by_user": digest(self.p/"storyboard.json")})

    def test_user_requested_replacement_invalidates_only_the_version(self):
        bind(self.p, self.files)
        first = self.p/audit(self.p)["comparison"]["report"]
        confirm(self.p, first)
        new = "images/new.png"
        self.picture(new, 255)
        with self.assertRaisesRegex(ValueError, "redo"):
            bind(self.p, {"s8": new})
        before = digest(self.p/self.files["s8"])
        redo = {"s8": {"state": "redo", "reason": "用户指定", "sha256": before}}
        self.assertEqual(audit(self.p, {"reviews": redo})["next_shots"], ["s8"])
        self.assertFalse(inventory(self.p)["user_confirmed"])
        bind(self.p, {"s8": new})
        self.assertEqual(before, digest(self.p/self.files["s8"]))
        work = audit(self.p)
        self.assertIsNone(work["comparison"]["preview"])
        self.assertEqual(work["comparison"]["pairs"], 0)
        with self.assertRaisesRegex(ValueError, "current complete"):
            confirm(self.p, first)
        self.assertFalse(work["user_confirmed"])
        confirm(self.p, self.p/work["comparison"]["report"])
        self.assertEqual(images(self.p)["shots"][8]["image"], new)

    def test_modified_files_do_not_inherit_a_comparison(self):
        bind(self.p, self.files)
        first = self.p/audit(self.p)["comparison"]["report"]
        self.picture(self.files["s0"], 17)
        self.assertIn(["changed", "s0"], inventory(self.p)["issues"])
        with self.assertRaisesRegex(ValueError, "current complete"):
            confirm(self.p, first)
        with self.assertRaisesRegex(ValueError, "changed"):
            images(self.p)

    def test_legacy_per_shot_marks_cannot_replace_the_new_handoff(self):
        bind(self.p, self.files)
        rows = {s: dict(state="approved", sha256=digest(self.p/name),
                        checks={k: "pass" for k in CHECKS}) for s, name in self.files.items()}
        audit(self.p, {"reviews": rows})
        self.assertEqual(dashboard(self.p)["next_step"], "image-audit")
        with self.assertRaisesRegex(ValueError, "image-confirm"):
            images(self.p)
        # A previously delivered project with its original log remains usable.
        save(self.p/"images/review.json", {"reviews": {s:[r] for s,r in rows.items()}, "paused":False})
        self.assertEqual(len(images(self.p)["shots"]), 9)
        self.assertEqual(dashboard(self.p)["stages"]["images"], "ready")

    def test_dynamic_plan_can_accompany_handoff_but_draft_waits(self):
        save(self.p/"creative_pack.json", {"book": {"collection": "文学人间"}})
        bind(self.p, self.files)
        work = audit(self.p)
        self.assertEqual(dashboard(self.p)["next_step"], "opening-plan")
        self.assertEqual(len(images(self.p, for_opening_plan=True)["shots"]), 9)
        record(self.p, "opening_plan", self.p/"script.md", {})
        self.assertIn("checkpoint", dashboard(self.p))
        with self.assertRaisesRegex(ValueError, "image-confirm"):
            images(self.p)
        confirm(self.p, self.p/work["comparison"]["report"])
        step = dashboard(self.p)
        self.assertNotIn("checkpoint", step)
        self.assertEqual(step["next_step"], "opening-review / opening-video")
