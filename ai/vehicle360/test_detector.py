from unittest import TestCase

import numpy as np

from ai.vehicle360.detector import Box, Detection, Observation, Segmenter, Track, assign_part, merge


class VideoDetectionTests(TestCase):
    def test_assignment_uses_the_mask_and_leaves_ambiguous_side_unassigned(self):
        damage = Detection("scratch", 0.9, Box(10, 10, 20, 20))
        panel_box = Box(0, 0, 40, 40)
        left_door = Detection("front_left_door", 0.75, panel_box, np.array([1]))
        another_panel = Detection("hood", 0.95, panel_box, np.array([-1]))
        proto = np.ones((1, 10, 10))
        self.assertEqual(assign_part(damage.box, [another_panel, left_door], proto, (40, 40)),
                         "front_left_door")
        unnamed_side = Detection("front_door", 0.75, panel_box, np.array([1]))
        self.assertIsNone(assign_part(damage.box, [unnamed_side], proto, (40, 40)))

    def test_merging_keeps_best_evidence_and_allows_distinct_marks_on_a_part(self):
        first = Observation(1.0, Detection("scratch", 0.45, Box(0, 0, 10, 10)), "hood", "one.jpg")
        second = Observation(1.5, Detection("scratch", 0.76, Box(1, 1, 11, 11)), "hood", "two.jpg")
        separate = Observation(2.0, Detection("scratch", 0.8, Box(20, 20, 30, 30)), "hood", "three.jpg")
        tracks = [Track(first, first)]
        merge(tracks, second)
        merge(tracks, separate)
        self.assertEqual([track.best.frame for track in tracks], ["two.jpg", "three.jpg"])

    def test_boxes_are_unpadded_clipped_and_normalized(self):
        frame = np.zeros((400, 190, 3), dtype=np.uint8)
        _, transform = Segmenter.prepare(frame, 640)
        nx, ny, nw, nh = transform.normalized(Box(-5, 64, 84, 700))
        self.assertAlmostEqual(nx, 0)
        self.assertAlmostEqual(ny, 0.1)
        self.assertAlmostEqual(nw, 0.25)
        self.assertAlmostEqual(nh, 0.9)

    def test_antialiased_shrinking_removes_patterns_finer_than_the_input(self):
        # Two-pixel stripes shrunk three times: sampling turns them into a false full-contrast
        # pattern, while averaging fades them towards grey.
        stripes = np.zeros((960, 480, 3), dtype=np.uint8)
        stripes[:, np.arange(480) % 4 < 2] = 255
        sampled, _ = Segmenter.prepare(stripes, 320)
        averaged, _ = Segmenter.prepare(stripes, 320, antialias=True)
        self.assertGreater(sampled.std(), 0.45)
        self.assertLess(averaged.std(), 0.2)
        same_size, _ = Segmenter.prepare(stripes, 960)
        np.testing.assert_array_equal(Segmenter.prepare(stripes, 960, antialias=True)[0], same_size)

    def test_gpu_goes_first_when_the_runtime_has_cuda_and_cpu_stays_as_fallback(self):
        from unittest.mock import patch

        from ai.vehicle360 import detector

        choose = detector.execution_providers.__wrapped__
        with_cuda = patch.object(detector.ort, "get_available_providers",
                                 return_value=["CUDAExecutionProvider", "CPUExecutionProvider"])
        with patch.object(detector.ort, "get_available_providers", return_value=["CPUExecutionProvider"]):
            self.assertEqual(choose(), ["CPUExecutionProvider"])
        # A CUDA build on a machine without a visible GPU must not ask for it.
        with with_cuda, patch.object(detector, "cuda_devices", return_value=0):
            self.assertEqual(choose(), ["CPUExecutionProvider"])
        with (
            with_cuda,
            patch.object(detector, "cuda_devices", return_value=1),
            patch.object(detector.ort, "preload_dlls", create=True) as preload,
        ):
            providers = choose()
        preload.assert_called_once_with()
        self.assertEqual(providers[0][0], "CUDAExecutionProvider")
        self.assertEqual(providers[-1], "CPUExecutionProvider")

    def test_detection_only_copy_keeps_boxes_and_scores_and_drops_the_mask_branch(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        import onnx
        from onnx import TensorProto, helper

        from ai.vehicle360.fetch_models import BOXES, DETECTORS, detection_only, detector_weights

        def weight(name, channels):
            values = np.random.default_rng(len(name)).random((channels, 3, 1, 1), dtype=np.float32)
            return helper.make_tensor(name, TensorProto.FLOAT, values.shape, values.ravel())

        def shape(name, dims):
            return helper.make_tensor(name, TensorProto.INT64, [len(dims)], dims)

        # A segmentation export in miniature: boxes, class scores and mask coefficients share
        # one output and the mask prototypes leave through another.
        nodes = [
            helper.make_node("Conv", ["images", "w_box"], ["box_map"]),
            helper.make_node("Conv", ["images", "w_cls"], ["cls_map"]),
            helper.make_node("Conv", ["images", "w_mask"], ["mask_map"]),
            helper.make_node("Conv", ["images", "w_proto"], ["output1"]),
            helper.make_node("Reshape", ["box_map", "flat4"], ["boxes"]),
            helper.make_node("Reshape", ["cls_map", "flat2"], ["logits"]),
            helper.make_node("Sigmoid", ["logits"], ["scores"]),
            helper.make_node("Reshape", ["mask_map", "flat3"], ["coefficients"]),
            helper.make_node("Concat", ["boxes", "scores", "coefficients"], ["output0"], axis=1),
        ]
        graph = helper.make_graph(
            nodes, "mini",
            [helper.make_tensor_value_info("images", TensorProto.FLOAT, [1, 3, "height", "width"])],
            [helper.make_tensor_value_info("output0", TensorProto.FLOAT, [1, 9, "anchors"]),
             helper.make_tensor_value_info("output1", TensorProto.FLOAT, [1, 5, "height", "width"])],
            [weight("w_box", 4), weight("w_cls", 2), weight("w_mask", 3), weight("w_proto", 5),
             shape("flat4", [1, 4, -1]), shape("flat2", [1, 2, -1]), shape("flat3", [1, 3, -1])],
        )
        model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)], ir_version=9)
        entry = model.metadata_props.add()
        entry.key, entry.value = "names", "{0: 'dent', 1: 'scratch'}"

        with TemporaryDirectory() as temp:
            folder = Path(temp)
            source = folder / DETECTORS["cardd"]
            onnx.save(model, str(source))
            self.assertEqual(detector_weights(folder, "cardd"), source)
            detection_only(source, folder / BOXES["cardd"])
            self.assertEqual(detector_weights(folder, "cardd"), folder / BOXES["cardd"])

            image = np.random.default_rng(3).random((1, 3, 640, 640), dtype=np.float32)
            reduced = Segmenter(folder / BOXES["cardd"])
            full = Segmenter(source)
            self.assertEqual(reduced.labels, {0: "dent", 1: "scratch"})
            self.assertEqual([output.name for output in reduced.session.get_outputs()], ["output0"])
            rows = reduced.session.run(None, {"images": image})[0]
            np.testing.assert_allclose(rows, full.session.run(None, {"images": image})[0][:, :6], rtol=1e-6)
            # Without the prototypes the copy has nothing left of the mask branch.
            remaining = {item.name for item in onnx.load(str(folder / BOXES["cardd"])).graph.initializer}
            self.assertEqual(remaining, {"w_box", "w_cls", "flat4", "flat2"})
            detections, prototypes = reduced.detect(image, 0.5)
            self.assertIsNone(prototypes)
            self.assertEqual([(d.label, d.box) for d in detections],
                             [(d.label, d.box) for d in full.detect(image, 0.5)[0]])

    def test_overlapping_crops_map_detection_to_the_original_frame(self):
        from ai.vehicle360.scan import detect_in_crops

        class MockSegmenter:
            prepare_input = staticmethod(Segmenter.prepare)

            def detect(self, inputs, confidence):
                self.calls = getattr(self, "calls", 0) + 1
                # The same box at y=288 in the original 640px frame.
                top = 288 if self.calls == 1 else 32
                return [Detection("scratch", 0.8, Box(120, top, 200, top + 70))], None

        frame = np.zeros((640, 384, 3), dtype=np.uint8)
        detections = detect_in_crops(frame, MockSegmenter(), 384, 0.35)
        self.assertEqual(len(detections), 1)
        self.assertAlmostEqual(detections[0].box.y1, 0.45)
        self.assertAlmostEqual(detections[0].box.y2, 358 / 640)
        self.assertAlmostEqual(detections[0].box.x1, 120 / 384)

    def test_benchmark_counts_one_match_per_mark_and_checks_part_separately(self):
        from ai.vehicle360.benchmark import evaluate

        references = [
            {"id": "mark-1", "type": ["scratch"], "windows": [[1, 3]], "parts": ["hood"]},
            {"id": "mark-2", "type": ["scratch"], "windows": [[2, 5]], "parts": ["front_bumper"]},
            {"id": "maybe", "type": ["scratch"], "windows": [[3, 4]], "uncertain": True},
        ]
        candidates = [
            {"id": "a", "type": "scratch", "part": None, "confidence": 0.9, "evidence": {"timestamp_s": 2.5}},
            {"id": "b", "type": "scratch", "part": "hood", "confidence": 0.7, "evidence": {"timestamp_s": 1.5}},
            {"id": "c", "type": "crack", "part": "hood", "confidence": 0.8, "evidence": {"timestamp_s": 1.5}},
        ]
        report = evaluate(references, candidates)
        self.assertEqual(report["matched_type_time"], 2)
        self.assertEqual(report["matched_part"], 1)
        self.assertEqual(report["matched_uncertain"], 0)
        self.assertEqual(report["unmatched_candidates"], 1)
        self.assertEqual(report["matches"], {"mark-1": "b", "mark-2": "a"})

    def test_alternative_model_uses_a_square_input_and_maps_its_own_labels(self):
        from ai.vehicle360.detector import damage_type

        frame = np.zeros((640, 320, 3), dtype=np.uint8)
        tensor, transform = Segmenter.prepare(frame, 640, square=True)
        self.assertEqual(tensor.shape, (1, 3, 640, 640))
        self.assertEqual(transform.normalized(Box(160, 0, 480, 640)), (0, 0, 1, 1))
        self.assertEqual(damage_type("glass_shatter"), "broken_part")
        self.assertEqual(damage_type("scratch"), "scratch")

    def test_hybrid_keeps_cardd_scratches_and_only_colcar_dents_with_a_part(self):
        from ai.vehicle360.hybrid import select_candidates

        scratch = {"id": "a", "type": "scratch", "part": None}
        old_dent = {"id": "b", "type": "dent", "part": "hood"}
        new_dent = {"id": "c", "type": "dent", "part": "rear_bumper"}
        uncertain_dent = {"id": "d", "type": "dent", "part": None}
        unrelated = {"id": "e", "type": "scratch", "part": "hood"}
        reflection = {"id": "f", "type": "dent", "part": "windshield"}
        selected = select_candidates([scratch, old_dent], [new_dent, uncertain_dent, unrelated, reflection])
        self.assertEqual([(source, item["id"]) for source, item in selected], [
            ("cardd", "a"), ("colcar", "c"),
        ])

    def test_refinement_follows_camera_movement_and_keeps_glass_for_review(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory

        import cv2

        from ai.vehicle360.refine import refine_run

        def candidate(key, seconds, box, kind="scratch", confidence=0.8):
            return {
                "id": key, "type": kind, "part": "rear_bumper", "confidence": confidence,
                "model_class": "glass_shatter" if kind == "broken_part" else kind,
                "evidence": {"timestamp_s": seconds, "bbox": box, "frame_url": f"frames/{seconds}.jpg"},
            }

        with TemporaryDirectory() as dirname:
            base = Path(dirname)
            previous = base / "previous"
            (previous / "frames").mkdir(parents=True)
            frame = np.random.default_rng(920).integers(0, 256, (640, 416), dtype=np.uint8)
            shifted = cv2.warpAffine(frame, np.float32([[1, 0, -104], [0, 1, 0]]), (416, 640))
            for seconds, pixels in [(1.0, frame), (1.5, shifted)]:
                ok, encoded = cv2.imencode(".jpg", pixels)
                self.assertTrue(ok)
                (previous / "frames" / f"{seconds}.jpg").write_bytes(encoded.tobytes())
            damages = [
                candidate("a", 1.0, [0.58, 0.52, 0.14, 0.2]),
                candidate("b", 1.5, [0.33, 0.52, 0.14, 0.2], confidence=0.91),
                candidate("c", 1.5, [0.64, 0.52, 0.14, 0.2]),
                candidate("d", 1.5, [0.04, 0.10, 0.84, 0.2], kind="broken_part"),
            ]
            (previous / "result.json").write_text(json.dumps({"damages": damages}), encoding="utf-8")
            output = base / "review"
            result = refine_run(previous, output)
            self.assertEqual([item["id"] for item in result["damages"]], ["b", "c"])
            self.assertEqual([item["id"] for item in result["review_only"]], ["d"])
            self.assertEqual([e["timestamp_s"] for e in result["damages"][0]["supporting_observations"]], [1.0, 1.5])
            self.assertTrue((output / "frames" / "1.0.jpg").is_file())
            self.assertEqual([view["timestamp_s"] for view in result["damages"][0]["evidence_views"]], [1.5, 1.0])
            self.assertEqual([view["timestamp_s"] for view in result["review_only"][0]["evidence_views"]], [1.5])

    def test_refinement_deduplicates_labels_and_groups_matching_glass(self):
        from unittest.mock import patch

        from ai.vehicle360.refine import group_candidates

        def candidate(key, kind, part, seconds, bbox, label=None):
            return {
                "id": key, "type": kind, "part": part, "model_class": label or kind,
                "evidence": {"timestamp_s": seconds, "frame_url": f"{seconds}.jpg", "bbox": bbox},
            }

        scratch = candidate("scratch", "scratch", None, 8, [0.13, 0.59, 0.19, 0.05])
        crack = candidate("crack", "crack", None, 8, [0.129, 0.591, 0.19, 0.049])
        separate = candidate("separate", "crack", None, 8, [0.40, 0.59, 0.18, 0.05])
        glass = candidate("glass", "broken_part", "trunk", 8, [0, 0.20, 0.98, 0.30], "glass_shatter")
        glass_next = candidate("glass-next", "broken_part", "rear_window", 8.5, [0, 0.21, 0.98, 0.30], "glass shatter")
        lamp = candidate("lamp", "broken_part", "rear_window", 8.5, [0, 0.21, 0.98, 0.30], "lamp broken")
        with patch("ai.vehicle360.refine.motion_overlap", return_value=0.60):
            self.assertEqual(group_candidates([scratch, crack, separate], None), [[scratch, crack], [separate]])
            self.assertEqual(group_candidates([glass, glass_next, lamp], None, review_only=True), [[glass, glass_next], [lamp]])
        with patch("ai.vehicle360.refine.motion_overlap", return_value=None):
            self.assertEqual(group_candidates([glass, glass_next], None, review_only=True), [[glass], [glass_next]])

    def test_refinement_joins_a_lone_thin_mark_when_the_camera_motion_is_unknown(self):
        from unittest.mock import patch

        from ai.vehicle360.refine import group_candidates, padded

        def crack(key, seconds, bbox):
            return {
                "id": key, "type": "crack", "part": None, "model_class": "crack",
                "evidence": {"timestamp_s": seconds, "frame_url": f"{seconds}.jpg", "bbox": bbox},
            }

        # The same crack swept across the frame in a blurred pass: no overlap, no motion estimate.
        first = crack("a", 11.0, [0.53, 0.87, 0.03, 0.08])
        second = crack("b", 11.5, [0.31, 0.82, 0.03, 0.08])
        third = crack("c", 12.0, [0.14, 0.79, 0.04, 0.07])
        with patch("ai.vehicle360.refine.motion_overlap", return_value=None):
            self.assertEqual(group_candidates([first, second, third], None), [[first, second, third]])
            # Another crack in one of the frames makes it unclear which one it is.
            rival = crack("d", 11.5, [0.70, 0.40, 0.03, 0.08])
            self.assertEqual(group_candidates([first, second, rival], None), [[first], [second], [rival]])
            # A much larger mark, or one seen a second later, is not taken for the same.
            large = crack("e", 11.5, [0.31, 0.60, 0.12, 0.30])
            late = crack("f", 12.0, [0.31, 0.82, 0.03, 0.08])
            self.assertEqual(group_candidates([first, large], None), [[first], [large]])
            self.assertEqual(group_candidates([first, late], None), [[first], [late]])
            # A partial detection of the crack as it leaves the frame is still the same crack.
            partial = crack("g", 12.25, [0.071, 0.803, 0.019, 0.044])
            self.assertEqual(group_candidates([third, partial], None), [[third, partial]])
            # A mark of the same size at the other end of the frame a moment later is another one.
            distant = crack("h", 12.25, [0.80, 0.30, 0.04, 0.07])
            self.assertEqual(group_candidates([third, distant], None), [[third], [distant]])

        # A box thinner than the minimum side is widened around its centre before comparing.
        self.assertEqual(padded(Box(10, 10, 12, 50), 20).xywh(), (1, 10, 20, 40))

    def test_evidence_selection_prefers_sharp_spaced_views_and_keeps_primary(self):
        from ai.vehicle360.evidence import select_views

        def view(seconds, sharpness):
            return {"timestamp_s": seconds, "sharpness": sharpness, "frame_url": f"frames/{seconds}.jpg"}

        primary = view(1.0, 5)
        choices = [view(1.1, 100), view(1.5, 40), view(1.7, 80), view(2.3, 30)]
        result = select_views(primary, choices)
        self.assertEqual([item["timestamp_s"] for item in result], [1.0, 1.7, 2.3])

    def test_scan_saves_supporting_frame_even_when_the_best_view_stays_the_same(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch

        from ai.vehicle360.scan import infer_video

        class MockSegmenter:
            fixed_size = None
            prepare_input = staticmethod(Segmenter.prepare)

            def __init__(self, damage):
                self.damage = damage
                self.scores = iter((0.9, 0.8))

            def detect(self, inputs, confidence):
                detections = [Detection("scratch", next(self.scores), Box(32, 32, 64, 64))] if self.damage else []
                return detections, np.ones((1, 8, 8))

        frame = np.random.default_rng(20).integers(0, 256, (320, 320, 3), dtype=np.uint8)
        frames = [(0, 0.0, frame), (15, 0.5, frame)]
        with TemporaryDirectory() as temp, patch("ai.vehicle360.scan.iter_frames", return_value=iter(frames)):
            output = Path(temp) / "result"
            result = infer_video("mock", output, MockSegmenter(True), MockSegmenter(False), 2, 0.35, 0.3, 320)
            self.assertEqual(len(result["damages"]), 1)
            damage = result["damages"][0]
            self.assertEqual(damage["evidence"]["timestamp_s"], 0.0)
            self.assertEqual([view["timestamp_s"] for view in damage["evidence_views"]], [0.0, 0.5])
            self.assertEqual(len(list((output / "frames").glob("*.jpg"))), 2)

    def test_hybrid_scans_once_and_shares_panel_segmentation(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import Mock, patch

        from ai.vehicle360.scan import infer_videos

        def segmenter(detections):
            model = Mock(fixed_size=None)
            model.prepare_input.side_effect = Segmenter.prepare
            model.detect.return_value = detections, np.ones((1, 8, 8))
            return model

        frame = np.zeros((320, 320, 3), dtype=np.uint8)
        marks = [Detection("scratch", 0.9, Box(32, 32, 64, 64))]
        parts = segmenter([])
        with TemporaryDirectory() as temp, patch("ai.vehicle360.scan.iter_frames", return_value=iter([(0, 0.0, frame)])) as read:
            root = Path(temp)
            models = {name: (root / name, segmenter(marks)) for name in ("cardd", "colcar")}
            result = infer_videos("mock", models, parts, 2, 0.35, 0.3, 320)

            read.assert_called_once_with("mock", 2)
            self.assertEqual(parts.detect.call_count, 1)
            self.assertEqual(result["cardd"], result["colcar"])
            self.assertEqual(len(result["cardd"]["damages"]), 1)
            for path, model in models.values():
                self.assertEqual(model.detect.call_count, 1)
                self.assertTrue((path / "frames" / "000000.jpg").is_file())

    def test_damage_runs_at_the_requested_size_and_panels_keep_theirs(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch

        from ai.vehicle360.scan import infer_videos

        class RecordingModel:
            fixed_size = None

            def __init__(self, detections):
                self.detections, self.sizes = detections, []

            def prepare_input(self, frame, size):
                self.sizes.append(size)
                return Segmenter.prepare(frame, size)

            def detect(self, inputs, confidence):
                return list(self.detections), np.ones((1, 8, 8))

        def scan(shape, cpus=1):
            frame = np.random.default_rng(7).integers(0, 256, (*shape, 3), dtype=np.uint8)
            frames = [(index * 15, index / 2, frame) for index in range(3)]
            damage = RecordingModel([Detection("scratch", 0.9, Box(32, 32, 96, 96))])
            other = RecordingModel([])
            parts = RecordingModel([])
            with (
                TemporaryDirectory() as temp,
                patch("ai.vehicle360.scan.iter_frames", return_value=iter(frames)),
                patch("ai.vehicle360.scan.available_cpus", return_value=cpus),
            ):
                root = Path(temp)
                models = {"cardd": (root / "cardd", damage), "colcar": (root / "colcar", other)}
                result = infer_videos("mock", models, parts, 2, 0.35, 0.3, 960)
            return result, damage.sizes, parts.sizes

        result, damage_sizes, part_sizes = scan((1280, 720))
        self.assertEqual(damage_sizes, [960] * 3)
        self.assertEqual(part_sizes, [640] * 3)
        self.assertEqual(result["cardd"]["frames_analyzed"], 3)
        # Running the detectors side by side on a larger machine gives the same result.
        self.assertEqual(scan((1280, 720), cpus=64)[0], result)

    def test_auto_review_uses_crops_and_preserves_candidates_on_partial_failure(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch

        from PIL import Image

        from backend.app.gemini import review_walkaround

        view = {"frame_url": "frames/source.jpg", "bbox": [0.3, 0.3, 0.2, 0.2]}
        damages = [
            {"id": str(i), "evidence_views": [view], "confirmed": False, "review_status": "pending"}
            for i in range(5)
        ]
        with TemporaryDirectory() as temp, patch("backend.app.gemini.settings", return_value=("key", "model")):
            frames = Path(temp)
            Image.new("RGB", (1000, 1000)).save(frames / "source.jpg")

            def request(payload, references, key, model, **kwargs):
                from base64 import b64decode
                from io import BytesIO
                crops = [part["inlineData"] for item in payload["contents"] for part in item["parts"] if "inlineData" in part]
                with Image.open(BytesIO(b64decode(crops[0]["data"]))) as sent:
                    self.assertLess(sent.width, 500)
                if "4" in references:
                    raise ValueError("Unavailable")
                return {"reviews": [{"candidate_id": key, "part": "rear_bumper", "decision": "visible"} for key in references]}

            with patch("backend.app.gemini.ask_gemini", side_effect=request) as api:
                reviews, status = review_walkaround(damages, frames)
            self.assertEqual(api.call_count, 2)
            self.assertEqual(status, "partial")
            self.assertEqual(reviews["0"]["part"], "rear_bumper")
            self.assertEqual(reviews["0"]["source"], "automatic")
            self.assertNotIn("4", reviews)
            self.assertTrue(all(item["review_status"] == "pending" for item in damages))

    def test_review_crop_keeps_context_around_a_thin_mark(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from PIL import Image

        from backend.app.gemini import save_crop

        with TemporaryDirectory() as temp:
            target = Path(temp) / "crop.jpg"
            # A crack 32 × 154 px on a 1080 × 1920 frame, next to the bottom edge.
            save_crop(Image.new("RGB", (1080, 1920)), [0.53, 0.87, 0.03, 0.08], target)
            with Image.open(target) as crop:
                self.assertAlmostEqual(crop.width, 432, delta=2)
                self.assertAlmostEqual(crop.height, 432, delta=2)
                # The candidate is framed in yellow, leaving the mark itself untouched.
                pixels = np.asarray(crop.convert("RGB")).astype(int)
                yellow = (pixels[..., 0] > 180) & (pixels[..., 1] > 150) & (pixels[..., 2] < 110)
                self.assertTrue(yellow.any())
                rows, columns = np.nonzero(yellow)
                self.assertFalse(yellow[rows.min() + 12:rows.max() - 12, columns.min() + 12:columns.max() - 12].any())

    def test_refinement_can_follow_a_mark_across_a_changed_part_label(self):
        from unittest.mock import patch

        from ai.vehicle360.refine import group_candidates

        first = {"type": "crack", "part": "trunk",
                 "evidence": {"timestamp_s": 7.5, "frame_url": "7.5.jpg", "bbox": [0.35, 0.55, 0.17, 0.05]}}
        second = {"type": "crack", "part": "rear_window",
                  "evidence": {"timestamp_s": 8, "frame_url": "8.jpg", "bbox": [0.13, 0.59, 0.19, 0.05]}}
        with patch("ai.vehicle360.refine.motion_overlap", return_value=0.65):
            self.assertEqual(group_candidates([first, second], None), [[first, second]])
        with patch("ai.vehicle360.refine.motion_overlap", return_value=0.30):
            self.assertEqual(group_candidates([first, second], None), [[first], [second]])
        with patch("ai.vehicle360.refine.motion_overlap", side_effect=[None, 0.65]):
            self.assertEqual(group_candidates([first, second], None), [[first, second]])

    def test_gemini_response_requires_each_candidate_and_its_own_views(self):
        from ai.vehicle360.gemini_review import validate_reply

        candidates = {"scratch-a": {"a1", "a2"}, "scratch-b": {"b1"}}
        reply = {"reviews": [
            {"candidate_id": "scratch-a", "decision": "visible", "part": "rear_bumper",
             "type": "scratch", "location": "near_wheel_arch", "view_ids": ["a2"]},
            {"candidate_id": "scratch-b", "decision": "uncertain", "part": "unknown", "type": "unknown",
             "location": "unknown", "view_ids": ["b1"]},
        ]}
        result = validate_reply(reply, candidates)
        self.assertEqual(result["reviews"][0]["description"],
                         "Ratllada visible al para-xocs posterior, prop del pas de roda.")
        self.assertEqual(result["reviews"][1]["description"], "Cal revisar aquesta zona manualment.")
        reply["reviews"][0]["type"] = "perforació"
        with self.assertRaises(ValueError):
            validate_reply(reply, candidates)
        reply["reviews"][0]["type"] = "scratch"
        reply["reviews"][0]["view_ids"] = ["b1"]
        with self.assertRaises(ValueError):
            validate_reply(reply, candidates)

    def test_gemini_discard_needs_two_cited_views(self):
        from ai.vehicle360.gemini_review import validate_reply

        row = {"candidate_id": "mark", "decision": "discarded", "part": "rear_window",
               "type": "unknown", "location": "unknown", "view_ids": ["one"]}
        result = validate_reply({"reviews": [row]}, {"mark": {"one", "two"}})["reviews"][0]
        self.assertEqual(result["decision"], "uncertain")
        self.assertEqual(result["gemini_decision"], "discarded")
        row["view_ids"] = ["one", "two"]
        result = validate_reply({"reviews": [row]}, {"mark": {"one", "two"}})["reviews"][0]
        self.assertEqual(result["decision"], "discarded")

    def test_gemini_discards_parts_background_and_reflections_from_a_single_view(self):
        from ai.vehicle360.gemini_review import validate_reply

        def review(reason):
            row = {"candidate_id": "mark", "decision": "discarded", "reason": reason, "part": "front_left_door",
                   "type": "unknown", "location": "unknown", "view_ids": ["one"]}
            return validate_reply({"reviews": [row]}, {"mark": {"one"}})["reviews"][0]

        # A door handle or the floor is not damage whatever the angle, and a reflection rarely is.
        self.assertEqual(review("standard_part")["decision"], "discarded")
        self.assertEqual(review("background")["decision"], "discarded")
        self.assertEqual(review("reflection")["decision"], "discarded")
        # Dirt or a panel gap may hide a real mark: with one view they stay for the mechanic.
        self.assertEqual(review("dirt")["decision"], "uncertain")
        self.assertEqual(review("panel_gap")["reason"], "panel_gap")
        with self.assertRaises(ValueError):
            review("a hunch")

    def test_each_detector_keeps_its_own_rate_and_threshold(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch

        from ai.vehicle360.hybrid import combine_video
        from ai.vehicle360.scan import infer_videos

        class RecordingModel:
            fixed_size = None
            prepare_input = staticmethod(Segmenter.prepare)

            def __init__(self, label):
                self.label, self.thresholds = label, []

            def detect(self, inputs, confidence):
                self.thresholds.append(confidence)
                return [Detection(self.label, 0.9, Box(32, 32, 96, 96))], np.ones((1, 8, 8))

        frame = np.random.default_rng(11).integers(0, 256, (320, 320, 3), dtype=np.uint8)
        frames = [(index * 7, index / 4, frame) for index in range(5)]
        scratches, dents, parts = RecordingModel("scratch"), RecordingModel("dent"), RecordingModel("hood")
        with TemporaryDirectory() as temp, patch("ai.vehicle360.scan.iter_frames", return_value=iter(frames)) as read:
            root = Path(temp)
            models = {"cardd": (root / "cardd", scratches), "colcar": (root / "colcar", dents)}
            rates, thresholds = {"cardd": 4, "colcar": 2}, {"cardd": 0.30, "colcar": 0.35}
            results = infer_videos("mock", models, parts, rates, thresholds, 0.3, 320)
            read.assert_called_once_with("mock", 4)
            self.assertEqual(scratches.thresholds, [0.30] * 5)
            self.assertEqual(dents.thresholds, [0.35] * 3)  # every other sampled frame
            self.assertEqual({name: result["frames_analyzed"] for name, result in results.items()},
                             {"cardd": 5, "colcar": 3})
            # Results taken at different rates and thresholds still combine.
            for name, result in results.items():
                result["settings"] = {"fps": rates[name], "size": 320, "confidence": thresholds[name],
                                      "part_confidence": 0.3, "detector": name}
                (root / name / "result.json").write_text(json.dumps(result), encoding="utf-8")
            combine_video(root / "cardd", root / "colcar", root / "combined")
            combined = json.loads((root / "combined" / "result.json").read_text(encoding="utf-8"))
            self.assertEqual([item["detector"] for item in combined["damages"]], ["cardd"])
