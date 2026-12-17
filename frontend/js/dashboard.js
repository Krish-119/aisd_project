/**
 * Real-Time Dashboard Client Application
 * Communicates with FastAPI backend to stream live consumption, forecasts, anomalies, and optimization results.
 */

const API_BASE = window.location.origin + "/api/v1";
let currentZoneId = "ZONE_EAST_01";
let autoRefreshTimer = null;
let isOptimizationRunning = false;
let latestGridStatus = null;
let agentRunning = false;
let lastAutoOverloadKey = null;
let lastLiveRecommendation = false;

// Color palette matching dark theme
const PLOT_THEME = {
    paper_bgcolor: 'rgba(0,0,0,0)',
    plot_bgcolor: 'rgba(0,0,0,0)',
    font: { color: '#94a3b8', family: 'Segoe UI, sans-serif' },
    margin: { l: 50, r: 20, t: 30, b: 40 },
    xaxis: { gridcolor: '#334155', zerolinecolor: '#334155' },
    yaxis: { gridcolor: '#334155', zerolinecolor: '#334155' }
};

document.addEventListener("DOMContentLoaded", () => {
    initDashboard();
    setupEventListeners();
});

function setupEventListeners() {
    document.getElementById("btnRunOptimization").addEventListener("click", triggerOptimization);
    document.getElementById("btnRefreshNow").addEventListener("click", fetchDashboardData);
    document.getElementById("btnRunAgent").addEventListener("click", () => runGridAgent());
    document.getElementById("agentZone").addEventListener("change", (event) => {
        currentZoneId = event.target.value.trim() || "ZONE_EAST_01";
        event.target.value = currentZoneId;
        lastAutoOverloadKey = null;
        lastLiveRecommendation = false;
        document.getElementById("agentStatus").textContent = "Waiting for readings in this zone.";
        document.getElementById("agentMetrics").textContent = "";
        document.getElementById("agentWarnings").textContent = "";
        document.getElementById("agentActions").replaceChildren();
        document.getElementById("agentTrace").replaceChildren();
        fetchDashboardData();
    });
    
    const autoRefreshSwitch = document.getElementById("autoRefreshSwitch");
    autoRefreshSwitch.addEventListener("change", (e) => {
        if (e.target.checked) {
            startAutoRefresh();
        } else {
            stopAutoRefresh();
        }
    });
}

function initDashboard() {
    fetchDashboardData();
    startAutoRefresh();
}

function startAutoRefresh() {
    if (autoRefreshTimer) clearInterval(autoRefreshTimer);
    autoRefreshTimer = setInterval(fetchDashboardData, 3000);
}

function stopAutoRefresh() {
    if (autoRefreshTimer) {
        clearInterval(autoRefreshTimer);
        autoRefreshTimer = null;
    }
}

async function fetchDashboardData() {
    try {
        const response = await fetch(`${API_BASE}/dashboard/summary?zone_id=${currentZoneId}`);
        if (!response.ok) {
            throw new Error(`Server returned HTTP ${response.status}`);
        }
        const data = await response.json();
        updateOverviewCards(data);
        renderForecastChart(data);
        renderOptimizationChart(data.latest_optimization, data.grid_status.grid_capacity_kw);
        renderAnomaliesTable(data.recent_anomalies);
        renderLabMeasurements(data);
        renderGridStatusBanner(data.grid_status);
        latestGridStatus = data.grid_status.status;
        if (data.grid_status.status === "STALE_METER_DATA" && lastLiveRecommendation) {
            const agentStatus = document.getElementById("agentStatus");
            agentStatus.className = "alert alert-warning";
            agentStatus.textContent = "Meter readings are stale. The actions below refer to the last measured overload.";
        } else if (data.grid_status.status !== "CRITICAL_CURRENT_OVERLOAD" && lastLiveRecommendation && data.latest_reading) {
            const agentStatus = document.getElementById("agentStatus");
            agentStatus.className = "alert alert-success";
            const reading = data.latest_reading.consumption_kw;
            const shown = data.zone_id.startsWith("LAB_") ? `${(reading * 1000).toFixed(1)} W` : `${reading.toFixed(1)} kW`;
            agentStatus.textContent = `Current load is ${shown}, below capacity. The actions below refer to the last overload.`;
        }
        if (data.grid_status.status === "CRITICAL_CURRENT_OVERLOAD" && data.latest_reading) {
            const key = `${data.zone_id}:${data.latest_reading.id}`;
            if (key !== lastAutoOverloadKey && !agentRunning) {
                lastAutoOverloadKey = key;
                runGridAgent(true);
            }
        }
        document.getElementById("connectionStatus").innerHTML = '<span class="pulse-dot"></span> LIVE CONNECTED';
    } catch (err) {
        console.error("Dashboard data fetch failed:", err);
        document.getElementById("connectionStatus").innerHTML = '<span class="text-danger">⚠️ Offline / Connecting...</span>';
    }
}

function updateOverviewCards(data) {
    const reading = data.latest_reading;
    const grid = data.grid_status;
    const lab = data.zone_id.startsWith("LAB_");
    document.getElementById("optimizationSection").classList.toggle("d-none", lab);
    document.getElementById("scheduleColumn").classList.toggle("d-none", lab);
    document.getElementById("anomalyColumn").className = lab ? "col-lg-12" : "col-lg-6";
    document.getElementById("btnRunAgent").disabled = lab;
    document.getElementById("agentCapacity").disabled = lab;
    document.getElementById("demandChartTitle").textContent = lab ? "Measured Device Power (live)" : "Real-Time Electricity Consumption & XGBoost 24-Hour Forecast";
    document.getElementById("agentIntro").textContent = lab
        ? "Live measured-device readings trigger a budget alert and conditional balancing recommendation. No equipment is controlled."
        : "The assistant validates hourly history, forecasts demand, checks a load schedule, and prepares it for human review. It never controls equipment.";
    const show = (id, kw) => {
        const element = document.getElementById(id);
        element.innerText = lab ? (kw * 1000).toFixed(1) : kw.toFixed(1);
        element.parentElement.querySelector(".metric-unit").textContent = lab ? "W" : "kW";
    };
    document.getElementById("capacityTitle").textContent = lab ? "Demo Power Budget" : "Transformer Capacity";
    document.getElementById("statusTitle").textContent = lab ? "Lab Load Status" : "Substation Status";
    document.getElementById("forecastPeakTitle").textContent = lab ? "24h Forecast" : "Forecast Peak (24h)";

    // 1. Current Consumption
    if (reading) {
        show("valCurrentDemand", reading.consumption_kw);
        document.getElementById("subCurrentDemand").innerText = lab
            ? (reading.is_simulated ? "Simulated lab reading" : "Measured power from connected plugs")
            : `Voltage: ${reading.voltage_v || 230} V | PF: ${reading.power_factor || 0.95}`;
    } else {
        document.getElementById("valCurrentDemand").innerText = "--";
        document.getElementById("subCurrentDemand").innerText = "Waiting for meter reading";
    }

    // 2. Forecast Peak
    if (lab && !data.upcoming_forecasts.length) {
        document.getElementById("valForecastPeak").innerText = "--";
        document.getElementById("subForecastPeak").innerText = "Needs hourly measured history";
    } else {
        show("valForecastPeak", grid.forecast_peak_kw);
        document.getElementById("subForecastPeak").innerText = `Peak Utilization: ${grid.forecast_utilization_pct.toFixed(1)}%`;
    }

    // 3. Grid Capacity
    show("valGridCapacity", grid.grid_capacity_kw);
    document.getElementById("subGridCapacity").innerText = `Remaining Margin: ${lab ? (grid.remaining_capacity_kw * 1000).toFixed(1) + " W" : grid.remaining_capacity_kw.toFixed(1) + " kW"}`;

    // 4. Renewable Generation
    show("valSolarGen", grid.renewable_generation_kw);
    document.getElementById("subSolarGen").innerText = lab ? "No solar meter connected" : `Net Grid Load: ${grid.current_net_load_kw.toFixed(1)} kW`;

    // 5. Anomalies
    document.getElementById("valAnomaliesCount").innerText = data.total_anomalies_detected;
    document.getElementById("subAnomaliesCount").innerText = reading && reading.is_anomaly ? "🚨 Active Anomaly in progress" : "No active alert";

    // 6. Status Badge
    const statusElem = document.getElementById("gridStatusBadge");
    document.getElementById("gridStatusZone").textContent = `Zone: ${data.zone_id}`;
    statusElem.innerText = grid.status.replace(/_/g, " ");
    statusElem.className = "status-badge " + (
        grid.status === "NORMAL" ? "badge-normal" :
        grid.status === "CAUTION_HIGH_DEMAND" ? "badge-warning" : "badge-critical"
    );
}

function renderLabMeasurements(data) {
    const lab = data.zone_id.startsWith("LAB_");
    document.getElementById("labMeasurements").classList.toggle("d-none", !lab);
    if (!lab) return;
    const container = document.getElementById("labMeasurementList");
    container.replaceChildren();
    for (const reading of data.device_readings || []) {
        const item = document.createElement("div");
        item.className = "alert alert-dark border-secondary mb-0";
        item.textContent = `${reading.name}: ${reading.power_w === null ? "waiting for reading" : reading.power_w.toFixed(1) + (reading.is_simulated ? " W simulated" : " W measured")}`;
        container.appendChild(item);
    }
}

function renderGridStatusBanner(grid) {
    const bannerElem = document.getElementById("gridAlertBanner");
    if (grid.overload_warning) {
        bannerElem.style.display = "block";
        bannerElem.className = "alert alert-danger alert-banner";
        bannerElem.innerHTML = `<strong>⚠️ ${grid.zone_id.startsWith("LAB_") ? "DEMO BUDGET EXCEEDED" : "GRID OVERLOAD WARNING"}:</strong> ${grid.message}`;
    } else if (grid.status === "STALE_METER_DATA") {
        bannerElem.style.display = "block";
        bannerElem.className = "alert alert-warning alert-banner";
        bannerElem.textContent = grid.message;
    } else if (grid.status === "CAUTION_HIGH_DEMAND") {
        bannerElem.style.display = "block";
        bannerElem.className = "alert alert-warning alert-banner";
        bannerElem.innerHTML = `<strong>⚡ NOTICE:</strong> ${grid.message}`;
    } else {
        bannerElem.style.display = "none";
    }
}

function renderForecastChart(data) {
    const lab = data.zone_id.startsWith("LAB_");
    const scale = lab ? 1000 : 1;
    const history = data.recent_consumption_history || [];
    const forecasts = data.upcoming_forecasts || [];

    const histX = history.map(r => r.timestamp);
    const histY = history.map(r => r.consumption_kw * scale);

    const foreX = forecasts.map(f => f.timestamp);
    const foreY = forecasts.map(f => f.predicted_demand_kw * scale);
    const upperY = forecasts.map(f => f.upper_bound_kw * scale);
    const lowerY = forecasts.map(f => f.lower_bound_kw * scale);

    // 1. Historical Actual Trace
    const traceHistory = {
        x: histX,
        y: histY,
        name: lab ? 'Measured Power (W)' : 'Actual Consumption (kW)',
        type: 'scatter',
        mode: 'lines+markers',
        line: { color: '#38bdf8', width: 2.5 },
        marker: { size: 4 }
    };

    // 2. Upper Bound
    const traceUpper = {
        x: foreX,
        y: upperY,
        name: 'Upper Bound (95%)',
        type: 'scatter',
        mode: 'lines',
        line: { color: 'rgba(168, 85, 247, 0.2)', width: 0 },
        showlegend: false
    };

    // 3. Lower Bound (fills area to upper)
    const traceLower = {
        x: foreX,
        y: lowerY,
        name: 'Uncertainty Interval',
        type: 'scatter',
        mode: 'lines',
        fill: 'tonexty',
        fillcolor: 'rgba(168, 85, 247, 0.15)',
        line: { color: 'rgba(168, 85, 247, 0.2)', width: 0 }
    };

    // 4. Forecast Mean Line
    const traceForecast = {
        x: foreX,
        y: foreY,
        name: 'XGBoost 24h Forecast (kW)',
        type: 'scatter',
        mode: 'lines+markers',
        line: { color: '#a855f7', width: 2.5, dash: 'dash' },
        marker: { size: 5 }
    };

    const layout = {
        ...PLOT_THEME,
        title: false,
        height: 340,
        legend: { orientation: 'h', y: -0.2, x: 0.1 },
        yaxis: { ...PLOT_THEME.yaxis, title: lab ? 'Measured Power (W)' : 'Power Demand (kW)' },
        xaxis: { ...PLOT_THEME.xaxis, title: 'Time' }
    };

    Plotly.react('chartDemandForecast', [traceHistory, traceUpper, traceLower, traceForecast], layout, { responsive: true, displayModeBar: false });
}

function renderOptimizationChart(opt, capacityKw) {
    if (!opt || !opt.original_load_curve) return;

    const hours = Array.from({ length: opt.original_load_curve.length }, (_, i) => `Hour ${i}:00`);

    // 1. Original Unoptimized Curve
    const traceOriginal = {
        x: hours,
        y: opt.original_load_curve,
        name: 'Original Demand Profile',
        type: 'scatter',
        mode: 'lines+markers',
        line: { color: '#f43f5e', width: 2.5, dash: 'dot' },
        marker: { size: 4 }
    };

    // 2. PuLP Optimized Curve
    const traceOptimized = {
        x: hours,
        y: opt.optimized_load_curve,
        name: 'PuLP Optimized Profile (Peak-Shaved)',
        type: 'scatter',
        mode: 'lines+markers',
        line: { color: '#10b981', width: 3 },
        marker: { size: 5 }
    };

    // 3. Transformer Capacity Threshold Line
    const traceCapacity = {
        x: hours,
        y: Array(hours.length).fill(capacityKw || 600.0),
        name: 'Transformer Rated Capacity',
        type: 'scatter',
        mode: 'lines',
        line: { color: '#f59e0b', width: 2, dash: 'dash' }
    };

    const layout = {
        ...PLOT_THEME,
        height: 340,
        legend: { orientation: 'h', y: -0.2, x: 0.1 },
        yaxis: { ...PLOT_THEME.yaxis, title: 'Demand (kW)' },
        xaxis: { ...PLOT_THEME.xaxis, title: 'Schedule Horizon' }
    };

    Plotly.react('chartOptimizationComparison', [traceOriginal, traceOptimized, traceCapacity], layout, { responsive: true, displayModeBar: false });

    // Update optimization stat labels
    document.getElementById("optOriginalPeak").innerText = `${opt.original_peak_kw.toFixed(1)} kW`;
    document.getElementById("optOptimizedPeak").innerText = `${opt.optimized_peak_kw.toFixed(1)} kW`;
    document.getElementById("optPeakReduction").innerText = `${opt.peak_reduction_kw.toFixed(1)} kW (${opt.peak_reduction_pct.toFixed(1)}%)`;
    document.getElementById("optCostSavings").innerText = `$${(opt.cost_savings_usd || 0).toFixed(2)} (${(opt.cost_savings_pct || 0).toFixed(1)}%)`;
    
    const badgeFeasible = document.getElementById("optFeasibilityBadge");
    if (opt.is_feasible) {
        badgeFeasible.innerText = "OPTIMAL & FEASIBLE";
        badgeFeasible.className = "badge bg-success";
    } else {
        badgeFeasible.innerText = "INFEASIBLE CAPACITY";
        badgeFeasible.className = "badge bg-danger";
    }

    renderRescheduledDevicesTable(opt.rescheduled_devices || []);
}

function renderRescheduledDevicesTable(devices) {
    const tbody = document.getElementById("tableRescheduledDevices");
    if (!devices || devices.length === 0) {
        tbody.innerHTML = '<tr><td colspan="5" class="text-center text-muted">No flexible devices scheduled yet.</td></tr>';
        return;
    }

    tbody.innerHTML = devices.map(d => {
        const origStr = d.original_hours.map(h => `${h}:00`).join(", ");
        const optStr = d.optimized_hours.map(h => `${h}:00`).join(", ");
        const badge = d.is_shifted
            ? '<span class="badge bg-primary">Shifted to Valley</span>'
            : '<span class="badge bg-secondary">Unchanged</span>';

        return `
            <tr>
                <td><strong>${d.name}</strong></td>
                <td>${d.power_kw.toFixed(1)} kW</td>
                <td><small class="text-muted">${origStr || 'N/A'}</small></td>
                <td><small class="text-info">${optStr || 'N/A'}</small></td>
                <td>${badge}</td>
            </tr>
        `;
    }).join("");
}

function renderAnomaliesTable(anomalies) {
    const tbody = document.getElementById("tableAnomalies");
    if (!anomalies || anomalies.length === 0) {
        tbody.innerHTML = '<tr><td colspan="5" class="text-center text-muted py-3">No abnormal readings recorded. Grid operating normally.</td></tr>';
        return;
    }

    tbody.innerHTML = anomalies.map(a => {
        const dt = new Date(a.timestamp);
        const timeStr = dt.toLocaleTimeString();
        const badgeClass = a.severity === "HIGH" ? "badge bg-danger" : a.severity === "MEDIUM" ? "badge bg-warning text-dark" : "badge bg-info";

        return `
            <tr>
                <td><small class="text-muted">${timeStr}</small></td>
                <td><strong>${currentZoneId.startsWith("LAB_") ? (a.consumption_kw * 1000).toFixed(1) + " W" : a.consumption_kw.toFixed(1) + " kW"}</strong></td>
                <td>${a.anomaly_score.toFixed(2)}</td>
                <td><span class="${badgeClass}">${a.severity}</span></td>
                <td><small>${a.details || 'Out-of-pattern consumption'}</small></td>
            </tr>
        `;
    }).join("");
}

async function triggerOptimization() {
    if (isOptimizationRunning) return;
    const btn = document.getElementById("btnRunOptimization");
    btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span> Solving PuLP MILP...';
    btn.disabled = true;
    isOptimizationRunning = true;

    try {
        const response = await fetch(`${API_BASE}/optimization/run`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                zone_id: currentZoneId,
                horizon_hours: 24,
                grid_capacity_kw: 600.0,
                use_time_of_use_rates: true
            })
        });

        if (!response.ok) {
            throw new Error(`Optimization error HTTP ${response.status}`);
        }

        const result = await response.json();
        lastLiveRecommendation = live && result.status === "awaiting_approval";
        renderOptimizationChart(result, 600.0);
        await fetchDashboardData();
    } catch (err) {
        alert("Failed to run optimization: " + err.message);
    } finally {
        btn.innerHTML = '⚡ Run Load Optimization';
        btn.disabled = false;
        isOptimizationRunning = false;
    }
}

async function runGridAgent(live = latestGridStatus === "CRITICAL_CURRENT_OVERLOAD") {
    if (agentRunning) return;
    agentRunning = true;
    const button = document.getElementById("btnRunAgent");
    const status = document.getElementById("agentStatus");
    const metrics = document.getElementById("agentMetrics");
    const warnings = document.getElementById("agentWarnings");
    const actions = document.getElementById("agentActions");
    const trace = document.getElementById("agentTrace");
    button.disabled = true;
    status.className = "alert alert-info";
    status.textContent = live ? "Checking live overload and flexible loads..." : "Checking readings, forecast, and schedule...";
    metrics.textContent = "";
    warnings.textContent = "";
    actions.replaceChildren();
    trace.replaceChildren();
    try {
        const capacityText = document.getElementById("agentCapacity").value.trim();
        const capacity = capacityText ? Number(capacityText) : null;
        if (capacityText && (!Number.isFinite(capacity) || capacity <= 0)) throw new Error("Enter a positive capacity in kW.");
        const response = await fetch(`${API_BASE}/agent/${live ? "live-overload" : "recommendation"}`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ zone_id: currentZoneId, grid_capacity_kw: capacity })
        });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const result = await response.json();
        status.className = result.status === "awaiting_approval"
            ? "alert alert-warning" : "alert alert-secondary";
        status.textContent = result.status === "awaiting_approval"
            ? (live ? "Live overload detected. Review balancing actions; operator approval required." : "Awaiting human approval. Review the recommendation before any operational use.")
            : `Workflow blocked: ${result.reason}`;
        if (live && result.required_reduction_kw !== undefined) {
            const lab = result.zone_id.startsWith("LAB_");
            const power = (kw) => lab ? `${(kw * 1000).toFixed(1)} W` : `${kw} kW`;
            metrics.textContent = `Current load: ${power(result.current_load_kw)}; capacity: ${power(result.capacity_kw)}; required reduction: ${power(result.required_reduction_kw)}. Configured candidate power: ${power(result.candidate_power_kw)}. `;
        }
        if (result.demand_shift) {
            metrics.textContent = `Demand pattern: ${result.demand_shift.status.replace(/_/g, " ")} (${result.demand_shift.average_change_pct}% versus the same hours yesterday). `;
        }
        if (result.optimization) {
            const opt = result.optimization;
            metrics.textContent += `Proposed peak: ${opt.optimized_peak_kw} kW; estimated reduction: ${opt.peak_reduction_kw} kW; preparation time: ${result.duration_ms} ms. Device source: ${result.device_source}.`;
        }
        warnings.textContent = (result.warnings || []).join(" ");
        for (const next of result.action_plan?.actions || []) {
            const item = document.createElement("li");
            item.textContent = `${next.action}${next.requires_human ? " (human review)" : ""}`;
            actions.appendChild(item);
        }
        for (const step of result.trace || []) {
            const item = document.createElement("li");
            item.textContent = `${step.step}: ${step.result}`;
            trace.appendChild(item);
        }
    } catch (error) {
        status.className = "alert alert-danger";
        status.textContent = `Unable to prepare recommendation: ${error.message}`;
    } finally {
        button.disabled = false;
        agentRunning = false;
    }
}
