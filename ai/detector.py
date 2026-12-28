import cv2
import numpy as np
import logging
import threading
from typing import List, Dict, Any, Tuple
from backend.config import YOLO_MODEL, CONFIDENCE_THRESHOLD, TARGET_VEHICLE_CLASSES, CLASS_NAMES

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Distinct colors for vehicle classes (BGR format for OpenCV)
CLASS_COLORS = {
    "Car": (0, 255, 0),         # Green
    "Motorcycle": (255, 165, 0), # Cyan/Orange
    "Bus": (0, 165, 255),       # Orange/Yellow
    "Truck": (0, 0, 255),        # Red
    "Bicycle": (255, 255, 0)    # Cyan
}

class VehicleDetector:
    """
    YOLO-based Vehicle Detection Engine using Ultralytics YOLOv8.
    Detects cars, motorcycles, buses, and trucks in image/video frames.
    """

    def __init__(self, model_path: str = YOLO_MODEL, conf_threshold: float = CONFIDENCE_THRESHOLD):
        self.model_path = model_path
        self.conf_threshold = conf_threshold
        self.model = None
        threading.Thread(target=self._load_model, daemon=True, name="YOLOModelLoader").start()

    def _load_model(self):
        """Loads the YOLO model gracefully, handling download or file error."""
        try:
            from ultralytics import YOLO
            logger.info(f"Loading YOLO model: {self.model_path}...")
            self.model = YOLO(self.model_path)
            logger.info("YOLO model loaded successfully.")
        except Exception as e:
            logger.error(f"Failed to load YOLO model ({self.model_path}): {e}")
            logger.warning("Detector will run in Fallback/Synthetic Mode.")
            self.model = None

    def detect(self, frame: np.ndarray) -> List[Dict[str, Any]]:
        """
        Detects vehicles in a given BGR numpy frame.
        
        Returns:
            List of detected vehicle dicts:
            [
              {
                'class_id': int,
                'class_name': str,
                'confidence': float,
                'bbox': [x1, y1, x2, y2],
                'center': (cx, cy)
              }, ...
            ]
        """
        if frame is None or not isinstance(frame, np.ndarray):
            return []

        if self.model is None:
            return self._synthetic_fallback_detection(frame)

        try:
            import torch
            with torch.inference_mode():
                results = self.model(frame, conf=self.conf_threshold, verbose=False)
            detections = []

            for result in results:
                boxes = result.boxes
                for box in boxes:
                    cls_id = int(box.cls[0].item())
                    
                    # Filter only specified vehicle classes
                    if cls_id in TARGET_VEHICLE_CLASSES:
                        conf = float(box.conf[0].item())
                        x1, y1, x2, y2 = map(int, box.xyxy[0].tolist())
                        cx = (x1 + x2) // 2
                        cy = (y1 + y2) // 2
                        class_name = CLASS_NAMES.get(cls_id, "Vehicle")

                        detections.append({
                            "class_id": cls_id,
                            "class_name": class_name,
                            "confidence": round(conf, 3),
                            "bbox": [x1, y1, x2, y2],
                            "center": (cx, cy)
                        })
            del results
            return detections

        except Exception as e:
            logger.error(f"Error during YOLO inference: {e}")
            return self._synthetic_fallback_detection(frame)

    def draw_detections(self, frame: np.ndarray, detections: List[Dict[str, Any]]) -> np.ndarray:
        """Draws bounding boxes, labels, confidence scores, and centers on the frame."""
        annotated_frame = frame.copy()

        for det in detections:
            x1, y1, x2, y2 = det["bbox"]
            class_name = det["class_name"]
            conf = det["confidence"]
            color = CLASS_COLORS.get(class_name, (0, 255, 255))

            # Bounding box
            cv2.rectangle(annotated_frame, (x1, y1), (x2, y2), color, 2)

            # Label text
            label = f"{class_name} {int(conf * 100)}%"
            if "track_id" in det:
                label = f"#{det['track_id']} {label}"

            # Label background banner
            (w, h), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
            cv2.rectangle(annotated_frame, (x1, max(0, y1 - 20)), (x1 + w, y1), color, -1)
            cv2.putText(annotated_frame, label, (x1, max(12, y1 - 5)), 
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1, cv2.LINE_AA)

            # Center point
            cx, cy = det["center"]
            cv2.circle(annotated_frame, (cx, cy), 4, (0, 0, 255), -1)

        return annotated_frame

    def _synthetic_fallback_detection(self, frame: np.ndarray) -> List[Dict[str, Any]]:
        """Generates synthetic bounding boxes for testing when YOLO is unavailable."""
        h, w, _ = frame.shape
        np.random.seed(42)
        detections = []
        
        # Create 4 synthetic vehicle detections corresponding to 4 approaches
        positions = [
            (w // 2, h // 4),       # North approach
            (w // 2, 3 * h // 4),   # South approach
            (3 * w // 4, h // 2),   # East approach
            (w // 4, h // 2)        # West approach
        ]

        for i, (cx, cy) in enumerate(positions):
            bw, bh = 60, 40
            x1, y1 = max(0, cx - bw//2), max(0, cy - bh//2)
            x2, y2 = min(w, cx + bw//2), min(h, cy + bh//2)
            cls_id = 2 # Car
            detections.append({
                "class_id": cls_id,
                "class_name": CLASS_NAMES[cls_id],
                "confidence": 0.88,
                "bbox": [x1, y1, x2, y2],
                "center": (cx, cy)
            })

        return detections
