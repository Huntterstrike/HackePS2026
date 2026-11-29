import ast
import ctypes
import os
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort

from ai.vehicle360.evidence import select_views


DAMAGE_TYPES = {
    "crack": "crack",
    "dent": "dent",
    "glass shatter": "broken_part",
    "lamp broken": "broken_part",
    "scratch": "scratch",
    "tire flat": "other",
}
VEHICLE_PARTS = {
    "back_bumper": "rear_bumper",
    "back_glass": "rear_window",
    "back_left_door": "rear_left_door",
    "back_left_light": "taillight_left",
    "back_right_door": "rear_right_door",
    "back_right_light": "taillight_right",
    "front_bumper": "front_bumper",
    "front_glass": "windshield",
    "front_left_door": "front_left_door",
    "front_left_light": "headlight_left",
    "front_right_door": "front_right_door",
    "front_right_light": "headlight_right",
    "hood": "hood",
    "left_mirror": "left_mirror",
    "right_mirror": "right_mirror",
    "tailgate": "trunk",
    "trunk": "trunk",
}


@dataclass(frozen=True)
class Box:
    x1: float
    y1: float
    x2: float
    y2: float

    def xywh(self):
        return self.x1, self.y1, self.x2 - self.x1, self.y2 - self.y1

    def iou(self, other):
        width = max(0, min(self.x2, other.x2) - max(self.x1, other.x1))
        height = max(0, min(self.y2, other.y2) - max(self.y1, other.y1))
        intersection = width * height
        if not intersection:
            return 0.0
        _, _, width_a, height_a = self.xywh()
        _, _, width_b, height_b = other.xywh()
        return intersection / (width_a * height_a + width_b * height_b - intersection)


@dataclass(frozen=True)
class Detection:
    label: str
    score: float
    box: Box
    coefficients: np.ndarray | None = None


@dataclass(frozen=True)
class FrameTransform:
    width: int
    height: int
    left: int
    top: int

    def pixel_box(self, box):
        return Box(
            self.left + box.x1 * self.width,
            self.top + box.y1 * self.height,
            self.left + box.x2 * self.width,
            self.top + box.y2 * self.height,
        )

    def normalized(self, box):
        x1, x2 = np.clip((np.array([box.x1, box.x2]) - self.left) / self.width, 0, 1)
        y1, y2 = np.clip((np.array([box.y1, box.y2]) - self.top) / self.height, 0, 1)
        return tuple(map(float, (x1, y1, x2 - x1, y2 - y1)))


def damage_type(model_label):
    return DAMAGE_TYPES[model_label.replace("_", " ")]


def available_cpus():
    return os.process_cpu_count() or 1


def session_threads():
    # Past four threads these models barely speed up; spare cores run the detectors side by side.
    return min(4, available_cpus())


def cuda_devices():
    """NVIDIA GPUs the driver can use; zero when there is no driver or none is visible."""
    try:
        driver = ctypes.CDLL("nvcuda.dll" if os.name == "nt" else "libcuda.so.1")
    except OSError:
        return 0
    count = ctypes.c_int(0)
    if driver.cuInit(0) or driver.cuDeviceGetCount(ctypes.byref(count)):
        return 0
    return count.value


@cache
def execution_providers():
    """The GPU when this ONNX Runtime build has CUDA and the driver sees one; otherwise the CPU."""
    # Asking for CUDA with no usable GPU can crash the process instead of falling back.
    if "CUDAExecutionProvider" not in ort.get_available_providers() or not cuda_devices():
        return ["CPUExecutionProvider"]
    ort.preload_dlls()  # CUDA and cuDNN come as pip packages
    gpu_options = {
        # The default exhaustive search times every convolution on the first frames.
        "cudnn_conv_algo_search": "HEURISTIC",
        "arena_extend_strategy": "kSameAsRequested",
    }
    return [("CUDAExecutionProvider", gpu_options), "CPUExecutionProvider"]


class Segmenter:
    def __init__(self, path: Path, *, antialias=False):
        self.antialias = antialias
        options = ort.SessionOptions()
        options.intra_op_num_threads = session_threads()
        self.session = ort.InferenceSession(
            str(path), sess_options=options, providers=execution_providers()
        )
        self.provider = self.session.get_providers()[0]
        input_spec = self.session.get_inputs()[0]
        self.input_name = input_spec.name
        height, width = input_spec.shape[2:]
        self.fixed_size = height if isinstance(height, int) and height == width else None
        self.labels = ast.literal_eval(self.session.get_modelmeta().custom_metadata_map["names"])

    def prepare_input(self, frame, size):
        return self.prepare(
            frame, self.fixed_size or size, square=self.fixed_size is not None, antialias=self.antialias
        )

    @staticmethod
    def prepare(frame, size, *, square=False, antialias=False):
        height, width = frame.shape[:2]
        ratio = size / max(height, width)
        resized_w = max(1, round(width * ratio))
        resized_h = max(1, round(height * ratio))
        if square:
            pad_w, pad_h = size - resized_w, size - resized_h
        else:
            pad_w, pad_h = -resized_w % 32, -resized_h % 32
        left, top = pad_w // 2, pad_h // 2
        # Bilinear shrinking by 3x or more aliases reflections into marks the scratch detector reports.
        shrink = cv2.INTER_AREA if antialias and ratio < 1 else cv2.INTER_LINEAR
        resized = cv2.resize(frame, (resized_w, resized_h), interpolation=shrink)
        padded = cv2.copyMakeBorder(
            resized, top, pad_h - top, left, pad_w - left, cv2.BORDER_CONSTANT, value=(114,) * 3
        )
        rgb = cv2.cvtColor(padded, cv2.COLOR_BGR2RGB)
        inputs = np.ascontiguousarray(rgb.transpose(2, 0, 1)[None], dtype=np.float32)
        inputs /= 255.0
        return inputs, FrameTransform(resized_w, resized_h, left, top)

    def detect(self, inputs, confidence):
        # A detection-only copy of a damage model has no mask prototypes.
        rows, *protos = self.session.run(None, {self.input_name: inputs})
        rows = rows[0].T
        scores = rows[:, 4:4 + len(self.labels)]
        classes = scores.argmax(axis=1)
        best = scores.max(axis=1)
        detections = []
        for class_id in np.unique(classes[best > confidence]):
            selected = np.flatnonzero((classes == class_id) & (best > confidence))
            xywh = rows[selected, :4].copy()
            xywh[:, :2] -= xywh[:, 2:] / 2
            keep = cv2.dnn.NMSBoxes(xywh.tolist(), best[selected].tolist(), confidence, 0.5)
            for index in np.asarray(keep).reshape(-1):
                x, y, w, h = map(float, xywh[index])
                detections.append(Detection(
                    self.labels[int(class_id)], float(best[selected[index]]),
                    Box(x, y, x + w, y + h), rows[selected[index], 4 + len(self.labels):],
                ))
        return detections, protos[0][0] if protos else None


def assign_part(box, panels, protos, input_shape):
    height, width = input_shape
    proto_h, proto_w = protos.shape[1:]
    fractions = np.array([0.25, 0.5, 0.75])
    _, _, box_w, box_h = box.xywh()
    x, y = np.meshgrid(box.x1 + fractions * box_w, box.y1 + fractions * box_h)
    x, y = x.ravel(), y.ravel()
    grid_x = np.clip((x * proto_w / width).astype(int), 0, proto_w - 1)
    grid_y = np.clip((y * proto_h / height).astype(int), 0, proto_h - 1)
    samples = protos[:, grid_y, grid_x]

    strongest = 0.0
    part = None
    for panel in panels:
        bounds = panel.box
        inside_box = (x >= bounds.x1) & (x <= bounds.x2) & (y >= bounds.y1) & (y <= bounds.y2)
        if panel.coefficients is None or not inside_box.any():
            continue
        coverage = np.mean(inside_box & (panel.coefficients @ samples > 0))
        score = coverage * panel.score
        if coverage >= 4 / 9 and score > strongest:
            strongest = score
            part = VEHICLE_PARTS.get(panel.label)
    return part


@dataclass(frozen=True)
class Observation:
    seconds: float
    damage: Detection
    part: str | None
    frame: str
    bbox: tuple[float, float, float, float] = ()
    sharpness: float = 0.0

    def view(self):
        return {
            "timestamp_s": round(self.seconds, 3),
            "frame_url": f"frames/{self.frame}",
            "bbox": [round(coordinate, 5) for coordinate in self.bbox],
            "sharpness": self.sharpness,
        }


@dataclass
class Track:
    last: Observation
    best: Observation
    views: list[dict] = field(default_factory=list)


def merge(tracks, observation):
    compatible = [
        track for track in tracks
        if 0 < observation.seconds - track.last.seconds <= 2
        and track.last.damage.label == observation.damage.label
        and (track.last.part is None or observation.part is None or track.last.part == observation.part)
    ]
    match = max(compatible, key=lambda track: track.last.damage.box.iou(observation.damage.box),
                default=None)
    if match is None or match.last.damage.box.iou(observation.damage.box) < 0.25:
        tracks.append(Track(observation, observation, [observation.view()]))
        return
    earlier_views = match.views or [match.best.view()]
    match.last = observation
    if (observation.part is not None, observation.damage.score) > (
        match.best.part is not None, match.best.damage.score
    ):
        match.best = observation
    match.views = select_views(match.best.view(), [*earlier_views, observation.view()])
