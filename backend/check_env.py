import sys
import os

def check_environment():
    print("=" * 65)
    print("      STAGE 1: ENVIRONMENT & DEPENDENCY VERIFICATION       ")
    print("=" * 65)
    
    # 1. Python Version
    print(f"[+] Python Version: {sys.version.split()[0]}")
    if sys.version_info < (3, 8):
        print("  [-] WARNING: Python 3.8+ is strongly recommended.")
    else:
        print("  [OK] Python version OK.")

    # 2. OpenCV Check
    try:
        import cv2
        print(f"[+] OpenCV Version: {cv2.__version__}")
        print("  [OK] OpenCV installed successfully.")
    except ImportError as e:
        print(f"  [-] ERROR: OpenCV is missing. ({e})")

    # 3. PyTorch & Ultralytics Check
    try:
        import torch
        import ultralytics
        print(f"[+] PyTorch Version: {torch.__version__}")
        print(f"[+] Ultralytics YOLO Version: {ultralytics.__version__}")
        cuda_avail = torch.cuda.is_available()
        print(f"  [OK] PyTorch & YOLO installed. CUDA Available: {cuda_avail}")
    except ImportError as e:
        print(f"  [-] ERROR: PyTorch or Ultralytics missing. ({e})")

    # 4. SUMO & TraCI Check
    print("\n--- SUMO Traffic Simulator Check ---")
    sumo_home = os.environ.get("SUMO_HOME")
    if sumo_home:
        print(f"[+] SUMO_HOME environment variable found: {sumo_home}")
    else:
        print("  [-] WARNING: SUMO_HOME environment variable is NOT set.")
        print("      Follow the Stage 1 guide to set SUMO_HOME in Windows.")

    try:
        import traci
        import sumolib
        print(f"[+] TraCI Version: {traci.__version__}")
        print("  [OK] TraCI Python module loaded successfully.")
    except ImportError as e:
        print("  [-] TraCI not detected in current Python environment.")
        print("      Make sure SUMO tools are added to PYTHONPATH or pip installed.")

    # 5. Database Check
    try:
        import sqlite3
        print(f"\n[+] SQLite3 Version: {sqlite3.sqlite_version}")
        print("  [OK] SQLite database engine ready.")
    except ImportError as e:
        print(f"  [-] ERROR: SQLite3 module missing: {e}")

    # 6. Flask Check
    try:
        import flask
        import flask_cors
        print(f"\n[+] Flask Version: {flask.__version__}")
        print("  [OK] Web server engine ready.")
    except ImportError as e:
        print(f"  [-] Flask missing: {e}")

    print("=" * 65)
    print("Verification check finished. Check any missing items above.")
    print("=" * 65)

if __name__ == "__main__":
    check_environment()
