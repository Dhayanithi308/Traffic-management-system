import os
from pathlib import Path

# Base Paths
BASE_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = BASE_DIR / "backend"
AI_DIR = BASE_DIR / "ai"
SUMO_DIR = BASE_DIR / "sumo"
VIDEO_DIR = BASE_DIR / "video"
DATABASE_DIR = BASE_DIR / "database"

# Ensure directories exist
DATABASE_DIR.mkdir(parents=True, exist_ok=True)
VIDEO_DIR.mkdir(parents=True, exist_ok=True)

# Database Configuration
DATABASE_PATH = str(DATABASE_DIR / "traffic.db")

# Input Video / Stream Settings
# Real 4-way intersection video is the DEFAULT source - WEBCAM IS NEVER USED
DEFAULT_VIDEO_PATH = str(VIDEO_DIR / "intersection.mp4")
_env_source = os.environ.get("VIDEO_SOURCE", DEFAULT_VIDEO_PATH)

# Only use webcam index if user explicitly specified a digit like "0" in VIDEO_SOURCE
if _env_source.isdigit():
    VIDEO_SOURCE = int(_env_source)
else:
    VIDEO_SOURCE = _env_source

# Continuous video looping configuration
VIDEO_LOOP = os.environ.get("VIDEO_LOOP", "true").lower() in ("true", "1", "yes")

# AI & YOLO Computer Vision Settings
YOLO_MODEL = "yolov8n.pt"  # Lightweight model fast enough for real-time inference
CONFIDENCE_THRESHOLD = 0.22
# COCO class IDs: 1: bicycle, 2: car, 3: motorcycle, 5: bus, 6: train/metrobus, 7: truck, 67: nadir vehicle roof
TARGET_VEHICLE_CLASSES = [1, 2, 3, 5, 6, 7, 67]
CLASS_NAMES = {
    1: "Bicycle",
    2: "Car",
    3: "Motorcycle",
    5: "Bus",
    6: "Bus",
    7: "Truck",
    67: "Car"
}

# Realistic Adaptive Traffic Signal Timing Limits (in seconds)
# Configured as per user specification: 30s min green, 120s max green
MIN_GREEN = int(os.environ.get("MIN_GREEN_TIME", 30))         # Minimum green phase duration (30s)
MAX_GREEN = int(os.environ.get("MAX_GREEN_TIME", 120))        # Maximum green phase duration (120s)
YELLOW_TIME = int(os.environ.get("YELLOW_TIME", 5))            # Yellow transition duration (5s)
ALL_RED_TIME = int(os.environ.get("ALL_RED_CLEARANCE", 2))     # All-red safety clearance buffer (2s)
SWITCH_THRESHOLD = float(os.environ.get("SWITCH_THRESHOLD", 1.5)) # Hysteresis switching ratio (1.5x)
SWITCH_RATIO = SWITCH_THRESHOLD                                # Alias for backward compatibility
SERVICE_TIME_PER_VEHICLE = float(os.environ.get("SERVICE_TIME_PER_VEHICLE", 2.5)) # Seconds per vehicle to clear queue
DEBOUNCE_COOLDOWN = 3                                          # Minimum cooldown before re-evaluating

# Traffic Score Algorithm Weights (Must sum to 1.0)
TRAFFIC_SCORE_WEIGHTS = {
    "density": 0.35,
    "queue": 0.35,
    "waiting": 0.20,
    "flow": 0.10
}

# Starvation Prevention & Fairness Weights
WAITING_TIME_WEIGHT = 0.20            # Extra score per second spent in RED state
STARVATION_THRESHOLD_SEC = float(os.environ.get("MAX_WAIT_TIME", 90.0))  # Force phase switch if approach has waited longer than 90s
MAX_WAIT_TIME = STARVATION_THRESHOLD_SEC

# 4-Way Approach Definitions
APPROACHES = ["North", "South", "East", "West"]

# Calibrated Real 4-Way Intersection Geometry (1280x720)
# Mexico City Eje 3 Sur & Av. Cuauhtemoc Real Intersection
DEFAULT_ROIS = {
    "North": [(530, 0), (790, 0), (790, 310), (530, 310)],
    "South": [(530, 480), (790, 480), (790, 720), (530, 720)],
    "West":  [(0, 290), (530, 290), (530, 580), (0, 580)],
    "East":  [(790, 290), (1280, 290), (1280, 540), (790, 540)],
    "Intersection": [(530, 310), (790, 310), (790, 480), (530, 480)]
}
APPROACH_POLYGONS = DEFAULT_ROIS

# SUMO Simulation Settings
SUMO_CONFIG_PATH = str(SUMO_DIR / "simulation.sumocfg")
SUMO_GUI = True         # Set to True to open SUMO visualizer UI during run
SUMO_STEP_LENGTH = 0.5  # Simulation time step in seconds (2 Hz high-precision simulation)

# Flask API Configuration
# 0.0.0.0 exposes the dashboard on all network interfaces.
FLASK_HOST = "0.0.0.0"
FLASK_PORT = 5000
DEBUG_MODE = False
