/* /plugins/Cabal/cabal/static/cabal/js/convergence/convergence.js */
/* Convergence — upload + ASSEMBLE front-end logic */

(function () {
    "use strict";

    const dropZone = document.getElementById("dropZone");
    const zipInput = document.getElementById("zipInput");
    const fileNameDisplay = document.getElementById("fileNameDisplay");
    const fileNameText = document.getElementById("fileNameText");
    const assembleBtn = document.getElementById("assembleBtn");
    const statusFeed = document.getElementById("statusFeed");
    const statusText = document.getElementById("statusText");
    const errorBanner = document.getElementById("errorBanner");
    const errorText = document.getElementById("errorText");
    const resultsPanel = document.getElementById("resultsPanel");
    const summaryCards = document.getElementById("summaryCards");
    const downloadAgain = document.getElementById("downloadAgain");

    let lastBlobUrl = null;
    let tickerTimer = null;

    const TICKER_MESSAGES = [
        "Calibrating hyperdrive…",
        "Massaging shipment manifests…",
        "Deduplicating the multiverse…",
        "Filtering Comic Geeks pulls…",
        "Consulting the Vanguard archives…",
        "Aligning subscriber orbits…",
        "Folding spacetime into a results zip…",
    ];

    function startTicker() {
        let i = 0;
        statusText.textContent = TICKER_MESSAGES[0];
        tickerTimer = setInterval(function () {
            i = (i + 1) % TICKER_MESSAGES.length;
            statusText.textContent = TICKER_MESSAGES[i];
        }, 2600);
    }

    function stopTicker() {
        if (tickerTimer) {
            clearInterval(tickerTimer);
            tickerTimer = null;
        }
    }

    function setFile(file) {
        if (!file) return;
        fileNameText.textContent = file.name + " (" + formatBytes(file.size) + ")";
        fileNameDisplay.classList.remove("d-none");
        assembleBtn.disabled = false;
    }

    function formatBytes(bytes) {
        if (bytes < 1024) return bytes + " B";
        if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " KB";
        return (bytes / (1024 * 1024)).toFixed(1) + " MB";
    }

    function showError(message) {
        errorText.textContent = message;
        errorBanner.classList.remove("d-none");
    }

    function clearError() {
        errorBanner.classList.add("d-none");
    }

    // ---- drop zone wiring ----
    dropZone.addEventListener("click", function () { zipInput.click(); });

    zipInput.addEventListener("change", function () {
        if (zipInput.files.length) setFile(zipInput.files[0]);
    });

    ["dragenter", "dragover"].forEach(function (evt) {
        dropZone.addEventListener(evt, function (e) {
            e.preventDefault();
            dropZone.classList.add("dragover");
        });
    });

    ["dragleave", "drop"].forEach(function (evt) {
        dropZone.addEventListener(evt, function (e) {
            e.preventDefault();
            dropZone.classList.remove("dragover");
        });
    });

    dropZone.addEventListener("drop", function (e) {
        const file = e.dataTransfer.files && e.dataTransfer.files[0];
        if (!file) return;
        // Move the dropped file into the hidden input so FormData picks it up.
        const dt = new DataTransfer();
        dt.items.add(file);
        zipInput.files = dt.files;
        setFile(file);
    });

    // ---- summary rendering ----
    function addCard(label, value) {
        const col = document.createElement("div");
        col.className = "col-6 col-md-4";
        col.innerHTML =
            '<div class="summary-card">' +
            '<div class="card-label"></div>' +
            '<div class="card-value"></div>' +
            "</div>";
        col.querySelector(".card-label").textContent = label;
        col.querySelector(".card-value").textContent = value;
        summaryCards.appendChild(col);
    }

    function renderSummary(summary) {
        summaryCards.innerHTML = "";
        const m = summary.massage || {};
        if (m.issues) addCard("Issues", m.issues.titles + " titles / " + m.issues.units + " units");
        if (m.trades) addCard("Trades", m.trades.titles + " titles / " + m.trades.units + " units");
        if (m.hardcovers) addCard("Hardcovers", m.hardcovers.titles + " titles / " + m.hardcovers.units + " units");
        if (m.posters) addCard("Posters", m.posters.titles + " titles / " + m.posters.units + " units");
        if (m.bundles) addCard("Bundles", m.bundles.titles + " titles / " + m.bundles.units + " units");

        const sp = summary.subpull || {};
        if (sp.lunar_titles !== undefined) {
            addCard("Sub pulls", sp.lunar_titles + " Lunar / " + sp.penguin_titles + " Penguin");
        }
        const sy = summary.syncroth || {};
        if (sy.combined !== undefined) {
            addCard("Syncroth IPNs", sy.combined + " (" + sy.regulars + " reg + " + sy.subs + " sub)");
        }
        const wn = summary.whatnot || {};
        if (wn.items !== undefined) {
            addCard("Whatnot CSV", wn.items + " rows / " + wn.units + " units");
        }
    }

    // ---- assemble submit ----
    document.getElementById("assembleForm").addEventListener("submit", function (e) {
        e.preventDefault();
        clearError();
        resultsPanel.classList.add("d-none");
        downloadAgain.classList.add("d-none");

        if (!zipInput.files.length) {
            showError("Pick a zip file first, captain.");
            return;
        }

        assembleBtn.disabled = true;
        statusFeed.classList.remove("d-none");
        startTicker();

        const formData = new FormData();
        formData.append("zipfile", zipInput.files[0]);
        const showDate = document.getElementById("showDate").value;
        if (showDate) formData.append("show_date", showDate);

        // Hardcoded — template tags do not render inside static .js files.
        const ASSEMBLE_URL = "/plugin/cabal/convergence/assemble/";

        fetch(ASSEMBLE_URL, {
            method: "POST",
            body: formData,
        })
            .then(function (response) {
                stopTicker();
                statusFeed.classList.add("d-none");
                assembleBtn.disabled = false;

                if (!response.ok) {
                    return response.json().catch(function () {
                        return { error: "Server returned " + response.status };
                    }).then(function (data) {
                        throw new Error(data.error || ("Server returned " + response.status));
                    });
                }

                const summaryHeader = response.headers.get("X-Convergence-Summary");
                let summary = null;
                if (summaryHeader) {
                    try {
                        summary = JSON.parse(decodeURIComponent(summaryHeader));
                    } catch (err) { /* header optional */ }
                }

                return response.blob().then(function (blob) {
                    if (lastBlobUrl) URL.revokeObjectURL(lastBlobUrl);
                    lastBlobUrl = URL.createObjectURL(blob);

                    const a = document.createElement("a");
                    a.href = lastBlobUrl;
                    a.download = "convergence_results.zip";
                    document.body.appendChild(a);
                    a.click();
                    a.remove();

                    downloadAgain.href = lastBlobUrl;
                    downloadAgain.classList.remove("d-none");

                    if (summary) renderSummary(summary);
                    resultsPanel.classList.remove("d-none");
                });
            })
            .catch(function (err) {
                stopTicker();
                statusFeed.classList.add("d-none");
                assembleBtn.disabled = false;
                showError(err.message || "Convergence failed — check the server logs.");
            });
    });
})();