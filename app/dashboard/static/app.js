async function api(path, options = {}) {
    const response = await fetch(path, options);
    if (!response.ok) {
        const text = await response.text();
        throw new Error(text);
    }
    return response.json();
}

function statusClass(status) {
    if (status === "running") return "running";
    if (status === "error") return "error";
    if (status === "stopping") return "stopping";
    return "stopped";
}

function renderScrapers(scrapers) {
    const container = document.getElementById("scraperCards");

    if (!scrapers.length) {
        container.innerHTML = `<div class="card"><h2>No scrapers configured</h2></div>`;
        return;
    }

    container.innerHTML = scrapers.map(item => `
        <div class="card">
            <h2>${item.name}</h2>

            <div class="row">
                <span class="label">Status</span>
                <span class="value badge ${statusClass(item.status)}">${item.status}</span>
            </div>

            <div class="row">
                <span class="label">Current cycle</span>
                <span class="value">${item.current_cycle_status || "-"}</span>
            </div>

            <div class="row">
                <span class="label">Last scrape</span>
                <span class="value">${item.last_scrape_time || "-"}</span>
            </div>

            <div class="row">
                <span class="label">Last Telegram send</span>
                <span class="value">${item.last_telegram_send_time || "-"}</span>
            </div>

            <div class="row">
                <span class="label">Extracted</span>
                <span class="value">${item.extracted_listings}</span>
            </div>

            <div class="row">
                <span class="label">New</span>
                <span class="value">${item.new_listings}</span>
            </div>

            <div class="row">
                <span class="label">Sent</span>
                <span class="value">${item.sent_listings}</span>
            </div>

            <div class="row">
                <span class="label">Errors</span>
                <span class="value">${item.errors_count}</span>
            </div>

            <div class="row">
                <span class="label">Cycle duration</span>
                <span class="value">${item.cycle_duration_seconds ?? "-"}s</span>
            </div>

            <div class="row">
                <span class="label">Scrape duration</span>
                <span class="value">${item.scrape_duration_seconds ?? "-"}s</span>
            </div>

            <div class="row">
                <span class="label">Memory</span>
                <span class="value">${item.memory_mb} MB</span>
            </div>

            <div class="row">
                <span class="label">Last error</span>
                <span class="value">${item.last_error || "-"}</span>
            </div>

            <div class="actions">
                <button class="start" onclick="startScraper('${item.name}')">Start</button>
                <button class="stop" onclick="stopScraper('${item.name}')">Stop</button>
            </div>
        </div>
    `).join("");
}

function renderErrors(errors) {
    const container = document.getElementById("errors");

    if (!errors.length) {
        container.innerHTML = `<div class="small">No recent errors.</div>`;
        return;
    }

    container.innerHTML = errors.map(item => `
        <div class="error-item">
            <strong>${item.scraper_name || "unknown"}</strong>
            <div>${item.error_message}</div>
            <div class="small">${item.created_at} | ${item.context}</div>
        </div>
    `).join("");
}

async function refreshScrapers() {
    const data = await api("/api/scrapers");
    renderScrapers(data.scrapers || []);
    renderErrors(data.recent_errors || []);
}

async function refreshLogs() {
    const data = await api("/api/logs?limit=300");
    const logs = document.getElementById("logs");
    logs.textContent = (data.logs || []).join("\n");
    logs.scrollTop = logs.scrollHeight;
}

async function startScraper(name) {
    await api(`/api/scrapers/${name}/start`, { method: "POST" });
    await refreshScrapers();
}

async function stopScraper(name) {
    await api(`/api/scrapers/${name}/stop`, { method: "POST" });
    await refreshScrapers();
}

async function refreshAll() {
    try {
        await Promise.all([refreshScrapers(), refreshLogs()]);
    } catch (error) {
        console.error(error);
    }
}

refreshAll();
setInterval(refreshAll, 2000);
