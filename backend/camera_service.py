import cv2
import time
import threading
import logging
import os
import numpy as np
from typing import Dict, Any, Tuple, Optional, List
from pathlib import Path

from backend.config import (
    VIDEO_SOURCE, VIDEO_LOOP, TARGET_VEHICLE_CLASSES, CLASS_NAMES, 
    DEFAULT_ROIS, APPROACHES, VIDEO_DIR
)
from backend.detection import DetectionService
from backend.tracking import TrackingService
from backend.lane_analysis import LaneAnalyzer

logger = logging.getLogger(__name__)

class CameraStreamManager:
    """
    Manager for Real 4-Way Traffic Intersection Video Capture, Decoupled YOLOv8 Inference,
    Persistent Centroid Tracking, Calibrated Approach Analysis, Central Signal Rendering,
    and Smooth MJPEG Live Streaming at Native 25.0 FPS.
    """

    def __init__(self, source=None):
        if source is None:
            self.source = VIDEO_SOURCE
        else:
            self.source = source

        self.video_loop = VIDEO_LOOP
        self.cap: Optional[cv2.VideoCapture] = None
        self.is_video_live = False
        self.video_fps = 25.0
        self.yolo_fps = 0.0
        self.frame_width = 1280
        self.frame_height = 720
        self.total_frames = 0
        self.current_frame_idx = 0
        
        self.detector_service = DetectionService()
        self.tracker_service = TrackingService()
        self.lane_analyzer = LaneAnalyzer()

        # Decoupled threading state
        self.latest_raw_frame: Optional[np.ndarray] = None
        self.latest_annotated_frame: Optional[np.ndarray] = None
        self.latest_jpeg: Optional[bytes] = None

        # Cached tracking and detection state from background inference
        self.cached_tracked: List[Dict[str, Any]] = []
        self.cached_lane_metrics: Dict[str, Any] = {}
        self.current_signal_state: str = "NS_GREEN"

        # Initialize approach metrics
        for app in APPROACHES:
            self.cached_lane_metrics[app] = {
                "vehicle_count": 0,
                "vehicle_density": 0.0,
                "queue_length": 0,
                "waiting_time": 0.0,
                "traffic_flow": 0.0,
                "traffic_score": 0.0,
                "type_distribution": {"Bicycle": 0, "Car": 0, "Motorcycle": 0, "Bus": 0, "Truck": 0}
            }
        self.cached_lane_metrics["Intersection"] = {"vehicle_count": 0, "vehicles": []}

        self.latest_detection_summary: Dict[str, Any] = {
            "camera": "LIVE",
            "source_type": "TRAFFIC_VIDEO",
            "source_name": Path(str(self.source)).name if not isinstance(self.source, int) else "Webcam",
            "model_loaded": self.detector_service.detector.model is not None,
            "tracker_active": True,
            "video_fps": 25.0,
            "yolo_fps": 0.0,
            "video_loop": self.video_loop,
            "total_vehicles": 0,
            "intersection_vehicles": 0,
            "vehicle_counts": {
                "car": 0,
                "motorcycle": 0,
                "bus": 0,
                "truck": 0,
                "bicycle": 0
            },
            "approaches": {
                "North": 0,
                "South": 0,
                "East": 0,
                "West": 0
            }
        }

        self.lock = threading.Lock()
        self.running = True

        self._open_capture()

        # Start two decoupled threads:
        # 1. Video capture & smooth 25 FPS frame rendering thread
        self.capture_thread = threading.Thread(target=self._capture_and_stream_loop, daemon=True)
        # 2. Asynchronous YOLO inference & tracking worker thread
        self.inference_thread = threading.Thread(target=self._inference_worker_loop, daemon=True)

        self.capture_thread.start()
        self.inference_thread.start()

        logger.info(f"CameraStreamManager initialized with video source: {self.source}")

    def _open_capture(self) -> bool:
        """Safely opens the traffic video file or configured video stream."""
        if self.cap is not None:
            try:
                self.cap.release()
            except Exception:
                pass
            self.cap = None

        target = self.source
        if isinstance(target, str) and not target.isdigit():
            p = Path(target)
            if not p.is_file():
                alt = VIDEO_DIR / "intersection.mp4"
                if alt.is_file():
                    target = str(alt)
                else:
                    logger.error(f"Traffic video file not found at: {target}")
                    self.is_video_live = False
                    return False
            else:
                target = str(p.resolve())

        logger.info(f"Opening traffic video stream: {target}...")
        try:
            if isinstance(target, int):
                cap = cv2.VideoCapture(target, cv2.CAP_DSHOW)
                if not cap.isOpened():
                    cap = cv2.VideoCapture(target)
            else:
                cap = cv2.VideoCapture(target)

            if cap.isOpened():
                self.cap = cap
                self.is_video_live = True
                self.video_fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
                self.frame_width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or 1280
                self.frame_height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or 720
                self.total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
                logger.info(f"Successfully opened video {target} ({self.frame_width}x{self.frame_height} @ {self.video_fps:.1f} FPS, {self.total_frames} frames)")
                return True
            else:
                logger.warning(f"Failed to open video source: {target}")
                self.is_video_live = False
                return False
        except Exception as e:
            logger.error(f"Error opening video source {target}: {e}")
            self.is_video_live = False
            return False

    def set_signal_state(self, signal_state: str):
        """Allows external controller to synchronize central signal state with video overlay."""
        with self.lock:
            self.current_signal_state = signal_state

    def _scale_rois_to_frame(self, w: int, h: int) -> Dict[str, list]:
        """Scales calibrated physical approach polygons to match actual frame dimensions."""
        base_w = 1280.0
        base_h = 720.0
        sx = w / base_w
        sy = h / base_h
        scaled = {}
        for app, poly in DEFAULT_ROIS.items():
            scaled[app] = [(int(pt[0] * sx), int(pt[1] * sy)) for pt in poly]
        return scaled

    def _generate_fallback_frame(self, message: str = "TRAFFIC VIDEO OFFLINE") -> bytes:
        img = np.zeros((720, 1280, 3), dtype=np.uint8)
        for y in range(720):
            val = int(14 + (y / 720.0) * 12)
            img[y, :] = (val, val, val)

        cv2.rectangle(img, (40, 40), (1240, 680), (45, 55, 72), 2)
        cv2.putText(img, "REAL-TIME AI TRAFFIC ANALYSIS - 4-WAY INTERSECTION", (240, 280), 
                    cv2.FONT_HERSHEY_DUPLEX, 1.0, (255, 255, 255), 2)
        cv2.putText(img, message, (440, 360), 
                    cv2.FONT_HERSHEY_SIMPLEX, 0.85, (0, 165, 255), 2)
        cv2.putText(img, "Source: video/intersection.mp4", (450, 430), 
                    cv2.FONT_HERSHEY_SIMPLEX, 0.65, (160, 174, 192), 1)

        _, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 75])
        return buf.tobytes()

    def _capture_and_stream_loop(self):
        """
        Dedicated capture and rendering thread. Reads at native 25 FPS,
        overlays current tracked vehicles and central signal, and produces smooth JPEG stream.
        """
        frame_interval = 1.0 / max(10.0, self.video_fps)

        while self.running:
            start_loop_t = time.time()

            if self.cap is None or not self.cap.isOpened():
                opened = self._open_capture()
                if not opened:
                    with self.lock:
                        self.latest_jpeg = self._generate_fallback_frame("VIDEO SOURCE NOT FOUND")
                        self.is_video_live = False
                    time.sleep(1.0)
                    continue

            ret, frame = self.cap.read()
            if not ret or frame is None:
                if self.video_loop:
                    self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    time.sleep(0.02)
                    continue
                else:
                    with self.lock:
                        self.is_video_live = False
                        self.latest_jpeg = self._generate_fallback_frame("VIDEO PLAYBACK FINISHED")
                    time.sleep(1.0)
                    continue

            h, w, _ = frame.shape
            self.frame_width = w
            self.frame_height = h
            self.is_video_live = True

            # Make frame available to the inference worker
            with self.lock:
                self.latest_raw_frame = frame
                tracked_snapshot = list(self.cached_tracked)
                metrics_snapshot = dict(self.cached_lane_metrics)
                sig_state = self.current_signal_state

            # Annotate frame using the most recent tracking and approach results
            scaled_rois = self._scale_rois_to_frame(w, h)
            annotated = self._annotate_frame(frame, tracked_snapshot, scaled_rois, metrics_snapshot, sig_state)

            _, buf = cv2.imencode(".jpg", annotated, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
            jpeg_bytes = buf.tobytes()

            with self.lock:
                self.latest_annotated_frame = annotated
                self.latest_jpeg = jpeg_bytes

            # Pace loop to match native video frame rate smoothly
            elapsed = time.time() - start_loop_t
            sleep_time = max(0.005, frame_interval - elapsed)
            time.sleep(sleep_time)

    def _inference_worker_loop(self):
        """
        Asynchronous background worker running YOLOv8 detection + centroid tracking.
        Does not block video playback. Runs at highest possible inference FPS (8-12 FPS).
        """
        fps_count = 0
        fps_start = time.time()
        last_analysis_time = time.time()

        while self.running:
            # Grab latest raw frame safely
            with self.lock:
                frame = None if self.latest_raw_frame is None else self.latest_raw_frame.copy()

            if frame is None:
                time.sleep(0.04)
                continue

            h, w, _ = frame.shape
            scaled_rois = self._scale_rois_to_frame(w, h)
            self.lane_analyzer.rois = scaled_rois

            # Measure inference FPS
            fps_count += 1
            if time.time() - fps_start >= 1.0:
                self.yolo_fps = round(fps_count / (time.time() - fps_start), 1)
                fps_count = 0
                fps_start = time.time()

            try:
                # 1. Main frame detection (cars, buses, trucks, motorcycles, bicycles)
                main_dets = self.detector_service.detector.detect(frame)

                # 2. High-resolution crop detection for North approach (0:310, 530:790)
                # Slices the nadir top-down approach so queued vehicles are cleanly identified
                nx1, ny1, nx2, ny2 = 530, 0, 790, 310
                if nx2 <= w and ny2 <= h:
                    north_crop = frame[ny1:ny2, nx1:nx2]
                    try:
                        import torch
                        with torch.inference_mode():
                            n_res = self.detector_service.detector.model(north_crop, conf=0.22, classes=[1, 2, 3, 5, 6, 7, 67], verbose=False)
                        for b in n_res[0].boxes:
                            cls_id = int(b.cls[0].item())
                            conf = float(b.conf[0].item())
                            xyxy = [int(v) for v in b.xyxy[0].tolist()]
                            full_bbox = [xyxy[0] + nx1, xyxy[1] + ny1, xyxy[2] + nx1, xyxy[3] + ny1]
                            cx = (full_bbox[0] + full_bbox[2]) // 2
                            cy = (full_bbox[1] + full_bbox[3]) // 2
                            cname = "Truck" if (xyxy[3] - xyxy[1]) > 55 else "Car"
                            main_dets.append({
                                "class_id": 2 if cname == "Car" else 7,
                                "class_name": cname,
                                "confidence": round(conf, 3),
                                "bbox": full_bbox,
                                "center": (cx, cy)
                            })
                        del n_res
                    except Exception as err:
                        logger.debug(f"North crop inference notice: {err}")

                # Periodically collect garbage every 300 frames
                if fps_count % 300 == 0:
                    import gc
                    gc.collect()

                # 3. Centroid Tracking
                tracked = self.tracker_service.update_tracks(main_dets)

                # 4. Physical 4-Way Approach Analysis
                curr_time = time.time()
                dt = max(0.05, curr_time - last_analysis_time)
                last_analysis_time = curr_time
                lane_metrics = self.lane_analyzer.analyze_frame_traffic(tracked, dt_seconds=dt)

                # 5. Compile summaries
                v_counts = {"car": 0, "motorcycle": 0, "bus": 0, "truck": 0, "bicycle": 0}
                for det in tracked:
                    cname = det.get("class_name", "").lower()
                    if cname in v_counts:
                        v_counts[cname] += 1

                app_counts = {
                    app: lane_metrics.get(app, {}).get("vehicle_count", 0)
                    for app in APPROACHES
                }
                inter_count = lane_metrics.get("Intersection", {}).get("vehicle_count", 0)

                # Strict mathematical equality: TOTAL = N + S + E + W
                total_approach_v = sum(app_counts.values())

                source_name = Path(str(self.source)).name if not isinstance(self.source, int) else "Webcam"

                # Update shared cache
                with self.lock:
                    self.cached_tracked = tracked
                    self.cached_lane_metrics = lane_metrics
                    self.latest_detection_summary = {
                        "camera": "LIVE",
                        "source_type": "TRAFFIC_VIDEO",
                        "source_name": source_name,
                        "model_loaded": self.detector_service.detector.model is not None,
                        "tracker_active": True,
                        "video_fps": round(self.video_fps, 1),
                        "yolo_fps": self.yolo_fps,
                        "video_loop": self.video_loop,
                        "total_vehicles": total_approach_v,
                        "intersection_vehicles": inter_count,
                        "vehicle_counts": v_counts,
                        "approaches": app_counts
                    }

            except Exception as e:
                logger.error(f"Error in background inference loop: {e}")

            time.sleep(0.01)

    def _annotate_frame(
        self, 
        frame: np.ndarray, 
        tracked: list, 
        rois: Dict[str, list], 
        lane_metrics: Dict[str, Any],
        signal_state: str = "NS_GREEN"
    ) -> np.ndarray:
        """
        Renders clean vehicle bounding boxes, subtle approach road boundaries,
        and EXACTLY ONE CENTRAL TRAFFIC SIGNAL at the center intersection.
        """
        annotated = frame.copy()
        h, w, _ = annotated.shape

        # A. Subtle Physical Road Approach Boundaries (clean thin lines)
        for app_name, poly in rois.items():
            pts = np.array(poly, dtype=np.int32).reshape((-1, 1, 2))
            # Subtle boundary lines: yellow for intersection, light slate for approaches
            b_color = (0, 200, 255) if app_name == "Intersection" else (80, 90, 105)
            cv2.polylines(annotated, [pts], True, b_color, 1, cv2.LINE_AA)

        # B. Clean Approach Name Markings (positioned near outer road entries)
        cv2.putText(annotated, "NORTH ROAD APPROACH", (w // 2 - 80, 26), 
                    cv2.FONT_HERSHEY_SIMPLEX, 0.48, (220, 220, 220), 1, cv2.LINE_AA)
        cv2.putText(annotated, "SOUTH ROAD APPROACH", (w // 2 - 80, h - 18), 
                    cv2.FONT_HERSHEY_SIMPLEX, 0.48, (220, 220, 220), 1, cv2.LINE_AA)
        cv2.putText(annotated, "WEST ROAD APPROACH", (18, 275), 
                    cv2.FONT_HERSHEY_SIMPLEX, 0.48, (220, 220, 220), 1, cv2.LINE_AA)
        cv2.putText(annotated, "EAST ROAD APPROACH", (w - 210, 275), 
                    cv2.FONT_HERSHEY_SIMPLEX, 0.48, (220, 220, 220), 1, cv2.LINE_AA)

        # C. Vehicle Detections (Class + Confidence + Track ID + Centroid)
        class_colors = {
            "Car": (34, 197, 94),        # Green
            "Motorcycle": (0, 200, 255), # Amber
            "Bus": (255, 180, 0),        # Cyan/Blue
            "Truck": (50, 70, 255),      # Red/Orange
            "Bicycle": (220, 100, 255)   # Purple
        }

        for veh in tracked:
            x1, y1, x2, y2 = veh["bbox"]
            cname = veh.get("class_name", "Car")
            conf = veh.get("confidence", 0.0)
            track_id = veh.get("track_id", "")
            color = class_colors.get(cname, (34, 197, 94))

            # Bounding box
            cv2.rectangle(annotated, (x1, y1), (x2, y2), color, 2)

            # Label banner
            id_str = f"#{track_id} " if track_id else ""
            label = f"{id_str}{cname}"
            (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.40, 1)
            
            bg_y1 = max(0, y1 - 16)
            cv2.rectangle(annotated, (x1, bg_y1), (x1 + tw + 6, y1), color, -1)
            cv2.putText(annotated, label, (x1 + 3, max(11, y1 - 4)), 
                        cv2.FONT_HERSHEY_SIMPLEX, 0.40, (15, 23, 42), 1, cv2.LINE_AA)

            # Centroid point
            cx, cy = veh["center"]
            cv2.circle(annotated, (cx, cy), 3, (0, 0, 255), -1)

        # D. EXACTLY ONE CENTRAL TRAFFIC SIGNAL (At physical intersection center: cx=660, cy=395)
        center_x = int(660 * (w / 1280.0))
        center_y = int(395 * (h / 720.0))

        # Determine signal lamp color from FSM state
        if "GREEN" in signal_state:
            lamp_bgr = (34, 197, 94)    # Green
            glow_bgr = (40, 120, 40)
            sig_txt = "GREEN"
        elif "YELLOW" in signal_state:
            lamp_bgr = (0, 215, 255)    # Yellow / Amber
            glow_bgr = (40, 100, 120)
            sig_txt = "YELLOW"
        else:
            lamp_bgr = (50, 50, 240)    # Red (All-Red)
            glow_bgr = (30, 30, 110)
            sig_txt = "ALL RED"

        # Signal housing circle + glow
        cv2.circle(annotated, (center_x, center_y), 24, glow_bgr, -1)
        cv2.circle(annotated, (center_x, center_y), 20, (15, 23, 42), -1)
        cv2.circle(annotated, (center_x, center_y), 20, (255, 255, 255), 2)
        cv2.circle(annotated, (center_x, center_y), 13, lamp_bgr, -1)

        # Signal label pill right below center light
        cv2.rectangle(annotated, (center_x - 55, center_y + 26), (center_x + 55, center_y + 46), (15, 23, 42), -1)
        cv2.rectangle(annotated, (center_x - 55, center_y + 26), (center_x + 55, center_y + 46), (255, 255, 255), 1)
        cv2.putText(annotated, f"SIGNAL: {sig_txt}", (center_x - 48, center_y + 40), 
                    cv2.FONT_HERSHEY_SIMPLEX, 0.38, lamp_bgr, 1, cv2.LINE_AA)

        # E. Minimal Top HUD Overlay (Clean enterprise dark pill)
        cv2.rectangle(annotated, (12, 10), (450, 36), (15, 23, 42), -1)
        cv2.rectangle(annotated, (12, 10), (450, 36), (45, 55, 72), 1)
        cv2.putText(annotated, f"4-WAY INTERSECTION AI | VIDEO: {self.video_fps:.1f} FPS | YOLO: {self.yolo_fps:.1f} FPS", 
                    (20, 27), cv2.FONT_HERSHEY_SIMPLEX, 0.40, (74, 222, 128), 1, cv2.LINE_AA)

        # F. Bottom Approach Summary Pill (Guaranteed N + S + E + W total)
        n_c = lane_metrics.get("North", {}).get("vehicle_count", 0)
        s_c = lane_metrics.get("South", {}).get("vehicle_count", 0)
        e_c = lane_metrics.get("East", {}).get("vehicle_count", 0)
        w_c = lane_metrics.get("West", {}).get("vehicle_count", 0)
        i_c = lane_metrics.get("Intersection", {}).get("vehicle_count", 0)
        tot_c = n_c + s_c + e_c + w_c
        hud_txt = f"NORTH: {n_c}  |  SOUTH: {s_c}  |  EAST: {e_c}  |  WEST: {w_c}  |  TOTAL: {tot_c}  (CENTER: {i_c})"
        cv2.rectangle(annotated, (12, h - 32), (480, h - 8), (15, 23, 42), -1)
        cv2.rectangle(annotated, (12, h - 32), (480, h - 8), (45, 55, 72), 1)
        cv2.putText(annotated, hud_txt, (20, h - 15), 
                    cv2.FONT_HERSHEY_SIMPLEX, 0.38, (240, 240, 240), 1, cv2.LINE_AA)

        return annotated

    def generate_frames(self):
        """Yields smooth MJPEG stream chunks for the Flask /video_feed route."""
        while self.running:
            with self.lock:
                frame_bytes = self.latest_jpeg

            if frame_bytes is not None:
                yield (b"--frame\r\n"
                       b"Content-Type: image/jpeg\r\n\r\n" + frame_bytes + b"\r\n")
            time.sleep(0.038) # ~26 fps streaming output

    def get_detection_summary(self) -> Dict[str, Any]:
        with self.lock:
            return dict(self.latest_detection_summary)

    def get_latest_lane_metrics(self) -> Dict[str, Any]:
        with self.lock:
            return dict(self.cached_lane_metrics)

    def is_live(self) -> bool:
        with self.lock:
            return self.is_video_live
