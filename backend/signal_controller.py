import time
import logging
from typing import Dict, Any, Tuple
from backend.config import (
    MIN_GREEN, MAX_GREEN, YELLOW_TIME, ALL_RED_TIME, 
    SWITCH_THRESHOLD, SERVICE_TIME_PER_VEHICLE, WAITING_TIME_WEIGHT, 
    STARVATION_THRESHOLD_SEC, MAX_WAIT_TIME
)

logger = logging.getLogger(__name__)

# State Constants
STATE_NS_GREEN = "NS_GREEN"
STATE_NS_YELLOW = "NS_YELLOW"
STATE_ALL_RED_1 = "ALL_RED_1"
STATE_EW_GREEN = "EW_GREEN"
STATE_EW_YELLOW = "EW_YELLOW"
STATE_ALL_RED_2 = "ALL_RED_2"

class SignalControllerFSM:
    """
    Finite State Machine (FSM) for Closed-Loop Adaptive Traffic Signal Control.
    Enforces dynamic demand-responsive green times:
      ESTIMATED_GREEN = clamp(MIN_GREEN, MIN_GREEN + (QUEUE_ACTIVE * SERVICE_TIME_PER_VEHICLE), MAX_GREEN)
    Uses hysteresis ratio (1.5x), yellow transitions (5s), all-red clearance (2s),
    and anti-starvation waiting-time priority.
    """

    def __init__(self):
        self.current_state = STATE_NS_GREEN
        self.phase_start_time = time.time()
        self.time_in_phase = 0.0
        
        # Timing boundaries
        self.min_green = MIN_GREEN
        self.max_green = MAX_GREEN
        self.yellow_time = YELLOW_TIME
        self.all_red_time = ALL_RED_TIME
        self.switch_ratio = SWITCH_THRESHOLD
        self.service_time_per_vehicle = SERVICE_TIME_PER_VEHICLE
        self.max_wait_time = MAX_WAIT_TIME

        # Dynamic calculated green duration for currently active green phase
        self.current_target_green = float(self.min_green)
        
        # Track cumulative seconds spent in RED for starvation prevention
        self.red_waiting_accumulators = {
            "North": 0.0,
            "South": 0.0,
            "East": 0.0,
            "West": 0.0
        }
        
        # Recent AI Actions history (Req 23)
        self.recent_actions = [
            {
                "time": time.strftime("%H:%M:%S"),
                "phase": "NS GREEN",
                "reason": "System initialized. Enforcing initial North-South priority."
            }
        ]
        self.current_event = "Traffic analysis active • Monitoring 4 approaches"

    def update_phase(self, lane_data: Dict[str, Any], dt: float = 1.0) -> Dict[str, Any]:
        """
        Advances the signal controller FSM step by step using live SUMO/TraCI metrics.
        Calculates queue-based green time and determines safe adaptive phase transitions.
        """
        self.time_in_phase += dt

        # Update RED waiting accumulators for approaches currently facing RED
        active_greens = self.get_active_green_approaches()
        for app in ["North", "South", "East", "West"]:
            if app not in active_greens:
                self.red_waiting_accumulators[app] += dt
            else:
                self.red_waiting_accumulators[app] = 0.0

        # Extract approach metrics
        n_data = lane_data.get("North", {})
        s_data = lane_data.get("South", {})
        e_data = lane_data.get("East", {})
        w_data = lane_data.get("West", {})

        n_count = n_data.get("vehicle_count", 0)
        s_count = s_data.get("vehicle_count", 0)
        e_count = e_data.get("vehicle_count", 0)
        w_count = w_data.get("vehicle_count", 0)

        n_queue = n_data.get("queue_length", 0)
        s_queue = s_data.get("queue_length", 0)
        e_queue = e_data.get("queue_length", 0)
        w_queue = w_data.get("queue_length", 0)

        n_wait = n_data.get("waiting_time", 0.0)
        s_wait = s_data.get("waiting_time", 0.0)
        e_wait = e_data.get("waiting_time", 0.0)
        w_wait = w_data.get("waiting_time", 0.0)

        ns_vehicles = n_count + s_count
        ew_vehicles = e_count + w_count

        ns_queue = n_queue + s_queue
        ew_queue = e_queue + w_queue

        ns_wait_tot = n_wait + s_wait
        ew_wait_tot = e_wait + w_wait

        # Dynamic Green Time Calculation based on Active Approach Queue
        # ESTIMATED_GREEN = clamp(MIN_GREEN, MIN_GREEN + (QUEUE_ACTIVE * SERVICE_TIME_PER_VEHICLE), MAX_GREEN)
        if self.current_state in (STATE_NS_GREEN, STATE_EW_GREEN):
            active_queue = ns_queue if self.current_state == STATE_NS_GREEN else ew_queue
            if not getattr(self, "target_green_locked", False) or self.time_in_phase < 2.0:
                est_green = self.min_green + int(active_queue * self.service_time_per_vehicle)
                self.current_target_green = max(float(self.min_green), min(float(self.max_green), float(est_green)))
                self.target_green_locked = True
            else:
                # If fresh queue arrives exceeding target green, extend it (up to max_green)
                potential_green = self.time_in_phase + (active_queue * self.service_time_per_vehicle)
                if potential_green > self.current_target_green:
                    self.current_target_green = min(float(self.max_green), max(self.current_target_green, potential_green))

        # Composite Traffic Demand Score:
        # Score = Vehicle Count + (Queue Length * 1.5) + (Accumulated RED Waiting Time * 0.20)
        ns_score = (
            ns_vehicles * 1.0 +
            ns_queue * 1.5 +
            (self.red_waiting_accumulators["North"] + self.red_waiting_accumulators["South"]) * WAITING_TIME_WEIGHT +
            min(40.0, ns_wait_tot * 0.1)
        )
        
        ew_score = (
            ew_vehicles * 1.0 +
            ew_queue * 1.5 +
            (self.red_waiting_accumulators["East"] + self.red_waiting_accumulators["West"]) * WAITING_TIME_WEIGHT +
            min(40.0, ew_wait_tot * 0.1)
        )

        # Starvation trigger (> max_wait_time spent waiting on RED)
        ns_starved = (self.red_waiting_accumulators["North"] >= self.max_wait_time or 
                      self.red_waiting_accumulators["South"] >= self.max_wait_time)
        ew_starved = (self.red_waiting_accumulators["East"] >= self.max_wait_time or 
                      self.red_waiting_accumulators["West"] >= self.max_wait_time)

        # State Transition Logic with Adaptive Green Time & Hysteresis
        if self.current_state == STATE_NS_GREEN:
            # Can only transition after MIN_GREEN has elapsed
            if self.time_in_phase >= self.min_green:
                # Reason 1: MAX_GREEN safety ceiling reached
                if self.time_in_phase >= self.max_green:
                    self._transition_to(STATE_NS_YELLOW, f"Max green duration ({self.max_green}s) reached. Switching to East-West.")
                # Reason 2: Starvation threshold exceeded for opposing East-West traffic
                elif ew_starved:
                    logger.info("East-West starvation threshold reached. Forcing phase change.")
                    self._transition_to(STATE_NS_YELLOW, f"East-West waiting time exceeded threshold ({int(self.max_wait_time)}s). Priority switch.")
                # Reason 3: Target green completed AND opposing EW demand is significantly higher (1.5x threshold)
                elif self.time_in_phase >= self.current_target_green and (ew_score >= ns_score * self.switch_ratio):
                    ratio = round(ew_score / max(1.0, ns_score), 1)
                    self._transition_to(STATE_NS_YELLOW, f"East-West queue increased significantly ({ratio}x threshold). Switching to EW.")
                # Reason 4: NS queue completely discharged (Q=0) and EW has waiting vehicles
                elif ns_queue == 0 and ew_queue >= 2 and self.time_in_phase >= self.min_green:
                    self._transition_to(STATE_NS_YELLOW, "North-South queue cleared. Switching priority to East-West.")

        elif self.current_state == STATE_NS_YELLOW:
            if self.time_in_phase >= self.yellow_time:
                self._transition_to(STATE_ALL_RED_1, "Yellow interval completed. Holding all-red clearance.")

        elif self.current_state == STATE_ALL_RED_1:
            if self.time_in_phase >= self.all_red_time:
                self._transition_to(STATE_EW_GREEN, "Clearance complete. East-West green active.")

        elif self.current_state == STATE_EW_GREEN:
            # Can only transition after MIN_GREEN has elapsed
            if self.time_in_phase >= self.min_green:
                # Reason 1: MAX_GREEN safety ceiling reached
                if self.time_in_phase >= self.max_green:
                    self._transition_to(STATE_EW_YELLOW, f"Max green duration ({self.max_green}s) reached. Switching to North-South.")
                # Reason 2: Starvation threshold exceeded for opposing North-South traffic
                elif ns_starved:
                    logger.info("North-South starvation threshold reached. Forcing phase change.")
                    self._transition_to(STATE_EW_YELLOW, f"North-South waiting time exceeded threshold ({int(self.max_wait_time)}s). Priority switch.")
                # Reason 3: Target green completed AND opposing NS demand is significantly higher (1.5x threshold)
                elif self.time_in_phase >= self.current_target_green and (ns_score >= ew_score * self.switch_ratio):
                    ratio = round(ns_score / max(1.0, ew_score), 1)
                    self._transition_to(STATE_EW_YELLOW, f"North-South queue increased significantly ({ratio}x threshold). Switching to NS.")
                # Reason 4: EW queue completely discharged (Q=0) and NS has waiting vehicles
                elif ew_queue == 0 and ns_queue >= 2 and self.time_in_phase >= self.min_green:
                    self._transition_to(STATE_EW_YELLOW, "East-West queue cleared. Switching priority to North-South.")

        elif self.current_state == STATE_EW_YELLOW:
            if self.time_in_phase >= self.yellow_time:
                self._transition_to(STATE_ALL_RED_2, "Yellow interval completed. Holding all-red clearance.")

        elif self.current_state == STATE_ALL_RED_2:
            if self.time_in_phase >= self.all_red_time:
                self._transition_to(STATE_NS_GREEN, "Clearance complete. North-South green active.")

        # Dynamic decision explanation for mentor display
        if self.current_state == STATE_NS_GREEN:
            active_dir = "NORTH ↕ SOUTH"
            movement_lbl = "MOVEMENT: NORTH + SOUTH (EAST + WEST STOPPED)"
            if self.time_in_phase < self.min_green:
                decision_title = "Serving NS Traffic (Min Green)"
                reason = (f"Enforcing minimum safe green ({int(self.time_in_phase)}s / {self.min_green}s). "
                          f"NS queue: {ns_queue} veh. EW waiting queue: {ew_queue} veh.")
            elif self.time_in_phase < self.current_target_green:
                decision_title = f"Discharging NS Queue ({int(self.current_target_green)}s Target)"
                reason = (f"Calculated adaptive green time: {int(self.current_target_green)}s for NS queue ({ns_queue} vehicles). "
                          f"Remaining: {int(max(0, self.current_target_green - self.time_in_phase))}s.")
            elif ew_score >= ns_score * self.switch_ratio or ew_queue > ns_queue:
                ratio = round(ew_score / max(1.0, ns_score), 1)
                decision_title = f"Switching to EW (Priority {ratio}x)"
                reason = (f"EW demand ({ew_vehicles} veh, {ew_queue} queued) exceeds NS demand by {ratio}x. "
                          f"Transitioning to serve East-West traffic.")
            elif self.time_in_phase >= self.max_green:
                decision_title = "Switching to EW (Max Green Reached)"
                reason = f"Max green duration ({self.max_green}s) reached. Safe transition to East-West."
            else:
                decision_title = "Extending NS Green"
                reason = (f"NS traffic is flowing smoothly ({ns_vehicles} veh). "
                          f"EW demand difference is within {self.switch_ratio}x threshold.")

        elif self.current_state == STATE_EW_GREEN:
            active_dir = "EAST ↔ WEST"
            movement_lbl = "MOVEMENT: EAST + WEST (NORTH + SOUTH STOPPED)"
            if self.time_in_phase < self.min_green:
                decision_title = "Serving EW Traffic (Min Green)"
                reason = (f"Enforcing minimum safe green ({int(self.time_in_phase)}s / {self.min_green}s). "
                          f"EW queue: {ew_queue} veh. NS waiting queue: {ns_queue} veh.")
            elif self.time_in_phase < self.current_target_green:
                decision_title = f"Discharging EW Queue ({int(self.current_target_green)}s Target)"
                reason = (f"Calculated adaptive green time: {int(self.current_target_green)}s for EW queue ({ew_queue} vehicles). "
                          f"Remaining: {int(max(0, self.current_target_green - self.time_in_phase))}s.")
            elif ns_score >= ew_score * self.switch_ratio or ns_queue > ew_queue:
                ratio = round(ns_score / max(1.0, ew_score), 1)
                decision_title = f"Switching to NS (Priority {ratio}x)"
                reason = (f"NS demand ({ns_vehicles} veh, {ns_queue} queued) exceeds EW demand by {ratio}x. "
                          f"Transitioning to serve North-South traffic.")
            elif self.time_in_phase >= self.max_green:
                decision_title = "Switching to NS (Max Green Reached)"
                reason = f"Max green duration ({self.max_green}s) reached. Safe transition to North-South."
            else:
                decision_title = "Extending EW Green"
                reason = (f"EW traffic is flowing smoothly ({ew_vehicles} veh). "
                          f"NS demand difference is within {self.switch_ratio}x threshold.")

        elif "YELLOW" in self.current_state:
            active_dir = "YELLOW CAUTION"
            movement_lbl = "CAUTION: PREPARE TO STOP (YELLOW CLEARANCE)"
            decision_title = "Yellow Caution Interval"
            reason = f"Yellow caution interval ({int(self.time_in_phase)}s / {self.yellow_time}s) active. Approaching vehicles decelerating to stop."
        else: # ALL RED
            active_dir = "ALL-RED BUFFER"
            movement_lbl = "ALL STOPPED: INTERSECTION CLEARING"
            decision_title = "All-Red Safety Clearance"
            reason = f"All-red clearance buffer ({int(self.time_in_phase)}s / {self.all_red_time}s) active. All approaches hold RED until center clears."

        # Qualitative Demand Levels for Mentor Friendliness (Removes confusing raw decimal scores)
        if ns_queue >= 12 or ns_vehicles >= 20:
            ns_demand_lvl = "CRITICAL"
        elif ns_queue >= 6 or ns_vehicles >= 12:
            ns_demand_lvl = "HIGH"
        elif ns_queue >= 2 or ns_vehicles >= 4:
            ns_demand_lvl = "MEDIUM"
        else:
            ns_demand_lvl = "LOW"

        if ew_queue >= 12 or ew_vehicles >= 20:
            ew_demand_lvl = "CRITICAL"
        elif ew_queue >= 6 or ew_vehicles >= 12:
            ew_demand_lvl = "HIGH"
        elif ew_queue >= 2 or ew_vehicles >= 4:
            ew_demand_lvl = "MEDIUM"
        else:
            ew_demand_lvl = "LOW"

        if self.current_state == STATE_NS_GREEN:
            signal_color_name = "GREEN"
            active_mvt = "NORTH ↕ SOUTH"
            stopped_mvt = "EAST + WEST"
        elif self.current_state == STATE_EW_GREEN:
            signal_color_name = "GREEN"
            active_mvt = "EAST ↔ WEST"
            stopped_mvt = "NORTH + SOUTH"
        elif "YELLOW" in self.current_state:
            signal_color_name = "YELLOW"
            active_mvt = "PREPARE TO STOP"
            stopped_mvt = "CLEARING INTERSECTION"
        else:
            signal_color_name = "RED"
            active_mvt = "ALL STOPPED"
            stopped_mvt = "ALL 4 APPROACHES"

        # Calculate remaining time for the active phase
        remaining_time = self._calculate_remaining_time()
        rem_int = max(0, int(remaining_time))
        countdown_str = f"{rem_int // 60:02d}:{rem_int % 60:02d}"

        calc_int = int(self.current_target_green) if "GREEN" in self.current_state else int(remaining_time)
        calc_str = f"{calc_int // 60:02d}:{calc_int % 60:02d}"

        # Evaluation countdown: seconds until minimum green finishes and AI begins evaluating switch
        eval_rem = max(0, int(self.min_green - self.time_in_phase)) if self.time_in_phase < self.min_green else 0
        eval_str = f"{eval_rem // 60:02d}:{eval_rem % 60:02d}"

        return {
            "current_state": self.current_state,
            "signal_color_name": signal_color_name,
            "active_direction": active_dir,
            "active_movement": active_mvt,
            "stopped_movement": stopped_mvt,
            "movement_label": movement_lbl,
            "decision_title": decision_title,
            "decision_reason": reason,
            "time_in_phase": round(self.time_in_phase, 1),
            "remaining_time": round(remaining_time, 1),
            "countdown_formatted": countdown_str,
            "calculated_green": int(self.current_target_green),
            "calculated_green_formatted": calc_str,
            "next_evaluation": eval_rem,
            "next_evaluation_formatted": eval_str,
            "active_green_approaches": active_greens,
            "signals": self.get_signal_colors_per_approach(),
            "ns_vehicles": ns_vehicles,
            "ew_vehicles": ew_vehicles,
            "ns_queue": ns_queue,
            "ew_queue": ew_queue,
            "ns_demand_level": ns_demand_lvl,
            "ew_demand_level": ew_demand_lvl,
            "ns_summary": f"{ns_vehicles} vehicles | {ns_queue} queued | {ns_demand_lvl} DEMAND",
            "ew_summary": f"{ew_vehicles} vehicles | {ew_queue} queued | {ew_demand_lvl} DEMAND",
            "ns_score": round(ns_score, 1),
            "ew_score": round(ew_score, 1),
            "min_green": self.min_green,
            "max_green": self.max_green,
            "yellow_time": self.yellow_time,
            "clearance_time": self.all_red_time,
            "switch_ratio": self.switch_ratio,
            "recent_actions": list(self.recent_actions),
            "current_event": getattr(self, "current_event", "Traffic monitoring active")
        }

    def _transition_to(self, new_state: str, reason: str = ""):
        logger.info(f"Adaptive Signal Transition: {self.current_state} -> {new_state} ({reason})")
        self.current_state = new_state
        self.time_in_phase = 0.0
        self.phase_start_time = time.time()
        self.target_green_locked = False
        self.current_event = reason or f"Signal phase changed to {new_state.replace('_', ' ')}"

        clean_name = "NS GREEN" if new_state == STATE_NS_GREEN else ("EW GREEN" if new_state == STATE_EW_GREEN else ("NS YELLOW" if new_state == STATE_NS_YELLOW else ("EW YELLOW" if new_state == STATE_EW_YELLOW else "ALL RED")))
        self.recent_actions.append({
            "time": time.strftime("%H:%M:%S"),
            "phase": clean_name,
            "reason": reason or f"Phase transition to {clean_name}"
        })
        if len(self.recent_actions) > 5:
            self.recent_actions.pop(0)

    def get_active_green_approaches(self) -> list:
        if self.current_state == STATE_NS_GREEN:
            return ["North", "South"]
        elif self.current_state == STATE_EW_GREEN:
            return ["East", "West"]
        return []

    def get_signal_colors_per_approach(self) -> Dict[str, str]:
        """Returns map of approach -> signal color string ('GREEN', 'YELLOW', 'RED')"""
        if self.current_state == STATE_NS_GREEN:
            return {"North": "GREEN", "South": "GREEN", "East": "RED", "West": "RED"}
        elif self.current_state == STATE_NS_YELLOW:
            return {"North": "YELLOW", "South": "YELLOW", "East": "RED", "West": "RED"}
        elif self.current_state == STATE_EW_GREEN:
            return {"North": "RED", "South": "RED", "East": "GREEN", "West": "GREEN"}
        elif self.current_state == STATE_EW_YELLOW:
            return {"North": "RED", "South": "RED", "East": "YELLOW", "West": "YELLOW"}
        else: # ALL RED states
            return {"North": "RED", "South": "RED", "East": "RED", "West": "RED"}

    def _calculate_remaining_time(self) -> float:
        if "GREEN" in self.current_state:
            # Remaining time against calculated target green
            return max(0.0, self.current_target_green - self.time_in_phase)
        elif "YELLOW" in self.current_state:
            return max(0.0, self.yellow_time - self.time_in_phase)
        else:
            return max(0.0, self.all_red_time - self.time_in_phase)
