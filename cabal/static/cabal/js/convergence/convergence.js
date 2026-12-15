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

    const skippedTableBody = document.getElementById("skippedTableBody");
    const quantifyResults = document.getElementById("quantifyResults");
    const quantifyResultList = document.getElementById("quantifyResultList");
    const sendToQuantifyBtn = document.getElementById("sendToQuantifyBtn");

    let lastBlobUrl = null;
    let tickerTimer = null;
    let skippedModal = null;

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
        const vg = summary.vanguard || {};
        if (vg.pdf) {
            addCard("Vanguard PDF", vg.items + " items / " + vg.sub_pulls + " sub pulls");
        }

        // Dropped items (zero stock / not found / sub-pulled) — surface them, don't hide them.
        const skipped = wn.skipped || [];
        if (skipped.length) {
            populateSkippedModal(skipped);
            const needsFix = skipped.filter(function (e) { return e.reason !== "sub_pulled"; }).length;
            const subPulled = skipped.length - needsFix;
            let valueText = needsFix + " to fix";
            if (subPulled) valueText += " · " + subPulled + " sub-pulled";
            const col = document.createElement("div");
            col.className = "col-6 col-md-4";
            col.innerHTML =
                '<div class="summary-card summary-card-warning" role="button" tabindex="0">' +
                '<div class="card-label"><i class="bi bi-exclamation-triangle-fill me-1"></i>Dropped items</div>' +
                '<div class="card-value">' + valueText + "</div>" +
                "</div>";
            col.addEventListener("click", openSkippedModal);
            col.addEventListener("keydown", function (e) {
                if (e.key === "Enter" || e.key === " ") { e.preventDefault(); openSkippedModal(); }
            });
            summaryCards.appendChild(col);
        }
    }

    // ---- dropped items modal ----
    function populateSkippedModal(skipped) {
        skippedTableBody.innerHTML = "";
        quantifyResults.classList.add("d-none");
        quantifyResultList.innerHTML = "";
        sendToQuantifyBtn.disabled = false;

        // Actionable drops first; sub-pulled removals are informational.
        const order = { zero_stock: 0, not_found: 1 };
        const sorted = skipped.slice().sort(function (a, b) {
            return (order[a.reason] !== undefined ? order[a.reason] : 2)
                 - (order[b.reason] !== undefined ? order[b.reason] : 2);
        });

        sorted.forEach(function (entry, idx) {
            const tr = document.createElement("tr");

            const tdIpn = document.createElement("td");
            tdIpn.className = "font-monospace small";
            tdIpn.textContent = entry.ipn || "?";

            const tdReason = document.createElement("td");
            const badge = document.createElement("span");
            if (entry.reason === "sub_pulled") {
                badge.className = "badge bg-info";
                badge.textContent = "sub pull";
            } else if (entry.reason === "zero_stock") {
                badge.className = "badge bg-warning text-dark";
                badge.textContent = "zero stock";
            } else {
                badge.className = "badge bg-danger";
                badge.textContent = entry.reason || "dropped";
            }
            tdReason.appendChild(badge);

            const tdDetail = document.createElement("td");
            tdDetail.className = "small text-secondary";
            tdDetail.textContent = entry.detail || "";

            const tdQty = document.createElement("td");
            const input = document.createElement("input");
            input.type = "number";
            input.min = "0";
            input.step = "1";
            input.className = "form-control form-control-sm cosmic-input skipped-qty";
            input.dataset.index = String(idx);
            if (entry.reason === "not_found" || entry.reason === "sub_pulled") {
                input.placeholder = "—";
                input.disabled = true; // nothing to fix: no Part, or stock went to a sub box on purpose
            }
            if (entry.reason === "sub_pulled") {
                tr.classList.add("skipped-row-info");
            }
            tdQty.appendChild(input);

            tr.appendChild(tdIpn);
            tr.appendChild(tdReason);
            tr.appendChild(tdDetail);
            tr.appendChild(tdQty);
            skippedTableBody.appendChild(tr);
        });
    }

    function openSkippedModal() {
        if (!skippedModal && window.bootstrap) {
            skippedModal = new bootstrap.Modal(document.getElementById("skippedModal"));
        }
        if (skippedModal) skippedModal.show();
    }

    function getCSRFToken() {
        const input = document.querySelector('#assembleForm [name="csrfmiddlewaretoken"]');
        return input ? input.value : "";
    }

    sendToQuantifyBtn.addEventListener("click", function () {
        const items = [];
        skippedTableBody.querySelectorAll(".skipped-qty").forEach(function (input) {
            if (input.disabled || input.value === "") return;
            const qty = parseInt(input.value, 10);
            if (!Number.isFinite(qty) || qty < 0) return;
            const row = skippedTableBody.querySelectorAll("tr")[parseInt(input.dataset.index, 10)];
            const ipn = row ? row.querySelector("td").textContent.trim() : "";
            if (ipn) items.push({ ipn: ipn, qty: qty });
        });

        if (!items.length) {
            quantifyResults.classList.remove("d-none");
            quantifyResultList.innerHTML =
                '<li class="text-warning"><i class="bi bi-exclamation-circle me-1"></i>Enter a quantity on at least one row first.</li>';
            return;
        }

        sendToQuantifyBtn.disabled = true;
        quantifyResults.classList.remove("d-none");
        quantifyResultList.innerHTML =
            '<li class="text-secondary"><i class="bi bi-arrow-repeat me-1"></i>Warping to Quantify…</li>';

        fetch("/plugin/cabal/convergence/quantify-skipped/", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                "X-CSRFToken": getCSRFToken(),
            },
            body: JSON.stringify({ items: items }),
        })
            .then(function (response) {
                return response.json().catch(function () {
                    throw new Error("Server returned " + response.status);
                }).then(function (data) {
                    if (!response.ok) throw new Error(data.error || ("Server returned " + response.status));
                    return data;
                });
            })
            .then(function (result) {
                renderQuantifyResults(result);
            })
            .catch(function (err) {
                quantifyResultList.innerHTML =
                    '<li class="text-danger"><i class="bi bi-x-circle me-1"></i>' +
                    escapeHtml(err.message || "Quantify handoff failed") + "</li>";
            })
            .finally(function () {
                sendToQuantifyBtn.disabled = false;
            });
    });

    function renderQuantifyResults(result) {
        quantifyResultList.innerHTML = "";

        (result.preview_logs || []).forEach(function (log) {
            const li = document.createElement("li");
            if (log.action === "UPDATE") {
                li.innerHTML = '<i class="bi bi-arrow-repeat me-1 text-info"></i>';
            } else {
                li.innerHTML = '<i class="bi bi-plus-circle me-1 text-success"></i>';
            }
            const strong = document.createElement("strong");
            strong.className = "font-monospace";
            strong.textContent = log.ipn;
            li.appendChild(strong);
            li.appendChild(document.createTextNode(
                " — " + log.action + ": " + log.old_qty + " → " + log.new_qty
            ));
            quantifyResultList.appendChild(li);
        });

        (result.errors || []).forEach(function (msg) {
            const li = document.createElement("li");
            li.className = "text-warning";
            li.innerHTML = '<i class="bi bi-exclamation-circle me-1"></i>';
            li.appendChild(document.createTextNode(msg));
            quantifyResultList.appendChild(li);
        });

        const summaryLi = document.createElement("li");
        summaryLi.className = "mt-2 text-secondary";
        summaryLi.textContent =
            "Updated " + (result.updated_count || 0) + ", created " + (result.created_count || 0) +
            ". Re-run Convergence to pick up the new stock.";
        quantifyResultList.appendChild(summaryLi);
    }

    function escapeHtml(text) {
        const div = document.createElement("div");
        div.textContent = text;
        return div.innerHTML;
    }

    // ---- drawer toggle ----
    const drawerToggleBtn = document.getElementById("drawerToggleBtn");
    const pipelineDrawer = document.getElementById("pipelineDrawer");
    const drawerCloseBtn = document.getElementById("drawerCloseBtn");
    
    // Toggle drawer visibility
    function toggleDrawer() {
        if (pipelineDrawer.classList.contains("d-none")) {
            pipelineDrawer.classList.remove("d-none");
            pipelineDrawer.classList.add("open");
            drawerToggleBtn.innerHTML = "<i class=\"bi bi-x-circle me-2\"></i>Hide Pipeline Steps";
        } else {
            pipelineDrawer.classList.add("d-none");
            pipelineDrawer.classList.remove("open");
            drawerToggleBtn.innerHTML = "<i class=\"bi bi-gear me-2\"></i>Configure Pipeline Steps";
        }
    }

    // Event listeners for drawer toggle and close
    drawerToggleBtn.addEventListener("click", toggleDrawer);
    drawerCloseBtn.addEventListener("click", toggleDrawer);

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

        // Get selected pipeline steps
        const massagerChecked = document.getElementById("massagerToggle").checked;
        const subpullsChecked = document.getElementById("subpullsToggle").checked;
        const syncrothChecked = document.getElementById("syncrothToggle").checked;
        
        formData.append("run_massager", massagerChecked);
        formData.append("run_subpulls", subpullsChecked);
        formData.append("run_syncroth", syncrothChecked);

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