import cv2
import numpy as np
import logging
from typing import List, Dict, Any, Tuple
from backend.config import APPROACHES, DEFAULT_ROIS, TRAFFIC_SCORE_WEIGHTS

logger = logging.getLogger(__name__)

class LaneAnalyzer:
    """
    Analyzes physical 4-way approach polygons for North, South, East, and West roads,
    plus the central conflict Intersection polygon.
    Maps tracked vehicle centroids to specific approach roads and computes
    lane-wise density, queue length, waiting times, and traffic scores.
    """

    def __init__(self, roi_polygons: Dict[str, List[Tuple[int, int]]] = None):
        self.approaches = APPROACHES
        self.rois = roi_polygons if roi_polygons else dict(DEFAULT_ROIS)
        self.weights = TRAFFIC_SCORE_WEIGHTS
        
        # Track previous positions & waiting durations of tracked objects
        # object_id -> {'last_center': (cx, cy), 'waiting_time_sec': float, 'is_stationary': bool}
        self.vehicle_tracker_state = {}

    def set_roi(self, approach: str, polygon_points: List[Tuple[int, int]]):
        """Allows dynamic configuration of an approach's ROI polygon."""
        self.rois[approach] = polygon_points
        logger.info(f"Updated ROI polygon for approach: {approach}")

    def is_point_in_roi(self, point: Tuple[int, int], polygon: List[Tuple[int, int]]) -> bool:
        """Determines if a vehicle center point lies inside an approach ROI polygon."""
        poly_arr = np.array(polygon, dtype=np.int32)
        result = cv2.pointPolygonTest(poly_arr, (float(point[0]), float(point[1])), False)
        return result >= 0

    def analyze_frame_traffic(
        self, 
        tracked_vehicles: List[Dict[str, Any]], 
        dt_seconds: float = 1.0,
        max_lane_capacity: int = 15
    ) -> Dict[str, Any]:
        """
        Analyzes vehicle state across all 4 physical approaches and the central intersection.
        Vehicles in the central intersection are marked as 'Intersection' and excluded
        from approach queue/demand sums to prevent double counting.
        
        Returns:
            Dict containing lane-by-lane metrics:
            {
              'North': {...},
              'South': {...},
              'East': {...},
              'West': {...},
              'Intersection': {'vehicle_count': int, 'vehicles': [...]}
            }
        """
        lane_data = {}

        # Initialize structure for each 4-way approach
        for app in self.approaches:
            lane_data[app] = {
                "vehicle_count": 0,
                "vehicle_density": 0.0,
                "queue_length": 0,
                "waiting_time": 0.0,
                "traffic_flow": 0.0,
                "traffic_score": 0.0,
                "type_distribution": {"Bicycle": 0, "Car": 0, "Motorcycle": 0, "Bus": 0, "Truck": 0},
                "vehicles": []
            }

        # Central conflict intersection area
        lane_data["Intersection"] = {
            "vehicle_count": 0,
            "vehicles": []
        }

        active_ids_in_frame = set()

        for vehicle in tracked_vehicles:
            center = vehicle["center"]
            track_id = vehicle.get("track_id", None)
            c_name = vehicle.get("class_name", "Car")

            if track_id:
                active_ids_in_frame.add(track_id)

            # Determine centroid containment in calibrated physical polygons
            assigned_approach = None

            # 1. First check if inside the central intersection conflict box
            if "Intersection" in self.rois and self.is_point_in_roi(center, self.rois["Intersection"]):
                assigned_approach = "Intersection"
            else:
                # 2. Check the four physical approach roads
                for app in self.approaches:
                    if app in self.rois and self.is_point_in_roi(center, self.rois[app]):
                        assigned_approach = app
                        break

            # If vehicle is outside all calibrated road polygons, skip adding to approach queues
            if not assigned_approach:
                continue

            vehicle["approach"] = assigned_approach

            # If vehicle is inside central intersection, record it separately and do NOT add to approach queues
            if assigned_approach == "Intersection":
                lane_data["Intersection"]["vehicle_count"] += 1
                lane_data["Intersection"]["vehicles"].append(vehicle)
                continue

            # Update approach metrics for North, South, East, West
            data = lane_data[assigned_approach]
            data["vehicle_count"] += 1
            data["type_distribution"][c_name] = data["type_distribution"].get(c_name, 0) + 1

            # Queue & Waiting Time calculation
            is_stationary = False
            if track_id:
                if track_id in self.vehicle_tracker_state:
                    prev_center = self.vehicle_tracker_state[track_id]["last_center"]
                    dist_moved = np.linalg.norm(np.array(center) - np.array(prev_center))
                    
                    # If movement is < 4 pixels per frame update, consider vehicle stopped in queue
                    if dist_moved < 4.0:
                        is_stationary = True
                        self.vehicle_tracker_state[track_id]["waiting_time_sec"] += dt_seconds
                    else:
                        is_stationary = False
                        self.vehicle_tracker_state[track_id]["waiting_time_sec"] = max(
                            0.0, self.vehicle_tracker_state[track_id]["waiting_time_sec"] - dt_seconds
                        )
                else:
                    self.vehicle_tracker_state[track_id] = {
                        "last_center": center,
                        "waiting_time_sec": 0.0,
                        "is_stationary": False
                    }

                self.vehicle_tracker_state[track_id]["last_center"] = center
                self.vehicle_tracker_state[track_id]["is_stationary"] = is_stationary
                
                wait_t = self.vehicle_tracker_state[track_id]["waiting_time_sec"]
                if is_stationary:
                    data["queue_length"] += 1
                    data["waiting_time"] += wait_t

            vehicle["is_stationary"] = is_stationary
            data["vehicles"].append(vehicle)

        # Cleanup stale tracked object states
        stale_ids = set(self.vehicle_tracker_state.keys()) - active_ids_in_frame
        for sid in stale_ids:
            del self.vehicle_tracker_state[sid]

        # Normalize, compute Traffic Scores and Density Level for each approach
        for app in self.approaches:
            data = lane_data[app]
            count = data["vehicle_count"]
            
            # Meaningful, understandable density state
            if count >= 14:
                density_level = "CRITICAL"
            elif count >= 9:
                density_level = "HIGH"
            elif count >= 4:
                density_level = "MEDIUM"
            else:
                density_level = "LOW"
            data["density_level"] = density_level

            # Normalized metrics (0.0 to 1.0)
            norm_density = min(1.0, count / max(1, max_lane_capacity))
            norm_queue = min(1.0, data["queue_length"] / max(1, max_lane_capacity))
            norm_waiting = min(1.0, (data["waiting_time"] / max(1, count * 30.0))) if count > 0 else 0.0
            
            moving_count = count - data["queue_length"]
            data["traffic_flow"] = round(moving_count * (60.0 / max(1.0, dt_seconds)), 1)
            norm_flow = min(1.0, data["traffic_flow"] / 40.0)

            data["vehicle_density"] = round(norm_density, 3)

            # Composite Traffic Score (0.0 - 100.0)
            w = self.weights
            raw_score = (
                w["density"] * norm_density +
                w["queue"] * norm_queue +
                w["waiting"] * norm_waiting +
                w["flow"] * norm_flow
            ) * 100.0

            data["traffic_score"] = round(raw_score, 1)

        return lane_data

    def draw_roi_overlays(self, frame: np.ndarray, lane_data: Dict[str, Any]) -> np.ndarray:
        """Clean, subtle outlines for physical road approaches and central junction."""
        # Subtle approach boundary outlines
        approach_colors = {
            "North": (70, 70, 70),
            "South": (70, 70, 70),
            "West":  (70, 70, 70),
            "East":  (70, 70, 70),
            "Intersection": (90, 90, 90)
        }
        for name, poly in self.rois.items():
            pts = np.array(poly, dtype=np.int32).reshape((-1, 1, 2))
            cv2.polylines(frame, [pts], True, approach_colors.get(name, (60, 60, 60)), 1, cv2.LINE_AA)
        return frame
