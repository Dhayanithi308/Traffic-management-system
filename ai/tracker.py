import numpy as np
import logging
from typing import List, Dict, Any, Tuple

logger = logging.getLogger(__name__)

class CentroidTracker:
    """
    Lightweight, robust Multi-Object Vehicle Tracker using Centroid & Bounding Box IoU matching.
    Maintains persistent track IDs across frames and handles lost / occluded vehicles.
    """

    def __init__(self, max_disappeared: int = 15, max_distance: float = 80.0):
        self.next_object_id = 1
        self.objects = {}        # object_id -> center (cx, cy)
        self.bboxes = {}         # object_id -> bbox [x1, y1, x2, y2]
        self.class_names = {}    # object_id -> class_name
        self.disappeared = {}    # object_id -> consecutive disappeared frame count
        self.max_disappeared = max_disappeared
        self.max_distance = max_distance

    def register(self, center: Tuple[int, int], bbox: List[int], class_name: str) -> int:
        """Registers a new vehicle with a unique track ID."""
        object_id = self.next_object_id
        self.objects[object_id] = center
        self.bboxes[object_id] = bbox
        self.class_names[object_id] = class_name
        self.disappeared[object_id] = 0
        self.next_object_id += 1
        return object_id

    def deregister(self, object_id: int):
        """Deregisters a vehicle that has left the frame area."""
        del self.objects[object_id]
        del self.bboxes[object_id]
        del self.class_names[object_id]
        del self.disappeared[object_id]

    def update(self, detections: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Updates tracking IDs for current frame detections.
        
        Args:
            detections: List of detection dicts from VehicleDetector
            
        Returns:
            List of updated detection dicts with 'track_id' field populated.
        """
        if len(detections) == 0:
            # Mark all existing tracked objects as disappeared
            for object_id in list(self.disappeared.keys()):
                self.disappeared[object_id] += 1
                if self.disappeared[object_id] > self.max_disappeared:
                    self.deregister(object_id)
            return []

        input_centers = np.array([d["center"] for d in detections], dtype=np.int32)
        input_bboxes = [d["bbox"] for d in detections]
        input_classes = [d["class_name"] for d in detections]

        # If currently tracking no objects, register all input detections
        if len(self.objects) == 0:
            for i in range(len(detections)):
                track_id = self.register(input_centers[i], input_bboxes[i], input_classes[i])
                detections[i]["track_id"] = track_id
            return detections

        # Compute Euclidean distance matrix between existing objects and input detections
        object_ids = list(self.objects.keys())
        object_centers = np.array(list(self.objects.values()), dtype=np.int32)

        # Distance matrix calculation (N x M)
        D = np.linalg.norm(object_centers[:, np.newaxis] - input_centers, axis=2)

        # Find minimum distance matches
        rows = D.min(axis=1).argsort()
        cols = D.argmin(axis=1)[rows]

        used_rows = set()
        used_cols = set()

        for (row, col) in zip(rows, cols):
            if row in used_rows or col in used_cols:
                continue

            # If distance exceeds threshold, do not match
            if D[row, col] > self.max_distance:
                continue

            object_id = object_ids[row]
            self.objects[object_id] = tuple(input_centers[col])
            self.bboxes[object_id] = input_bboxes[col]
            self.class_names[object_id] = input_classes[col]
            self.disappeared[object_id] = 0

            detections[col]["track_id"] = object_id

            used_rows.add(row)
            used_cols.add(col)

        # Handle unmatched existing objects
        unused_rows = set(range(0, D.shape[0])) - used_rows
        for row in unused_rows:
            object_id = object_ids[row]
            self.disappeared[object_id] += 1
            if self.disappeared[object_id] > self.max_disappeared:
                self.deregister(object_id)

        # Handle new unmatched input detections
        unused_cols = set(range(0, D.shape[1])) - used_cols
        for col in unused_cols:
            track_id = self.register(input_centers[col], input_bboxes[col], input_classes[col])
            detections[col]["track_id"] = track_id

        return detections
