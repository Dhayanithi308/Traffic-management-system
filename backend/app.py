import os
import sys
import time
import threading
import logging
from pathlib import Path
from flask import Flask, jsonify, request, send_from_directory, Response
from flask_cors import CORS

# Add root directory to sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from backend.config import FLASK_HOST, FLASK_PORT, DEBUG_MODE
from backend.signal_controller import SignalControllerFSM
from backend.lane_analysis import LaneAnalyzer
from backend.sumo_adapter import SUMOTraCIAdapter
from backend.database_manager import DatabaseManager
from backend.camera_service import CameraStreamManager

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize Flask App
dashboard_folder = str(BASE_DIR / "dashboard")
app = Flask(__name__, static_folder=dashboard_folder, template_folder=dashboard_folder)
CORS(app)

# Global Application State
class SystemState:
    def __init__(self):
        self.mode = "AI_ADAPTIVE" # 'FIXED_TIME' or 'AI_ADAPTIVE'
        self.is_running = True
        self.fsm = SignalControllerFSM()
        self.lane_analyzer = LaneAnalyzer()
        self.sumo_adapter = SUMOTraCIAdapter()
        self.db = DatabaseManager()
        self.camera_manager = CameraStreamManager()
        self.latest_lane_data = {}
        self.latest_signal_data = {}
        self.fixed_phase_timer = 0.0
        self.fixed_current_phase = "NS_GREEN"
        self.lock = threading.Lock()

state = SystemState()

def background_simulation_loop():
    """Background thread running continuous simulation and adaptive control step."""
    logger.info("Starting background traffic simulation loop...")
    state.sumo_adapter.start_simulation()
    
    last_time = time.time()
    last_db_log_time = 0.0
    
    while state.is_running:
        current_time = time.time()
        dt = current_time - last_time
        last_time = current_time
        if dt <= 0:
            dt = 1.0

        # 1. Closed-Loop Traffic Demand Fusion:
        # SUMO provides physical ground-truth queue lengths, waiting times, and halting counts from TraCI.
        # YOLO provides computer vision perception vehicle counts from the CCTV video stream.
        sumo_metrics = state.sumo_adapter.get_lane_metrics()
        is_video_active = state.camera_manager.is_live()
        yolo_metrics = state.camera_manager.get_latest_lane_metrics() if is_video_active else {}

        traffic_demand = {}
        for app in ["North", "South", "East", "West"]:
            s_app = sumo_metrics.get(app, {})
            y_app = yolo_metrics.get(app, {})
            
            s_count = s_app.get("vehicle_count", 0)
            y_count = y_app.get("vehicle_count", 0)
            comb_count = max(s_count, y_count)

            s_queue = s_app.get("queue_length", 0)
            s_wait = s_app.get("waiting_time", 0.0)
            s_speed = s_app.get("mean_speed", 0.0)

            # Traffic demand score incorporates vehicle count, physical queue, and waiting time
            traffic_score = round(comb_count * 1.0 + s_queue * 1.5 + min(40.0, s_wait * 0.15), 1)
            
            if s_queue >= 8 or comb_count >= 12:
                density_lvl = "CRITICAL"
            elif s_queue >= 4 or comb_count >= 7:
                density_lvl = "HIGH"
            elif s_queue >= 2 or comb_count >= 3:
                density_lvl = "MEDIUM"
            else:
                density_lvl = "LOW"

            traffic_demand[app] = {
                "vehicle_count": comb_count,
                "sumo_count": s_count,
                "yolo_count": y_count,
                "queue_length": s_queue,
                "waiting_time": s_wait,
                "mean_speed": s_speed,
                "traffic_score": traffic_score,
                "density_level": density_lvl,
                "classes": s_app.get("type_distribution", {"Car": comb_count})
            }

        traffic_demand["Intersection"] = {
            "vehicle_count": yolo_metrics.get("Intersection", {}).get("vehicle_count", 0)
        }

        with state.lock:
            state.latest_lane_data = traffic_demand

            # 2. Process active Mode (Fixed vs AI Adaptive)
            if state.mode == "AI_ADAPTIVE":
                sig_res = state.fsm.update_phase(traffic_demand, dt=dt)
                state.sumo_adapter.set_signal_state(sig_res["current_state"])
                state.camera_manager.set_signal_state(sig_res["current_state"])
                state.latest_signal_data = sig_res
            else: # FIXED_TIME MODE (30s NS Green -> 5s Yellow -> 2s All Red -> 30s EW Green -> 5s Yellow -> 2s All Red)
                state.fixed_phase_timer += dt
                curr = state.fixed_current_phase
                rem = 30.0 - state.fixed_phase_timer

                if curr == "NS_GREEN" and state.fixed_phase_timer >= 30.0:
                    state.fixed_current_phase = "NS_YELLOW"
                    state.fixed_phase_timer = 0.0
                elif curr == "NS_YELLOW" and state.fixed_phase_timer >= 5.0:
                    state.fixed_current_phase = "ALL_RED_1"
                    state.fixed_phase_timer = 0.0
                elif curr == "ALL_RED_1" and state.fixed_phase_timer >= 2.0:
                    state.fixed_current_phase = "EW_GREEN"
                    state.fixed_phase_timer = 0.0
                elif curr == "EW_GREEN" and state.fixed_phase_timer >= 30.0:
                    state.fixed_current_phase = "EW_YELLOW"
                    state.fixed_phase_timer = 0.0
                elif curr == "EW_YELLOW" and state.fixed_phase_timer >= 5.0:
                    state.fixed_current_phase = "ALL_RED_2"
                    state.fixed_phase_timer = 0.0
                elif curr == "ALL_RED_2" and state.fixed_phase_timer >= 2.0:
                    state.fixed_current_phase = "NS_GREEN"
                    state.fixed_phase_timer = 0.0

                state.sumo_adapter.set_signal_state(state.fixed_current_phase)
                state.camera_manager.set_signal_state(state.fixed_current_phase)
                
                # Format fixed mode signal colors
                active_g = ["North", "South"] if "NS" in state.fixed_current_phase else (["East", "West"] if "EW" in state.fixed_current_phase else [])
                colors = {"North": "RED", "South": "RED", "East": "RED", "West": "RED"}
                for g in active_g:
                    colors[g] = "GREEN" if "GREEN" in state.fixed_current_phase else "YELLOW"

                active_d = "NORTH-SOUTH" if "NS_GREEN" in state.fixed_current_phase else ("EAST-WEST" if "EW_GREEN" in state.fixed_current_phase else "CLEARANCE")
                state.latest_signal_data = {
                    "current_state": state.fixed_current_phase,
                    "active_direction": active_d,
                    "decision_reason": f"Fixed-Time Cycle ({round(state.fixed_phase_timer, 1)}s elapsed)",
                    "time_in_phase": round(state.fixed_phase_timer, 1),
                    "remaining_time": round(max(0.0, rem), 1),
                    "active_green_approaches": active_g,
                    "signals": colors,
                    "ns_score": 0.0,
                    "ew_score": 0.0
                }

            # 3. Log snapshot to Database (throttled to every 5.0s) & Step SUMO via TraCI
            if current_time - last_db_log_time >= 5.0:
                state.db.log_traffic_metrics(traffic_demand, state.latest_signal_data.get("current_state", "NS_GREEN"))
                last_db_log_time = current_time

            state.sumo_adapter.step()

        time.sleep(0.5)

# Start background thread on app initialization
sim_thread = threading.Thread(target=background_simulation_loop, daemon=True)
sim_thread.start()

# --- API ROUTES ---

@app.route("/")
def serve_dashboard():
    """Serves the main HTML dashboard."""
    return send_from_directory(dashboard_folder, "index.html")

@app.route("/<path:filename>")
def serve_static(filename):
    return send_from_directory(dashboard_folder, filename)

@app.route("/video_feed")
def video_feed():
    """MJPEG Live Streaming Endpoint for Browser display."""
    return Response(
        state.camera_manager.generate_frames(),
        mimetype="multipart/x-mixed-replace; boundary=frame"
    )

@app.route("/api/status", methods=["GET"])
def get_status():
    is_live = state.camera_manager.is_live()
    summary = state.camera_manager.get_detection_summary()
    return jsonify({
        "status": "RUNNING",
        "mode": state.mode,
        "is_simulating": state.is_running,
        "video_status": "ACTIVE" if is_live else "OFFLINE",
        "video_source_label": f"VIDEO SOURCE: {summary.get('source_type', 'TRAFFIC_VIDEO')} ({summary.get('source_name', 'intersection.mp4')})",
        "pipeline_label": "REAL-TIME AI VIDEO ANALYSIS",
        "yolo_status": "ACTIVE" if summary.get("model_loaded") else "STANDBY",
        "tracking_status": "ACTIVE",
        "density_status": "ACTIVE",
        "controller_status": "ACTIVE",
        "traci_status": "CONNECTED",
        "sumo_status": "RUNNING",
        "timestamp": time.time()
    })

@app.route("/api/detection", methods=["GET"])
def get_detection():
    """Returns real-time vehicle detection & tracking metrics from video."""
    summary = state.camera_manager.get_detection_summary()
    return jsonify(summary)

@app.route("/api/traffic", methods=["GET"])
def get_traffic():
    with state.lock:
        is_live = state.camera_manager.is_live()
        summary = state.camera_manager.get_detection_summary()
        lane_data = state.latest_lane_data
        src_str = "REAL-TIME AI VIDEO ANALYSIS + SUMO TraCI CLOSED-LOOP"

        approaches = ["North", "South", "East", "West"]
        total_veh = sum(lane_data.get(app, {}).get("vehicle_count", 0) for app in approaches)
        inter_veh = lane_data.get("Intersection", {}).get("vehicle_count", 0)
        
        # Calculate overall intersection congestion level
        avg_score = (sum(lane_data.get(app, {}).get("traffic_score", 0.0) for app in approaches) / 4.0) if lane_data else 0.0
        traffic_level = "HIGH" if avg_score > 60.0 else ("MEDIUM" if avg_score > 30.0 else "LOW")
        
        active_vehicles = state.sumo_adapter.get_active_vehicles()

        return jsonify({
            "source": src_str,
            "video_status": "ACTIVE" if is_live else "OFFLINE",
            "video_source": summary.get("source_name", "intersection.mp4"),
            "approaches": lane_data,
            "total_vehicles": total_veh,
            "intersection_vehicles": inter_veh,
            "average_score": round(avg_score, 1),
            "traffic_level": traffic_level,
            "sumo_vehicles": active_vehicles,
            "sumo_vehicle_count": len(active_vehicles),
            "yolo_detection": summary
        })

@app.route("/api/sumo_vehicles", methods=["GET"])
def get_sumo_vehicles():
    """Endpoint streaming physical SUMO vehicle coordinates and kinematics from TraCI."""
    vehicles = state.sumo_adapter.get_active_vehicles()
    with state.lock:
        sig = dict(state.latest_signal_data)
        lanes = dict(state.latest_lane_data)
    return jsonify({
        "vehicles": vehicles,
        "count": len(vehicles),
        "signal_state": sig.get("current_state", "NS_GREEN"),
        "approaches": lanes
    })

@app.route("/api/signals", methods=["GET"])
def get_signals():
    with state.lock:
        return jsonify(state.latest_signal_data)

@app.route("/api/simulation/mode", methods=["POST"])
def set_mode():
    data = request.get_json() or {}
    new_mode = data.get("mode", "AI_ADAPTIVE")
    if new_mode in ["FIXED_TIME", "AI_ADAPTIVE"]:
        with state.lock:
            state.mode = new_mode
            logger.info(f"Switched control mode to: {new_mode}")
        return jsonify({"success": True, "mode": state.mode})
    return jsonify({"success": False, "error": "Invalid mode"}), 400

@app.route("/api/history", methods=["GET"])
def get_history():
    records = state.db.get_recent_history(limit=30)
    return jsonify({"history": records})

if __name__ == "__main__":
    app.run(host=FLASK_HOST, port=FLASK_PORT, debug=DEBUG_MODE, use_reloader=False, threaded=True)
