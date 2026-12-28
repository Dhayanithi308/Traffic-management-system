import os
import sys
import time
import logging
import random
from pathlib import Path
from typing import Dict, Any, List
from backend.config import SUMO_CONFIG_PATH, SUMO_GUI, SUMO_STEP_LENGTH

logger = logging.getLogger(__name__)

# Verify SUMO_HOME
SUMO_HOME = os.environ.get("SUMO_HOME")
if SUMO_HOME:
    tools_path = os.path.join(SUMO_HOME, "tools")
    if tools_path not in sys.path:
        sys.path.append(tools_path)

try:
    import traci
    import sumolib
    TRACI_AVAILABLE = True
except ImportError:
    TRACI_AVAILABLE = False
    logger.warning("TraCI module not found. SUMO Adapter will run in Virtual Simulation Mode.")


class SUMOTraCIAdapter:
    """
    Interface between Python Adaptive Signal Controller and SUMO Microscopic Traffic Simulator.
    Controls traffic light TL0, advances physical vehicle movements, reads microscopic approach
    metrics (queues, waiting times, speeds), and streams real-time vehicle positions to the dashboard.
    """

    def __init__(self, config_path: str = SUMO_CONFIG_PATH, gui: bool = SUMO_GUI):
        self.config_path = config_path
        self.gui = gui
        self.is_connected = False
        self.tl_id = "TL0"
        self.use_mock = not TRACI_AVAILABLE
        self.current_phase_idx = 0
        self.current_signal_state = "NS_GREEN"
        
        # Real-time state cache
        self.cached_metrics: Dict[str, Any] = {}
        self.cached_vehicles: List[Dict[str, Any]] = []
        self.step_count = 0

        # Virtual fallback state (physical coordinate physics simulation)
        self._init_virtual_simulation()

    def _init_virtual_simulation(self):
        """Initializes realistic virtual vehicles in 500x500 meter space if TraCI is offline."""
        self.virtual_vehicles = []
        # Spawn initial vehicles distributed across 4 approaches
        v_types = ["car", "bus", "truck", "motorcycle"]
        for i in range(16):
            app = ["North", "South", "East", "West"][i % 4]
            dist = 30.0 + (i // 4) * 40.0
            if app == "North":
                pos = [251.6, 250.0 + dist]
                edge = "N2C"
                angle = 180.0
            elif app == "South":
                pos = [248.4, 250.0 - dist]
                edge = "S2C"
                angle = 0.0
            elif app == "East":
                pos = [250.0 + dist, 248.4]
                edge = "E2C"
                angle = 270.0
            else: # West
                pos = [250.0 - dist, 251.6]
                edge = "W2C"
                angle = 90.0

            self.virtual_vehicles.append({
                "id": f"v_{app.lower()}_{i}",
                "x": pos[0],
                "y": pos[1],
                "speed": 10.0,
                "angle": angle,
                "type": v_types[i % len(v_types)],
                "edge": edge,
                "waiting": 0.0,
                "is_stopped": False
            })

    def start_simulation(self) -> bool:
        """Starts SUMO instance and opens TraCI connection."""
        if not TRACI_AVAILABLE or not os.path.exists(self.config_path):
            logger.warning("SUMO config or TraCI unavailable. Running in Virtual SUMO Mode.")
            self.use_mock = True
            self.is_connected = True
            return True

        sumo_binary = "sumo-gui" if self.gui else "sumo"
        sumo_cmd = [sumo_binary, "-c", self.config_path, "--step-length", str(SUMO_STEP_LENGTH)]
        if self.gui:
            sumo_cmd.append("--start")

        try:
            logger.info(f"Starting SUMO simulation via TraCI: {sumo_cmd}")
            traci.start(sumo_cmd)
            self.is_connected = True
            self.use_mock = False
            logger.info("TraCI connection established successfully.")
            return True
        except Exception as e:
            logger.error(f"Failed to start SUMO via TraCI: {e}")
            logger.warning("Switching to Virtual SUMO Simulation Mode.")
            self.use_mock = True
            self.is_connected = True
            return True

    def get_lane_metrics(self) -> Dict[str, Any]:
        """
        Reads microscopic approach metrics from SUMO via TraCI:
        - vehicle_count: Total vehicles on the incoming road
        - queue_length: Halting vehicles stopped at red (speed < 0.1 m/s)
        - waiting_time: Cumulative seconds stopped
        - mean_speed: Average approach speed in m/s
        - traffic_score: Demand score combining count, queue, and wait time
        """
        if self.use_mock or not self.is_connected:
            return self._get_virtual_metrics()

        try:
            edge_map = {
                "North": "N2C",
                "South": "S2C",
                "East":  "E2C",
                "West":  "W2C"
            }

            metrics = {}
            for app, edge in edge_map.items():
                v_count = traci.edge.getLastStepVehicleNumber(edge)
                halting = traci.edge.getLastStepHaltingNumber(edge) # Real queue length
                wait_t = traci.edge.getWaitingTime(edge)
                mean_spd = traci.edge.getLastStepMeanSpeed(edge)

                # Class breakdown
                class_counts = {"Car": 0, "Motorcycle": 0, "Bus": 0, "Truck": 0}
                for vid in traci.edge.getLastStepVehicleIDs(edge):
                    try:
                        vtype = traci.vehicle.getTypeID(vid).capitalize()
                        if vtype in class_counts:
                            class_counts[vtype] += 1
                        else:
                            class_counts["Car"] += 1
                    except Exception:
                        pass

                if sum(class_counts.values()) == 0 and v_count > 0:
                    class_counts["Car"] = v_count

                # Demand density level
                if halting >= 10 or v_count >= 14:
                    density_level = "CRITICAL"
                elif halting >= 6 or v_count >= 9:
                    density_level = "HIGH"
                elif halting >= 2 or v_count >= 4:
                    density_level = "MEDIUM"
                else:
                    density_level = "LOW"

                # Composite score for AI controller
                score = round(v_count * 1.0 + halting * 1.5 + min(40.0, wait_t * 0.15), 1)

                metrics[app] = {
                    "vehicle_count": v_count,
                    "queue_length": halting,
                    "waiting_time": round(wait_t, 1),
                    "mean_speed": round(mean_spd, 1),
                    "density_level": density_level,
                    "traffic_score": score,
                    "type_distribution": class_counts
                }

            self.cached_metrics = metrics
            return metrics

        except Exception as e:
            logger.error(f"Error reading TraCI metrics: {e}")
            return self._get_virtual_metrics()

    def get_active_vehicles(self) -> List[Dict[str, Any]]:
        """
        Extracts real-time position, speed, angle, and type for all active SUMO vehicles.
        Streamed directly to the dashboard frontend so vehicles visibly move on GREEN
        and queue/stop on RED.
        """
        if self.use_mock or not self.is_connected:
            return self._get_virtual_vehicles()

        try:
            vehicles = []
            for vid in traci.vehicle.getIDList():
                pos = traci.vehicle.getPosition(vid) # [x, y] in SUMO net (0-500m)
                speed = traci.vehicle.getSpeed(vid)  # m/s
                angle = traci.vehicle.getAngle(vid)  # degrees
                vtype = traci.vehicle.getTypeID(vid) # 'car', 'bus', 'truck', 'motorcycle'
                road = traci.vehicle.getRoadID(vid)  # 'N2C', 'C2S', etc.
                wait = traci.vehicle.getWaitingTime(vid)

                vehicles.append({
                    "id": vid,
                    "x": round(pos[0], 1),
                    "y": round(pos[1], 1),
                    "speed": round(speed, 2),
                    "angle": round(angle, 1),
                    "type": vtype.lower(),
                    "road": road,
                    "waiting": round(wait, 1),
                    "is_stopped": bool(speed < 0.3)
                })

            self.cached_vehicles = vehicles
            return vehicles
        except Exception as e:
            logger.error(f"Error fetching active vehicles from TraCI: {e}")
            return self._get_virtual_vehicles()

    def set_signal_state(self, signal_state: str):
        """
        Applies traffic light command to SUMO junction TL0 via TraCI.
        Phase 0: NS_GREEN
        Phase 1: NS_YELLOW
        Phase 2: ALL_RED_1
        Phase 3: EW_GREEN
        Phase 4: EW_YELLOW
        Phase 5: ALL_RED_2
        """
        self.current_signal_state = signal_state
        phase_map = {
            "NS_GREEN": 0,
            "NS_YELLOW": 1,
            "ALL_RED_1": 2,
            "EW_GREEN": 3,
            "EW_YELLOW": 4,
            "ALL_RED_2": 5
        }
        self.current_phase_idx = phase_map.get(signal_state, 0)

        if not self.use_mock and self.is_connected:
            try:
                traci.trafficlight.setPhase(self.tl_id, self.current_phase_idx)
            except Exception as e:
                logger.error(f"Error setting TraCI signal phase: {e}")

    def step(self):
        """Advances microscopic simulation by 1 step (1 second)."""
        self.step_count += 1
        if not self.use_mock and self.is_connected:
            try:
                traci.simulationStep()
            except Exception as e:
                logger.error(f"TraCI simulation step error: {e}")
        else:
            self._step_virtual()

    def close(self):
        """Safely terminates TraCI connection."""
        if not self.use_mock and self.is_connected:
            try:
                traci.close()
                logger.info("TraCI simulation closed safely.")
            except Exception as e:
                logger.error(f"Error closing TraCI: {e}")
        self.is_connected = False

    # ==============================================================
    # REALISTIC FALLBACK SIMULATION ENGINE (If TraCI is not running)
    # ==============================================================

    def _step_virtual(self):
        """Simulates physical car-following, red-light stopping, and green clearing."""
        cx, cy = 250.0, 250.0
        stop_dist = 12.0
        ns_green = "NS_GREEN" in self.current_signal_state
        ew_green = "EW_GREEN" in self.current_signal_state
        is_yellow = "YELLOW" in self.current_signal_state

        for v in self.virtual_vehicles:
            edge = v["edge"]
            # North vehicles (moving South: y decreases towards 250)
            if edge == "N2C":
                dist_to_stop = v["y"] - (cy + stop_dist)
                if dist_to_stop > 0 and (dist_to_stop < 5.0 and not ns_green):
                    v["speed"] = 0.0
                    v["waiting"] += 1.0
                    v["is_stopped"] = True
                elif ns_green or v["y"] <= (cy + stop_dist):
                    v["speed"] = min(13.8, v["speed"] + 2.0)
                    v["y"] -= v["speed"]
                    v["is_stopped"] = False
                    if v["y"] < 0:
                        v["y"] = 500.0
                        v["waiting"] = 0.0
                else: # Stopped at red light
                    v["speed"] = 0.0
                    v["waiting"] += 1.0
                    v["is_stopped"] = True

            # South vehicles (moving North: y increases towards 250)
            elif edge == "S2C":
                dist_to_stop = (cy - stop_dist) - v["y"]
                if dist_to_stop > 0 and (dist_to_stop < 5.0 and not ns_green):
                    v["speed"] = 0.0
                    v["waiting"] += 1.0
                    v["is_stopped"] = True
                elif ns_green or v["y"] >= (cy - stop_dist):
                    v["speed"] = min(13.8, v["speed"] + 2.0)
                    v["y"] += v["speed"]
                    v["is_stopped"] = False
                    if v["y"] > 500:
                        v["y"] = 0.0
                        v["waiting"] = 0.0
                else:
                    v["speed"] = 0.0
                    v["waiting"] += 1.0
                    v["is_stopped"] = True

            # East vehicles (moving West: x decreases towards 250)
            elif edge == "E2C":
                dist_to_stop = v["x"] - (cx + stop_dist)
                if dist_to_stop > 0 and (dist_to_stop < 5.0 and not ew_green):
                    v["speed"] = 0.0
                    v["waiting"] += 1.0
                    v["is_stopped"] = True
                elif ew_green or v["x"] <= (cx + stop_dist):
                    v["speed"] = min(13.8, v["speed"] + 2.0)
                    v["x"] -= v["speed"]
                    v["is_stopped"] = False
                    if v["x"] < 0:
                        v["x"] = 500.0
                        v["waiting"] = 0.0
                else:
                    v["speed"] = 0.0
                    v["waiting"] += 1.0
                    v["is_stopped"] = True

            # West vehicles (moving East: x increases towards 250)
            elif edge == "W2C":
                dist_to_stop = (cx - stop_dist) - v["x"]
                if dist_to_stop > 0 and (dist_to_stop < 5.0 and not ew_green):
                    v["speed"] = 0.0
                    v["waiting"] += 1.0
                    v["is_stopped"] = True
                elif ew_green or v["x"] >= (cx - stop_dist):
                    v["speed"] = min(13.8, v["speed"] + 2.0)
                    v["x"] += v["speed"]
                    v["is_stopped"] = False
                    if v["x"] > 500:
                        v["x"] = 0.0
                        v["waiting"] = 0.0
                else:
                    v["speed"] = 0.0
                    v["waiting"] += 1.0
                    v["is_stopped"] = True

    def _get_virtual_vehicles(self) -> List[Dict[str, Any]]:
        return list(self.virtual_vehicles)

    def _get_virtual_metrics(self) -> Dict[str, Any]:
        metrics = {}
        for app, edge in [("North", "N2C"), ("South", "S2C"), ("East", "E2C"), ("West", "W2C")]:
            app_vehs = [v for v in self.virtual_vehicles if v["edge"] == edge]
            v_count = len(app_vehs)
            halting = sum(1 for v in app_vehs if v["is_stopped"])
            total_wait = sum(v["waiting"] for v in app_vehs)

            if halting >= 8 or v_count >= 12:
                dens = "CRITICAL"
            elif halting >= 5 or v_count >= 8:
                dens = "HIGH"
            elif halting >= 2 or v_count >= 4:
                dens = "MEDIUM"
            else:
                dens = "LOW"

            score = round(v_count * 1.0 + halting * 1.5 + min(40.0, total_wait * 0.15), 1)

            metrics[app] = {
                "vehicle_count": v_count,
                "queue_length": halting,
                "waiting_time": round(total_wait, 1),
                "mean_speed": round(sum(v["speed"] for v in app_vehs) / max(1, v_count), 1),
                "density_level": dens,
                "traffic_score": score,
                "type_distribution": {"Car": max(1, v_count - 1), "Truck": 1 if v_count > 2 else 0}
            }

        return metrics
