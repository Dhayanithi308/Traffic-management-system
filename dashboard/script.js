// Dashboard JavaScript Logic for AI-Based Adaptive Traffic Signal Control System
// Professional Smart Traffic Management Control Center Demo

let sumoCanvasSim = null;

document.addEventListener("DOMContentLoaded", () => {
    sumoCanvasSim = new SumoCanvasRenderer("simCanvas");
    sumoCanvasSim.start();
    startPolling();
});

// Format seconds into mm:ss
function formatTime(sec) {
    if (sec === undefined || sec === null || isNaN(sec)) return "00:00";
    const s = Math.max(0, Math.floor(sec));
    const m = Math.floor(s / 60);
    const rem = s % 60;
    return `${m.toString().padStart(2, "0")}:${rem.toString().padStart(2, "0")}`;
}

// Poll backend Flask REST API
function startPolling() {
    fetchData(); // initial fetch
    setInterval(fetchData, 400); // 2.5 Hz polling for responsive digital twin updates
}

async function fetchData() {
    try {
        const [trafficRes, signalRes, detectionRes] = await Promise.all([
            fetch("/api/traffic"),
            fetch("/api/signals"),
            fetch("/api/detection")
        ]);

        if (trafficRes.ok && signalRes.ok) {
            const trafficData = await trafficRes.json();
            const signalData = await signalRes.json();
            const detectionData = detectionRes.ok ? await detectionRes.json() : {};
            updateUI(trafficData, signalData, detectionData);
            if (sumoCanvasSim) {
                sumoCanvasSim.update(trafficData, signalData);
            }
        }
    } catch (err) {
        console.warn("Polling notice:", err);
    }
}

function updateUI(traffic, signal, detection) {
    const approaches = ["North", "South", "East", "West"];

    // 1. Approach Counts & Strict Total Calculation: TOTAL = N + S + E + W
    const appCounts = { North: 0, South: 0, East: 0, West: 0 };
    const appDensities = { North: "LOW", South: "LOW", East: "LOW", West: "LOW" };
    const appClasses = { North: {}, South: {}, East: {}, West: {} };

    approaches.forEach(app => {
        if (detection.approaches && detection.approaches[app] !== undefined) {
            appCounts[app] = detection.approaches[app];
        } else if (traffic.approaches && traffic.approaches[app]?.vehicle_count !== undefined) {
            appCounts[app] = traffic.approaches[app].vehicle_count;
        }

        if (traffic.approaches && traffic.approaches[app]?.density_level) {
            appDensities[app] = traffic.approaches[app].density_level;
        } else {
            const c = appCounts[app];
            if (c >= 12) appDensities[app] = "CRITICAL";
            else if (c >= 6) appDensities[app] = "HIGH";
            else if (c >= 3) appDensities[app] = "MEDIUM";
            else appDensities[app] = "LOW";
        }

        if (traffic.approaches && traffic.approaches[app]) {
            appClasses[app] = traffic.approaches[app].classes || traffic.approaches[app].type_distribution || {};
        }
    });

    const totalVehicles = appCounts.North + appCounts.South + appCounts.East + appCounts.West;

    // 2. Update Video Top/Bottom HUD
    const videoFps = detection.video_fps || 25.0;
    const txtVideoFps = document.getElementById("txtVideoFps");
    const hudFpsVal = document.getElementById("hudFpsVal");
    if (txtVideoFps) txtVideoFps.innerText = `${Number(videoFps).toFixed(1)} FPS`;
    if (hudFpsVal) hudFpsVal.innerText = `${Number(videoFps).toFixed(1)} FPS`;

    const hudNorth = document.getElementById("hudNorth");
    const hudSouth = document.getElementById("hudSouth");
    const hudEast = document.getElementById("hudEast");
    const hudWest = document.getElementById("hudWest");
    const hudTotal = document.getElementById("hudTotal");

    if (hudNorth) hudNorth.innerText = appCounts.North;
    if (hudSouth) hudSouth.innerText = appCounts.South;
    if (hudEast) hudEast.innerText = appCounts.East;
    if (hudWest) hudWest.innerText = appCounts.West;
    if (hudTotal) hudTotal.innerText = totalVehicles;

    // 3. Update Video Bottom Vehicle Summary Bar (Req 6)
    const classTotals = detection.vehicle_counts || detection.vehicle_classes || {};
    const vSumCars = document.getElementById("vSumCars");
    const vSumBikes = document.getElementById("vSumBikes");
    const vSumBuses = document.getElementById("vSumBuses");
    const vSumTrucks = document.getElementById("vSumTrucks");
    const vSumTotal = document.getElementById("vSumTotal");

    const carsCount = classTotals.car ?? classTotals.Car ?? 0;
    const bikesCount = (classTotals.motorcycle ?? classTotals.Motorcycle ?? 0) + (classTotals.bicycle ?? classTotals.Bicycle ?? 0);
    const busesCount = classTotals.bus ?? classTotals.Bus ?? 0;
    const trucksCount = classTotals.truck ?? classTotals.Truck ?? 0;

    if (vSumCars) vSumCars.innerText = carsCount;
    if (vSumBikes) vSumBikes.innerText = bikesCount;
    if (vSumBuses) vSumBuses.innerText = busesCount;
    if (vSumTrucks) vSumTrucks.innerText = trucksCount;
    if (vSumTotal) vSumTotal.innerText = totalVehicles;

    // 4. Update The Central Traffic Signal & Movement Status
    updateCentralTrafficSignal(signal);

    // 5. Update Countdown Timers
    const txtTimeRemaining = document.getElementById("txtTimeRemaining");
    const txtNextEval = document.getElementById("txtNextEval");
    if (txtTimeRemaining) {
        txtTimeRemaining.innerText = signal.countdown_formatted || formatTime(signal.time_remaining);
    }
    if (txtNextEval) {
        txtNextEval.innerText = signal.next_evaluation_formatted || formatTime(signal.next_evaluation);
    }

    // 6. Update Demand Comparison (Req 13, 18)
    const nsDemand = appCounts.North + appCounts.South;
    const ewDemand = appCounts.East + appCounts.West;
    const nsQueue = (traffic.approaches?.North?.queue_length || 0) + (traffic.approaches?.South?.queue_length || 0);
    const ewQueue = (traffic.approaches?.East?.queue_length || 0) + (traffic.approaches?.West?.queue_length || 0);
    const nsLvl = signal.ns_demand_level || (nsQueue >= 12 || nsDemand >= 20 ? "CRITICAL" : (nsQueue >= 6 || nsDemand >= 12 ? "HIGH" : (nsQueue >= 2 || nsDemand >= 4 ? "MEDIUM" : "LOW")));
    const ewLvl = signal.ew_demand_level || (ewQueue >= 12 || ewDemand >= 20 ? "CRITICAL" : (ewQueue >= 6 || ewDemand >= 12 ? "HIGH" : (ewQueue >= 2 || ewDemand >= 4 ? "MEDIUM" : "LOW")));

    const txtNSDemandText = document.getElementById("txtNSDemandText");
    const txtEWDemandText = document.getElementById("txtEWDemandText");
    const txtNSDemandTag = document.getElementById("txtNSDemandTag");
    const txtEWDemandTag = document.getElementById("txtEWDemandTag");
    const demandRowNS = document.getElementById("demandRowNS");
    const demandRowEW = document.getElementById("demandRowEW");

    if (txtNSDemandText) txtNSDemandText.innerText = `${nsDemand} vehicles • ${nsQueue} queued`;
    if (txtEWDemandText) txtEWDemandText.innerText = `${ewDemand} vehicles • ${ewQueue} queued`;

    if (txtNSDemandTag) {
        txtNSDemandTag.innerText = `${nsLvl} DEMAND`;
        txtNSDemandTag.className = `demand-score-pill tag-${nsLvl.toLowerCase()}`;
    }
    if (txtEWDemandTag) {
        txtEWDemandTag.innerText = `${ewLvl} DEMAND`;
        txtEWDemandTag.className = `demand-score-pill tag-${ewLvl.toLowerCase()}`;
    }

    const currentState = signal.current_state || "NS_GREEN";
    if (demandRowNS && demandRowEW) {
        demandRowNS.classList.toggle("active-demand", currentState.startsWith("NS"));
        demandRowEW.classList.toggle("active-demand", currentState.startsWith("EW"));
    }

    // 7. Update AI Decision Action Box
    const txtDecisionTitle = document.getElementById("txtDecisionTitle");
    const txtDecisionReason = document.getElementById("txtDecisionReason");

    if (txtDecisionTitle) {
        const title = signal.decision_title || (currentState.startsWith("NS") ? "NS GREEN PRIORITY" : "EW GREEN PRIORITY");
        txtDecisionTitle.innerText = title;
        txtDecisionTitle.className = "action-badge " + (signal.ai_decision === "SWITCH" ? "switch" : "continue");
    }

    if (txtDecisionReason) {
        txtDecisionReason.innerText = signal.decision_reason || "Continuously analyzing traffic demand to optimize signal timing.";
    }

    // 8. Update Four Approach Tiles + Center Tile (with dynamic active green approach highlights)
    const isNS = currentState.startsWith("NS");
    const isEW = currentState.startsWith("EW");

    const tileNorth = document.getElementById("tileNorth");
    const tileSouth = document.getElementById("tileSouth");
    const tileEast = document.getElementById("tileEast");
    const tileWest = document.getElementById("tileWest");

    if (tileNorth) tileNorth.classList.toggle("tile-active-ns", isNS && currentState.includes("GREEN"));
    if (tileSouth) tileSouth.classList.toggle("tile-active-ns", isNS && currentState.includes("GREEN"));
    if (tileEast) tileEast.classList.toggle("tile-active-ew", isEW && currentState.includes("GREEN"));
    if (tileWest) tileWest.classList.toggle("tile-active-ew", isEW && currentState.includes("GREEN"));

    const centerVehicles = traffic.intersection_vehicles ?? detection.intersection_vehicles ?? (traffic.approaches?.Intersection?.vehicle_count ?? 0);
    const vCenterCount = document.getElementById("vCenterCount");
    if (vCenterCount) vCenterCount.innerText = centerVehicles;

    approaches.forEach(app => {
        const countElem = document.getElementById(`v${app}Count`);
        const queueElem = document.getElementById(`v${app}Queue`);
        const waitElem = document.getElementById(`v${app}Wait`);
        const densityElem = document.getElementById(`v${app}Density`);
        const sigTag = document.getElementById(`sigTag${app}`);
        const classesElem = document.getElementById(`v${app}Classes`);

        if (countElem) countElem.innerText = appCounts[app];
        if (queueElem) queueElem.innerText = traffic.approaches?.[app]?.queue_length ?? 0;
        if (waitElem) waitElem.innerText = `${Number(traffic.approaches?.[app]?.waiting_time ?? 0.0).toFixed(1)}s`;

        if (densityElem) {
            const d = appDensities[app];
            densityElem.innerText = d;
            densityElem.className = `density-tag ${d.toLowerCase()}`;
        }

        const appSig = (signal.signals && signal.signals[app]) || 
                       (isNS && (app === "North" || app === "South") ? (currentState.includes("YELLOW") ? "YELLOW" : "GREEN") : 
                       (isEW && (app === "East" || app === "West") ? (currentState.includes("YELLOW") ? "YELLOW" : "GREEN") : "RED"));
        if (sigTag) {
            sigTag.innerText = appSig;
            sigTag.className = `approach-light-tag ${appSig.toLowerCase()}`;
        }

        if (classesElem) {
            const cls = appClasses[app] || {};
            const car = cls.car ?? cls.Car ?? 0;
            const moto = cls.motorcycle ?? cls.Motorcycle ?? 0;
            const bus = cls.bus ?? cls.Bus ?? 0;
            const truck = cls.truck ?? cls.Truck ?? 0;
            classesElem.innerText = `Car: ${car} | Moto: ${moto} | Bus: ${bus} | Truck: ${truck}`;
        }
    });

    const txtSumoVehicleCount = document.getElementById("txtSumoVehicleCount");
    if (txtSumoVehicleCount) {
        txtSumoVehicleCount.innerText = `SUMO VEHICLES: ${traffic.sumo_vehicle_count ?? traffic.sumo_vehicles?.length ?? 0}`;
    }

    // 9. Update Live AI Event Ticker (Req 24)
    const txtLiveEvent = document.getElementById("txtLiveEvent");
    if (txtLiveEvent) {
        if (signal.current_event) {
            txtLiveEvent.innerText = signal.current_event;
        } else if (currentState === "NS_GREEN") {
            txtLiveEvent.innerText = `Serving North-South green priority • NS Queue: ${nsQueue} veh • EW waiting: ${ewQueue} veh`;
        } else if (currentState === "EW_GREEN") {
            txtLiveEvent.innerText = `Serving East-West green priority • EW Queue: ${ewQueue} veh • NS waiting: ${nsQueue} veh`;
        } else if (currentState.includes("YELLOW")) {
            txtLiveEvent.innerText = `Yellow caution transition active • Traffic decelerating to clear intersection`;
        } else {
            txtLiveEvent.innerText = `All-red clearance active • Holding all approaches until junction center clears`;
        }
    }

    // 10. Update Recent AI Actions History List (Req 23)
    const recentActionsList = document.getElementById("recentActionsList");
    if (recentActionsList && signal.recent_actions && Array.isArray(signal.recent_actions) && signal.recent_actions.length > 0) {
        recentActionsList.innerHTML = signal.recent_actions.slice(-4).reverse().map(act => {
            const badgeClass = act.phase.includes("NS") ? "phase-ns" : (act.phase.includes("EW") ? "phase-ew" : "phase-clear");
            return `
                <div class="recent-action-row">
                    <span class="action-time">${act.time || "--:--:--"}</span>
                    <span class="action-phase-badge ${badgeClass}">${act.phase}</span>
                    <span class="action-reason-desc">${act.reason}</span>
                </div>
            `;
        }).join("");
    }

    // 11. Update AI Decision Explanation Callout (Req 25)
    const txtLongExplanation = document.getElementById("txtLongExplanation");
    if (txtLongExplanation) {
        if (currentState.startsWith("NS_GREEN")) {
            if (ewDemand >= nsDemand * 1.5) {
                txtLongExplanation.innerText = `"East-West traffic demand (${ewDemand} vehicles) is currently higher than North-South demand (${nsDemand} vehicles). The active NS green phase is completing its safe target duration before executing an adaptive transition to East-West."`;
            } else {
                txtLongExplanation.innerText = `"North-South traffic demand is currently higher or balanced. The controller maintains NS Green while continuously tracking all vehicle queues across the intersection."`;
            }
        } else if (currentState.startsWith("EW_GREEN")) {
            if (nsDemand >= ewDemand * 1.5) {
                txtLongExplanation.innerText = `"North-South traffic demand (${nsDemand} vehicles) is significantly higher than East-West demand (${ewDemand} vehicles). The active EW green phase will complete its safe duration before transitioning to North-South."`;
            } else {
                txtLongExplanation.innerText = `"East-West green phase is currently active. The AI controller monitors approach demands every second to ensure optimal traffic flow without unnecessary oscillation."`;
            }
        } else if (currentState.includes("YELLOW")) {
            txtLongExplanation.innerText = `"Yellow caution clearance interval (5s) is active to allow entering vehicles to safely clear the intersection conflict zone before the opposing direction receives green."`;
        } else {
            txtLongExplanation.innerText = `"All-red clearance buffer (2s) is active. All approaches are held at RED to guarantee the intersection center is completely clear before new traffic enters."`;
        }
    }
}

// Update the Central Traffic Signal, Lamps, Movement Indicator & Directional Compass
function updateCentralTrafficSignal(signal) {
    const currentState = signal.current_state || "NS_GREEN";
    const lampRed = document.getElementById("lampRed");
    const lampYellow = document.getElementById("lampYellow");
    const lampGreen = document.getElementById("lampGreen");
    const txtCurrentSignal = document.getElementById("txtCurrentSignal");
    const txtActiveDirection = document.getElementById("txtActiveDirection");

    // 1. Vertical 3-Lamp Signal Housing
    if (lampRed && lampYellow && lampGreen) {
        lampRed.classList.remove("active");
        lampYellow.classList.remove("active");
        lampGreen.classList.remove("active");

        if (currentState.includes("GREEN")) {
            lampGreen.classList.add("active");
        } else if (currentState.includes("YELLOW")) {
            lampYellow.classList.add("active");
        } else {
            lampRed.classList.add("active");
        }
    }

    // 2. Current Signal Title
    if (txtCurrentSignal) {
        if (currentState === "NS_GREEN") {
            txtCurrentSignal.innerText = "🟢 NS GREEN";
            txtCurrentSignal.style.color = "#22c55e";
        } else if (currentState === "EW_GREEN") {
            txtCurrentSignal.innerText = "🟢 EW GREEN";
            txtCurrentSignal.style.color = "#22c55e";
        } else if (currentState.includes("YELLOW")) {
            txtCurrentSignal.innerText = "🟡 YELLOW CAUTION";
            txtCurrentSignal.style.color = "#eab308";
        } else {
            txtCurrentSignal.innerText = "🔴 ALL RED";
            txtCurrentSignal.style.color = "#ef4444";
        }
    }

    // 3. Movement Direction Text
    if (txtActiveDirection) {
        if (currentState.startsWith("NS")) {
            txtActiveDirection.innerText = "NORTH ↕ SOUTH";
            txtActiveDirection.style.color = "#4ade80";
        } else if (currentState.startsWith("EW")) {
            txtActiveDirection.innerText = "EAST ↔ WEST";
            txtActiveDirection.style.color = "#38bdf8";
        } else {
            txtActiveDirection.innerText = "ALL STOPPED";
            txtActiveDirection.style.color = "#f87171";
        }
    }

    // 4. Movement Status Indicators for all 4 approaches (Req 15)
    const dotN = document.getElementById("dotMvtNorth");
    const dotS = document.getElementById("dotMvtSouth");
    const dotE = document.getElementById("dotMvtEast");
    const dotW = document.getElementById("dotMvtWest");
    const txtN = document.getElementById("txtMvtNorth");
    const txtS = document.getElementById("txtMvtSouth");
    const txtE = document.getElementById("txtMvtEast");
    const txtW = document.getElementById("txtMvtWest");

    if (currentState === "NS_GREEN") {
        if (dotN) dotN.className = "mvt-dot green";
        if (dotS) dotS.className = "mvt-dot green";
        if (dotE) dotE.className = "mvt-dot red";
        if (dotW) dotW.className = "mvt-dot red";
        if (txtN) txtN.innerText = "MOVING";
        if (txtS) txtS.innerText = "MOVING";
        if (txtE) txtE.innerText = "STOPPED";
        if (txtW) txtW.innerText = "STOPPED";
    } else if (currentState === "EW_GREEN") {
        if (dotN) dotN.className = "mvt-dot red";
        if (dotS) dotS.className = "mvt-dot red";
        if (dotE) dotE.className = "mvt-dot green";
        if (dotW) dotW.className = "mvt-dot green";
        if (txtN) txtN.innerText = "STOPPED";
        if (txtS) txtS.innerText = "STOPPED";
        if (txtE) txtE.innerText = "MOVING";
        if (txtW) txtW.innerText = "MOVING";
    } else if (currentState.includes("YELLOW")) {
        const isNS = currentState.startsWith("NS");
        if (dotN) dotN.className = isNS ? "mvt-dot yellow" : "mvt-dot red";
        if (dotS) dotS.className = isNS ? "mvt-dot yellow" : "mvt-dot red";
        if (dotE) dotE.className = isNS ? "mvt-dot red" : "mvt-dot yellow";
        if (dotW) dotW.className = isNS ? "mvt-dot red" : "mvt-dot yellow";
        if (txtN) txtN.innerText = isNS ? "SLOWING" : "STOPPED";
        if (txtS) txtS.innerText = isNS ? "SLOWING" : "STOPPED";
        if (txtE) txtE.innerText = isNS ? "STOPPED" : "SLOWING";
        if (txtW) txtW.innerText = isNS ? "STOPPED" : "SLOWING";
    } else { // ALL RED
        if (dotN) dotN.className = "mvt-dot red";
        if (dotS) dotS.className = "mvt-dot red";
        if (dotE) dotE.className = "mvt-dot red";
        if (dotW) dotW.className = "mvt-dot red";
        if (txtN) txtN.innerText = "STOPPED";
        if (txtS) txtS.innerText = "STOPPED";
        if (txtE) txtE.innerText = "STOPPED";
        if (txtW) txtW.innerText = "STOPPED";
    }

    // 5. Directional Junction Compass (Req 16)
    const armNorth = document.getElementById("armNorth");
    const armSouth = document.getElementById("armSouth");
    const armEast = document.getElementById("armEast");
    const armWest = document.getElementById("armWest");

    if (armNorth && armSouth && armEast && armWest) {
        armNorth.className = "compass-arm arm-north";
        armSouth.className = "compass-arm arm-south";
        armEast.className = "compass-arm arm-east";
        armWest.className = "compass-arm arm-west";

        if (currentState === "NS_GREEN") {
            armNorth.classList.add("active-ns");
            armSouth.classList.add("active-ns");
            armEast.classList.add("muted");
            armWest.classList.add("muted");
        } else if (currentState === "EW_GREEN") {
            armEast.classList.add("active-ew");
            armWest.classList.add("active-ew");
            armNorth.classList.add("muted");
            armSouth.classList.add("muted");
        } else {
            armNorth.classList.add("muted");
            armSouth.classList.add("muted");
            armEast.classList.add("muted");
            armWest.classList.add("muted");
        }
    }
}

// Mode Switcher for Advanced Controls Section (Req 28, 39)
async function switchControlMode(mode) {
    try {
        const res = await fetch("/api/simulation/mode", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ mode })
        });
        if (res.ok) {
            const data = await res.json();
            const btnAuto = document.getElementById("btnModeAuto");
            const btnFixed = document.getElementById("btnModeFixed");
            if (btnAuto && btnFixed) {
                btnAuto.classList.toggle("active", data.mode === "AI_ADAPTIVE");
                btnFixed.classList.toggle("active", data.mode === "FIXED_TIME");
            }
        }
    } catch (e) {
        console.error("Error switching mode:", e);
    }
}

// =====================================================================
// REAL SUMO MICROSCOPIC DIGITAL TWIN RENDERER (60 FPS INTERPOLATED TraCI)
// =====================================================================

class SumoCanvasRenderer {
    constructor(canvasId) {
        this.canvas = document.getElementById(canvasId);
        this.ctx = this.canvas ? this.canvas.getContext("2d") : null;
        this.trackedVehicles = new Map(); // vid -> VehicleTracker
        this.signalState = "NS_GREEN";
        this.approaches = {};
        this.lastUpdateTime = 0;
        this.updateInterval = 400; // ms between TraCI samples
        this.activeCount = 0;
    }

    start() {
        if (!this.ctx) return;
        const render = (time) => {
            this.draw(time);
            requestAnimationFrame(render);
        };
        requestAnimationFrame(render);
    }

    update(traffic, signal) {
        const now = performance.now();
        if (this.lastUpdateTime > 0) {
            const dt = now - this.lastUpdateTime;
            this.updateInterval = Math.max(200, Math.min(1200, dt));
        }
        this.lastUpdateTime = now;

        if (signal) {
            this.signalState = signal.current_state || "NS_GREEN";
        }
        if (traffic && traffic.approaches) {
            this.approaches = traffic.approaches;
        }

        const incoming = (traffic && traffic.sumo_vehicles) ? traffic.sumo_vehicles : [];
        this.activeCount = incoming.length;
        const seenIds = new Set();

        incoming.forEach(v => {
            seenIds.add(v.id);
            if (this.trackedVehicles.has(v.id)) {
                const trk = this.trackedVehicles.get(v.id);
                // Continuous transition: start from current interpolated coordinates
                trk.startX = trk.currentX;
                trk.startY = trk.currentY;
                trk.startAngle = trk.currentAngle;
                trk.targetX = v.x;
                trk.targetY = v.y;
                trk.targetAngle = v.angle;
                trk.speed = v.speed;
                trk.waiting = v.waiting;
                trk.is_stopped = v.is_stopped;
                trk.type = v.type;
                trk.road = v.road;
                trk.stepStartTime = now;
                trk.lastSeenTime = now;
                trk.fadingOut = false;
            } else {
                // New vehicle enters SUMO simulation
                this.trackedVehicles.set(v.id, {
                    id: v.id,
                    startX: v.x,
                    startY: v.y,
                    startAngle: v.angle,
                    currentX: v.x,
                    currentY: v.y,
                    currentAngle: v.angle,
                    targetX: v.x,
                    targetY: v.y,
                    targetAngle: v.angle,
                    speed: v.speed,
                    waiting: v.waiting,
                    is_stopped: v.is_stopped,
                    type: v.type,
                    road: v.road,
                    stepStartTime: now,
                    lastSeenTime: now,
                    opacity: 0.1,
                    fadingOut: false
                });
            }
        });

        // Mark vehicles that exited SUMO to smoothly fade out
        for (const [vid, trk] of this.trackedVehicles.entries()) {
            if (!seenIds.has(vid)) {
                trk.fadingOut = true;
            }
        }
    }

    draw(currentTime) {
        if (!this.ctx || !this.canvas) return;
        const rect = this.canvas.getBoundingClientRect();
        if (rect.width > 50 && (this.canvas.width !== Math.round(rect.width) || this.canvas.height !== Math.round(rect.height))) {
            this.canvas.width = Math.round(rect.width);
            this.canvas.height = Math.round(rect.height);
        }

        const ctx = this.ctx;
        const w = this.canvas.width;
        const h = this.canvas.height;
        const cx = w / 2;
        const cy = h / 2;
        const now = currentTime || performance.now();

        // 1. Advance smooth microscopic interpolation (60 FPS) with dead-reckoning buffer
        for (const [vid, trk] of this.trackedVehicles.entries()) {
            if (trk.fadingOut) {
                trk.opacity -= 0.06;
                if (trk.opacity <= 0) {
                    this.trackedVehicles.delete(vid);
                    continue;
                }
            } else if (trk.opacity < 1.0) {
                trk.opacity = Math.min(1.0, trk.opacity + 0.12);
            }

            const elapsed = Math.max(0, now - trk.stepStartTime);

            if (elapsed <= this.updateInterval) {
                const progress = elapsed / this.updateInterval;
                trk.currentX = trk.startX + (trk.targetX - trk.startX) * progress;
                trk.currentY = trk.startY + (trk.targetY - trk.startY) * progress;
            } else {
                // Dead-reckoning extrapolation for up to 0.3s to prevent polling micro-stutter
                if (trk.speed > 0.5 && !trk.is_stopped) {
                    const extraTime = Math.min(0.3, (elapsed - this.updateInterval) / 1000.0);
                    const headingRad = (trk.targetAngle) * Math.PI / 180.0;
                    trk.currentX = trk.targetX + Math.sin(headingRad) * trk.speed * extraTime;
                    trk.currentY = trk.targetY + Math.cos(headingRad) * trk.speed * extraTime;
                } else {
                    trk.currentX = trk.targetX;
                    trk.currentY = trk.targetY;
                }
            }

            // Shortest-arc angular interpolation to prevent 360 wrap-around spinning
            const progressAngle = Math.min(1.0, elapsed / this.updateInterval);
            let dAngle = ((trk.targetAngle - trk.startAngle + 540) % 360) - 180;
            trk.currentAngle = trk.startAngle + dAngle * progressAngle;
        }

        // 2. Realistic Camera-Like Viewport Setup
        // Focused on the core 160m x 120m intersection area
        const scale = Math.min(w / 160.0, h / 120.0);
        const roadW = 16.0 * scale; // 16m road width in canvas pixels (~55px)
        const halfRoad = roadW / 2;
        const stopDist = 10.4 * scale; // Stop line at 10.4m from center

        // Background terrain (Dark urban asphalt setting)
        ctx.fillStyle = "#070b14";
        ctx.fillRect(0, 0, w, h);

        // Road Asphalt Base & Shoulders
        ctx.fillStyle = "#1e293b";
        ctx.fillRect(cx - halfRoad - 2, 0, roadW + 4, h); // North-South base
        ctx.fillRect(0, cy - halfRoad - 2, w, roadW + 4); // East-West base

        // Road Surface (Dark clean asphalt)
        ctx.fillStyle = "#111726";
        ctx.fillRect(cx - halfRoad, 0, roadW, h);
        ctx.fillRect(0, cy - halfRoad, w, roadW);

        // Curbs / Borders
        ctx.strokeStyle = "rgba(71, 85, 105, 0.4)";
        ctx.lineWidth = 1.5;
        // North-South curbs
        ctx.beginPath();
        ctx.moveTo(cx - halfRoad, 0); ctx.lineTo(cx - halfRoad, cy - halfRoad);
        ctx.moveTo(cx + halfRoad, 0); ctx.lineTo(cx + halfRoad, cy - halfRoad);
        ctx.moveTo(cx - halfRoad, cy + halfRoad); ctx.lineTo(cx - halfRoad, h);
        ctx.moveTo(cx + halfRoad, cy + halfRoad); ctx.lineTo(cx + halfRoad, h);
        // East-West curbs
        ctx.moveTo(0, cy - halfRoad); ctx.lineTo(cx - halfRoad, cy - halfRoad);
        ctx.moveTo(0, cy + halfRoad); ctx.lineTo(cx - halfRoad, cy + halfRoad);
        ctx.moveTo(cx + halfRoad, cy - halfRoad); ctx.lineTo(w, cy - halfRoad);
        ctx.moveTo(cx + halfRoad, cy + halfRoad); ctx.lineTo(w, cy + halfRoad);
        ctx.stroke();

        // 3. Lane Markings
        // Center double amber lines
        ctx.strokeStyle = "#f59e0b";
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        // North leg
        ctx.moveTo(cx - 1, 0); ctx.lineTo(cx - 1, cy - stopDist - 4);
        ctx.moveTo(cx + 1, 0); ctx.lineTo(cx + 1, cy - stopDist - 4);
        // South leg
        ctx.moveTo(cx - 1, cy + stopDist + 4); ctx.lineTo(cx - 1, h);
        ctx.moveTo(cx + 1, cy + stopDist + 4); ctx.lineTo(cx + 1, h);
        // West leg
        ctx.moveTo(0, cy - 1); ctx.lineTo(cx - stopDist - 4, cy - 1);
        ctx.moveTo(0, cy + 1); ctx.lineTo(cx - stopDist - 4, cy + 1);
        // East leg
        ctx.moveTo(cx + stopDist + 4, cy - 1); ctx.lineTo(w, cy - 1);
        ctx.moveTo(cx + stopDist + 4, cy + 1); ctx.lineTo(w, cy + 1);
        ctx.stroke();

        // White dashed lane separation lines
        ctx.strokeStyle = "rgba(148, 163, 184, 0.4)";
        ctx.lineWidth = 1.2;
        ctx.setLineDash([6, 8]);
        ctx.beginPath();
        // North incoming lane divider
        ctx.moveTo(cx - halfRoad / 2, 0); ctx.lineTo(cx - halfRoad / 2, cy - stopDist - 6);
        // South incoming lane divider
        ctx.moveTo(cx + halfRoad / 2, cy + stopDist + 6); ctx.lineTo(cx + halfRoad / 2, h);
        // West incoming lane divider
        ctx.moveTo(0, cy + halfRoad / 2); ctx.lineTo(cx - stopDist - 6, cy + halfRoad / 2);
        // East incoming lane divider
        ctx.moveTo(cx + stopDist + 6, cy - halfRoad / 2); ctx.lineTo(w, cy - halfRoad / 2);
        ctx.stroke();
        ctx.setLineDash([]);

        // 4. Zebra Crosswalks
        ctx.fillStyle = "rgba(255, 255, 255, 0.22)";
        const barW = 3.5;
        const cwLen = Math.abs(stopDist - halfRoad) + 2;
        // North crosswalk
        for (let bx = cx - halfRoad + 2; bx < cx + halfRoad - 2; bx += 6) {
            ctx.fillRect(bx, cy - stopDist + 2, barW, cwLen);
        }
        // South crosswalk
        for (let bx = cx - halfRoad + 2; bx < cx + halfRoad - 2; bx += 6) {
            ctx.fillRect(bx, cy + halfRoad, barW, cwLen);
        }
        // West crosswalk
        for (let by = cy - halfRoad + 2; by < cy + halfRoad - 2; by += 6) {
            ctx.fillRect(cx - stopDist + 2, by, cwLen, barW);
        }
        // East crosswalk
        for (let by = cy - halfRoad + 2; by < cy + halfRoad - 2; by += 6) {
            ctx.fillRect(cx + halfRoad, by, cwLen, barW);
        }

        // 5. Directional Lane Arrows
        ctx.fillStyle = "rgba(255, 255, 255, 0.25)";
        ctx.font = "11px Inter, sans-serif";
        ctx.textAlign = "center";
        // North incoming: heading south
        ctx.fillText("↓", cx - halfRoad / 2, cy - stopDist - 25);
        // South incoming: heading north
        ctx.fillText("↑", cx + halfRoad / 2, cy + stopDist + 35);
        // West incoming: heading east
        ctx.fillText("→", cx - stopDist - 30, cy + halfRoad / 2 + 4);
        // East incoming: heading west
        ctx.fillText("←", cx + stopDist + 30, cy - halfRoad / 2 + 4);

        // 6. Signal Colors & Active Glowing Stop Lines
        const isNSGreen = this.signalState.startsWith("NS_GREEN");
        const isEWGreen = this.signalState.startsWith("EW_GREEN");
        const isNSYellow = this.signalState.startsWith("NS_YELLOW");
        const isEWYellow = this.signalState.startsWith("EW_YELLOW");

        const nsColor = isNSGreen ? "#22c55e" : (isNSYellow ? "#eab308" : "#ef4444");
        const ewColor = isEWGreen ? "#22c55e" : (isEWYellow ? "#eab308" : "#ef4444");

        ctx.lineWidth = 4;

        // North Stop Line (Incoming on western lane heading South)
        ctx.strokeStyle = nsColor;
        ctx.shadowColor = nsColor;
        ctx.shadowBlur = 8;
        ctx.beginPath();
        ctx.moveTo(cx - halfRoad, cy - stopDist);
        ctx.lineTo(cx, cy - stopDist);
        ctx.stroke();

        // South Stop Line (Incoming on eastern lane heading North)
        ctx.beginPath();
        ctx.moveTo(cx, cy + stopDist);
        ctx.lineTo(cx + halfRoad, cy + stopDist);
        ctx.stroke();

        // West Stop Line (Incoming on southern lane heading East)
        ctx.strokeStyle = ewColor;
        ctx.shadowColor = ewColor;
        ctx.shadowBlur = 8;
        ctx.beginPath();
        ctx.moveTo(cx - stopDist, cy);
        ctx.lineTo(cx - stopDist, cy + halfRoad);
        ctx.stroke();

        // East Stop Line (Incoming on northern lane heading West)
        ctx.beginPath();
        ctx.moveTo(cx + stopDist, cy - halfRoad);
        ctx.lineTo(cx + stopDist, cy);
        ctx.stroke();
        ctx.shadowBlur = 0; // reset

        // Central Junction Conflict Area
        ctx.fillStyle = "rgba(15, 23, 42, 0.35)";
        ctx.fillRect(cx - halfRoad, cy - halfRoad, roadW, roadW);

        // 7. Render Interpolated SUMO Vehicles (TraCI Ground Truth)
        for (const trk of this.trackedVehicles.values()) {
            // Coordinate transformation from SUMO (0-500m) to Canvas
            const vx = cx + (trk.currentX - 250.0) * scale;
            const vy = cy - (trk.currentY - 250.0) * scale;

            // Frustum cull vehicles outside view
            if (vx < -25 || vx > w + 25 || vy < -25 || vy > h + 25) continue;

            // Dimensions according to vehicle type
            let vLen = 15;
            let vWid = 8;
            let vColor = "#22c55e"; // Default Car

            if (trk.type === "bus") {
                vLen = 26; vWid = 9; vColor = "#38bdf8";
            } else if (trk.type === "truck") {
                vLen = 22; vWid = 10; vColor = "#f97316";
            } else if (trk.type === "motorcycle") {
                vLen = 10; vWid = 5; vColor = "#eab308";
            }

            ctx.save();
            ctx.globalAlpha = trk.opacity;
            ctx.translate(vx, vy);

            // SUMO angle: 0=North, 90=East, 180=South, 270=West
            // Canvas orientation: front of car points along +x (East)
            const rad = (trk.currentAngle - 90.0) * Math.PI / 180.0;
            ctx.rotate(rad);

            // Stopped / Queued Red Halo
            if (trk.is_stopped || trk.speed < 0.3) {
                ctx.strokeStyle = "rgba(239, 68, 68, 0.85)";
                ctx.lineWidth = 2;
                ctx.strokeRect(-vLen/2 - 2, -vWid/2 - 2, vLen + 4, vWid + 4);
            }

            // Headlight beams when moving
            if (trk.speed >= 0.3) {
                ctx.fillStyle = "rgba(254, 240, 138, 0.24)";
                ctx.beginPath();
                ctx.moveTo(vLen/2, -vWid/2 + 1);
                ctx.lineTo(vLen/2 + 16, -vWid - 2);
                ctx.lineTo(vLen/2 + 16, vWid + 2);
                ctx.lineTo(vLen/2, vWid/2 - 1);
                ctx.closePath();
                ctx.fill();

                // Headlamp bulbs
                ctx.fillStyle = "#fef08a";
                ctx.fillRect(vLen/2 - 1, -vWid/2 + 1, 1.5, 2);
                ctx.fillRect(vLen/2 - 1, vWid/2 - 3, 1.5, 2);
            }

            // Vehicle Body Chassis
            ctx.fillStyle = vColor;
            if (ctx.roundRect) {
                ctx.beginPath();
                ctx.roundRect(-vLen/2, -vWid/2, vLen, vWid, 2);
                ctx.fill();
            } else {
                ctx.fillRect(-vLen/2, -vWid/2, vLen, vWid);
            }

            // Roof / Windshield details
            ctx.fillStyle = "#0f172a";
            if (trk.type === "bus") {
                for (let i = 0; i < 4; i++) {
                    ctx.fillRect(-vLen/2 + 3 + i * 5, -vWid/2 + 1.5, 3.5, vWid - 3);
                }
            } else if (trk.type === "truck") {
                ctx.fillRect(vLen/4 - 1, -vWid/2 + 1.5, 4, vWid - 3); // cab
                ctx.fillStyle = "rgba(0,0,0,0.25)";
                ctx.fillRect(-vLen/2, -vWid/2, vLen/2 + 2, vWid); // cargo box
            } else if (trk.type === "motorcycle") {
                ctx.fillStyle = "#ffffff";
                ctx.beginPath();
                ctx.arc(0, 0, 1.8, 0, Math.PI * 2);
                ctx.fill();
            } else {
                ctx.fillRect(vLen/8, -vWid/2 + 1.5, vLen/4, vWid - 3);
                ctx.fillRect(-vLen/3, -vWid/2 + 1.5, vLen/6, vWid - 3);
            }

            // Rear Brake Lights
            if (trk.is_stopped || trk.speed < 0.3) {
                ctx.fillStyle = "#ef4444";
                ctx.fillRect(-vLen/2 - 2, -vWid/2 + 0.5, 2.5, 2.5);
                ctx.fillRect(-vLen/2 - 2, vWid/2 - 3, 2.5, 2.5);
            } else {
                ctx.fillStyle = "#991b1b";
                ctx.fillRect(-vLen/2 - 1, -vWid/2 + 1, 1.5, 1.5);
                ctx.fillRect(-vLen/2 - 1, vWid/2 - 2.5, 1.5, 1.5);
            }

            ctx.restore();

            // Telemetry Tag on Sampled / Lead Queued Vehicles
            if ((trk.is_stopped || trk.speed < 0.3) && trk.waiting > 0 && trk.waiting < 15) {
                ctx.font = "9px JetBrains Mono, monospace";
                ctx.fillStyle = "#f87171";
                ctx.fillText(`STOP (${Math.round(trk.waiting)}s)`, vx + 8, vy - 4);
            } else if (trk.speed >= 3.0 && trk.id.endsWith(".0")) {
                ctx.font = "9px JetBrains Mono, monospace";
                ctx.fillStyle = "rgba(148, 163, 184, 0.9)";
                ctx.fillText(`${Number(trk.speed).toFixed(1)}m/s`, vx + 8, vy - 4);
            }
        }

        // 8. The Central Traffic Signal Beacon
        let lampColor = "#ef4444";
        let glowColor = "rgba(239, 68, 68, 0.45)";
        let sigText = "ALL RED";

        if (isNSGreen) {
            lampColor = "#22c55e";
            glowColor = "rgba(34, 197, 94, 0.5)";
            sigText = "NS GREEN";
        } else if (isEWGreen) {
            lampColor = "#22c55e";
            glowColor = "rgba(34, 197, 94, 0.5)";
            sigText = "EW GREEN";
        } else if (isNSYellow || isEWYellow) {
            lampColor = "#eab308";
            glowColor = "rgba(234, 179, 8, 0.5)";
            sigText = "YELLOW";
        }

        // Pulsating beacon aura
        ctx.beginPath();
        ctx.arc(cx, cy, 20, 0, Math.PI * 2);
        ctx.fillStyle = glowColor;
        ctx.fill();

        // Metallic bezel
        ctx.beginPath();
        ctx.arc(cx, cy, 13, 0, Math.PI * 2);
        ctx.fillStyle = "#0f172a";
        ctx.fill();
        ctx.strokeStyle = "#ffffff";
        ctx.lineWidth = 1.8;
        ctx.stroke();

        // Illuminated center lamp
        ctx.beginPath();
        ctx.arc(cx, cy, 8, 0, Math.PI * 2);
        ctx.fillStyle = lampColor;
        ctx.fill();

        // Signal Tag below beacon
        ctx.font = "bold 9px JetBrains Mono, monospace";
        ctx.fillStyle = lampColor;
        ctx.textAlign = "center";
        ctx.fillText(sigText, cx, cy + 24);
        ctx.textAlign = "left";

        // 9. Approach Queue Indicators on Canvas (Req 11)
        const nQ = this.approaches.North?.queue_length ?? 0;
        const sQ = this.approaches.South?.queue_length ?? 0;
        const eQ = this.approaches.East?.queue_length ?? 0;
        const wQ = this.approaches.West?.queue_length ?? 0;

        const nWait = Math.round(this.approaches.North?.waiting_time ?? 0);
        const sWait = Math.round(this.approaches.South?.waiting_time ?? 0);
        const eWait = Math.round(this.approaches.East?.waiting_time ?? 0);
        const wWait = Math.round(this.approaches.West?.waiting_time ?? 0);

        this._drawQueueBadge(ctx, cx - halfRoad - 65, cy - stopDist - 12, "NORTH", nQ, nWait, nsColor);
        this._drawQueueBadge(ctx, cx + halfRoad + 10, cy + stopDist + 12, "SOUTH", sQ, sWait, nsColor);
        this._drawQueueBadge(ctx, cx + stopDist + 10, cy - halfRoad - 14, "EAST", eQ, eWait, ewColor);
        this._drawQueueBadge(ctx, cx - stopDist - 75, cy + halfRoad + 14, "WEST", wQ, wWait, ewColor);

        // 10. Digital Twin Top HUD
        ctx.fillStyle = "rgba(15, 23, 42, 0.85)";
        ctx.fillRect(8, 8, 290, 22);
        ctx.strokeStyle = "rgba(56, 189, 248, 0.3)";
        ctx.lineWidth = 1;
        ctx.strokeRect(8, 8, 290, 22);

        ctx.font = "10px JetBrains Mono, monospace";
        ctx.fillStyle = "#38bdf8";
        ctx.fillText(`SUMO DIGITAL TWIN • ${this.activeCount} VEHICLES (60 FPS)`, 14, 23);
    }

    _drawQueueBadge(ctx, x, y, appName, queue, waitSec, color) {
        ctx.fillStyle = "rgba(15, 23, 42, 0.85)";
        ctx.fillRect(x, y - 10, 68, 18);
        ctx.strokeStyle = color;
        ctx.lineWidth = 1;
        ctx.strokeRect(x, y - 10, 68, 18);

        ctx.font = "bold 8px JetBrains Mono, monospace";
        ctx.fillStyle = color;
        ctx.fillText(`${appName} Q:${queue}`, x + 4, y);
        ctx.font = "7px JetBrains Mono, monospace";
        ctx.fillStyle = "#94a3b8";
        ctx.fillText(`${waitSec}s`, x + 50, y);
    }
}
