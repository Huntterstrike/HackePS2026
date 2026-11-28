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
