// /plugins/Cabal/cabal/static/cabal/js/nexus/_batch_processor.js

class InvenTreeBatchProcessor {
    constructor(options = {}) {
        this.delayMs = options.delayMs || 1200; 
        this.isProcessing = false;
        this.shouldStop = false;
        
        const dryRunToggle = document.getElementById("dryRunToggle");
        this.dryRun = dryRunToggle !== null ? dryRunToggle.checked : (options.dryRun ?? true);

        const skipFallbackToggle = document.getElementById("skipFallbackToggle");
        this.skipFallbacks = skipFallbackToggle !== null ? skipFallbackToggle.checked : false;
        
        this.successfulEntries = [];
        this.failedEntries = [];
        this.variantFallbackEntries = [];
    }

    async startBatch(rows) {
        console.group(`📦 [Nexus Batch Processor] Starting Batch`);
        // console.log('startBatch', rows)
        // console.log('startBatch:window.isPenguinFile', window.isPenguinFile)

        this.isProcessing = true;
        this.shouldStop = false;
        this.successfulEntries = [];
        this.failedEntries = [];
        this.variantFallbackEntries = [];

        const dryRunToggle = document.getElementById("dryRunToggle");
        if (dryRunToggle !== null) {
            this.dryRun = dryRunToggle.checked;
        }

        const skipFallbackToggle = document.getElementById("skipFallbackToggle");
        if (skipFallbackToggle !== null) {
            this.skipFallbacks = skipFallbackToggle.checked;
        }

        const progressContainer = document.getElementById("batchProgressContainer");
        const progressBar = document.getElementById("batchProgressBar");

        // Always show the progress bar now
        if (progressContainer) {
            progressContainer.style.display = "block";

            if (progressBar) {
                progressBar.style.width = "0%";
                progressBar.textContent = "0%";
            }
        }

        const loop_length = rows.length;
        const modeLabel = this.dryRun ? "🧪 [DRY RUN MODE]" : "⚡ [LIVE WRITE MODE]";

        this.logToUI(`Starting batch run for ${loop_length} rows in ${modeLabel}...`);

        for (let index = 0; index < loop_length; index++) { 
            if (this.shouldStop) {
                this.logToUI("\n⚠️ Batch processing stopped by user.");
                break;
            }

            const row = rows[index];
            
            // Safely resolve Title, UPC, Qty, Retail, and Discounted Price handling casing variations and array fallbacks
            const title = String(row.Title ?? row.title ?? row["Title"] ?? (Array.isArray(row) ? row[0] : "")).trim();
            const upc = String(row.UPC ?? row.upc ?? row["UPC"] ?? row["Barcode"] ?? (Array.isArray(row) ? row[1] : "")).trim();
            const rowId = index + 1;

            this.logToUI(`\n--------------------------------------------------`);
            this.logToUI(`[${rowId}/${rows.length}] Processing: "${title}" (UPC: ${upc || 'N/A'})`);
            
            const rawRowString = typeof row === 'object' ? JSON.stringify(row) : String(row);
            this.logToUI(`Evaluating Row Data: ${rawRowString}`);
            // console.log(`🔍 [Row ${rowId} Raw Data Dump]:`, row);

            try {
                // if (this.dryRun) { this.logToUI(`🔍 [DEBUG] Sending Metron lookup query -> Barcode: "${upc}", Title: "${title}"`); }

                const lookupResult = await Cabal.performSpectacleLookup(upc, title);

                if (!lookupResult || !lookupResult.success) {
                    const failReason = lookupResult?.error || lookupResult?.message || "Lookup failed: No matching comic found on Metron.";
                    if (this.dryRun) { this.logToUI(`❌ [DEBUG] Metron lookup returned failure: ${JSON.stringify(lookupResult, null, 2)}`); }
                    this.recordFailure(rowId, row, failReason);
                    await Cabal.sleep(this.delayMs);
                    this.updateProgress(index + 1, loop_length, progressBar);
                    continue;
                }

                // if (this.dryRun) { this.logToUI(`✅ [DEBUG] Metron lookup successful. Raw comic data:\n${JSON.stringify(lookupResult.comic_data, null, 2)}`); }

                const resolvedComic = lookupResult.comic_data || {};
                const resolvedTitle = String(resolvedComic.title || title || "").trim();

                // --- VARIANT FALLBACK DETECTION (unique variant data check) ---
                // All variants of an issue share the anchor's metron_id, so that field can't tell us
                // whether we got unique variant data. The reliable signal is membership in the
                // `variants` array: if this row's own UPC has no entry there, Metron has no record of
                // this cover and Spectacle fell back to anchor/Cover A data (e.g., Absolute Wonder
                // Woman #27 Cover D — empty variant label, Cover A price & image).
                const variantsList = Array.isArray(lookupResult.variants) ? lookupResult.variants : [];
                let expectedCoverLetter = getVariantLetterFromUPC(upc);
                if (upc && upc.length === 17 && upc.endsWith("21") && !expectedCoverLetter) {
                    expectedCoverLetter = "B";
                }

                const normalizedRowUpc = String(upc).replace(/\D/g, "");
                const hasUniqueVariantEntry = variantsList.some(v => String(v.upc || "").replace(/\D/g, "") === normalizedRowUpc);

                if (expectedCoverLetter && !hasUniqueVariantEntry) {
                    // Track for the companion variant-fallback report (drops next to the batch report).
                    const fallbackEntry = {
                        rowId,
                        row,
                        title,
                        upc,
                        coverLetter: `Cover ${expectedCoverLetter}`,
                        reason: "No unique entry in Metron variants list — Spectacle returned anchor/Cover A data (empty variant label, Cover A price & image).",
                        resolutionStatus: "Pending"
                    };
                    this.variantFallbackEntries.push(fallbackEntry);

                    // Skip-fallbacks mode: no modal, no ingest — just log it for the second pass.
                    if (this.skipFallbacks) {
                        fallbackEntry.resolutionStatus = "Skipped (skip-fallbacks mode — not ingested)";
                        this.logToUI(`⏭️ [SKIPPED] Row ${rowId}: UPC ...${normalizedRowUpc.slice(-5)} (Cover ${expectedCoverLetter}) has no unique variant data. Not ingested — written to the Variant Fallback report for a second pass.`);
                        await Cabal.sleep(this.delayMs);
                        this.updateProgress(index + 1, loop_length, progressBar);
                        continue;
                    }

                    this.logToUI(`⚠️ [WARNING] Variant fallback detected for row ${rowId}: UPC ...${normalizedRowUpc.slice(-5)} (Cover ${expectedCoverLetter}) has no unique entry in the Metron variants list — Spectacle returned anchor/Cover A data. Pausing batch — review & submit in the Spectacle Edit modal to continue.`);

                    const modalResult = await this.pauseForVariantFallback(rowId, lookupResult, row, upc);

                    if (!modalResult || !modalResult.created) {
                        fallbackEntry.resolutionStatus = "Skipped (modal dismissed — batch aborted)";
                        this.logToUI(`⚠️ [WARNING] Modal closed without submission for row ${rowId}. Aborting batch.`);
                        this.shouldStop = true;
                        break;
                    }

                    fallbackEntry.resolutionStatus = `Submitted via modal (Part PK: ${modalResult.partPk ?? "n/a"})`;

                    // Row was manually ingested via the modal — record it and skip auto payload creation.
                    const modalPayload = this.buildPayloadFromModalFields(lookupResult);
                    this.recordSuccess(rowId, title, upc, modalPayload, modalResult.partPk);

                    await Cabal.sleep(this.delayMs);
                    this.updateProgress(index + 1, loop_length, progressBar);
                    continue;
                }

                if (resolvedTitle.length > 100) {
                    this.logToUI(`⚠️ [WARNING] Resolved title length (${resolvedTitle.length} chars) exceeds 100 character limit. Pausing batch for user review.`);
                    
                    const updatedTitle = await this.promptForLongTitle(rowId, resolvedTitle);
                    
                    if (updatedTitle === null) {
                        this.logToUI(`⚠️ [WARNING] User skipped or cancelled title prompt for row ${rowId}. Aborting batch.`);
                        this.shouldStop = true;
                        break;
                    }

                    resolvedComic.title = updatedTitle;
                    if (this.dryRun) { this.logToUI(`✏️ [DEBUG] Continuing batch with updated title: "${updatedTitle}"`); }
                }

                const payload = Cabal.buildInvenTreePayload(row, lookupResult);
                
                // --- DISCOUNTED PRICE & QUANTITY EVALUATION & ADJUSTMENT ---
                // Penguin files carry no discounted-price data, and rows with an
                // empty/undefined value have nothing to evaluate — skip the check
                // entirely in both cases instead of prompting.
                const rawRowDiscounted = row.discounted_price !== undefined ? row.discounted_price : row["Discounted Price"];
                const hasDiscountedPriceData = !window.isPenguinFile &&
                    rawRowDiscounted !== undefined && rawRowDiscounted !== null && String(rawRowDiscounted).trim() !== "";

                if (hasDiscountedPriceData && payload && payload.pricing && payload.stock) {
                    const rawDiscountedPrice = payload.pricing.discounted_price;
                    const discountedPriceNum = parseFloat(rawDiscountedPrice);
                    const quantityNum = parseInt(payload.stock.quantity, 10);

                    if (!isNaN(discountedPriceNum) && !isNaN(quantityNum) && discountedPriceNum === quantityNum) {
                        this.logToUI(`⚠️ [WARNING] Discounted price matches quantity (${discountedPriceNum}) for row ${rowId}. Pausing batch for user review.`);

                        const promptResult = await this.promptForPriceAdjustment(rowId, resolvedTitle, upc, discountedPriceNum, quantityNum);

                        if (promptResult === null) {
                            this.logToUI(`⚠️ [WARNING] User skipped or cancelled price/details adjustment prompt for row ${rowId}. Aborting batch.`);
                            this.shouldStop = true;
                            break;
                        }

                        // Apply updates to payload and local scope variables
                        resolvedComic.title = promptResult.title;
                        payload.part.name = promptResult.title;
                        
                        if (payload.metadata) {
                            payload.metadata.title = promptResult.title;
                        }

                        payload.part.barcode = promptResult.upc;
                        payload.pricing.discounted_price = parseFloat(promptResult.price).toFixed(2);

                        if (this.dryRun) { 
                            this.logToUI(`🧮 [DEBUG] Continuing batch with user-adjusted values -> Title: "${promptResult.title}", UPC: "${promptResult.upc}", Price: ${payload.pricing.discounted_price}`); 
                        }
                    }
                }

                // if (this.dryRun) { this.logToUI(`📦 [DEBUG] Constructed InvenTree payload:\n${JSON.stringify(payload, null, 2)}`); }

                const result = await Cabal.createInvenTreePartAndStock(payload, this.dryRun, this.logToUI);

                if (result && result.success) {
                    if (this.dryRun) {
                        // this.logToUI(`🎉 [DEBUG] InvenTree write successful response:\n${JSON.stringify(result, null, 2)}`);
                        this.logToUI(`🎉 [DEBUG] InvenTree write successful`);
                    }

                    this.recordSuccess(rowId, title, upc, payload, result.data?.part?.pk);
                } else {
                    if (this.dryRun) { this.logToUI(`❌ [DEBUG] InvenTree write failed response:\n${JSON.stringify(result, null, 2)}`); }

                    this.recordFailure(rowId, row, `InvenTree API Error: ${result?.message || 'Failed to create part'}`);
                }

            } catch (err) {
                if (this.dryRun) { this.logToUI(`💥 [DEBUG] Unexpected Exception caught at Row ${rowId}:\nStack: ${err.stack || err.message}`); }

                this.recordFailure(rowId, row, `Unexpected Script Error: ${err.message}`);
            }

            // console.log('Cabal.sleep', Cabal.sleep);

            await Cabal.sleep(this.delayMs);
            this.updateProgress(index + 1, loop_length, progressBar);
        }

        this.isProcessing = false;
        this.printSummary();
        this.exportBatchReportToExcel();
        this.exportVariantFallbackReportToExcel();
        await this.finalizeProgress(progressBar, progressContainer);

        console.groupEnd();
    }

    /**
     * Opens the existing Spectacle Edit & Ingest Inventory modal (#comicScannerModal),
     * populated with the (fallback-affected) lookup data, and halts until the user
     * clicks its submit button and the part is successfully created.
     *
     * Resolves { created: true, partPk } on successful modal submission,
     * or null if the modal was dismissed without submitting.
     */
    pauseForVariantFallback(rowId, lookupResult, row, upc) {
        return new Promise((resolve) => {
            const modalEl = document.getElementById('comicScannerModal');
            if (!modalEl || typeof bootstrap === 'undefined') {
                this.logToUI(`❌ [ERROR] Cannot pause for row ${rowId}: Spectacle Edit modal not found on page.`);
                resolve(null);
                return;
            }

            if (!scannerModal) {
                scannerModal = new bootstrap.Modal(modalEl);
            }

            loadModalWithData(lookupResult, row, upc);
            scannerModal.show();

            let settled = false;
            const cleanup = (resultObj) => {
                if (settled) return;
                settled = true;
                document.removeEventListener('nexusInvenTreePartCreated', onCreated);
                modalEl.removeEventListener('hidden.bs.modal', onHide);
                resolve(resultObj);
            };

            const onCreated = (e) => {
                cleanup({ created: true, partPk: e.detail?.partPk ?? null });
                // Close the modal so the halted batch visibly resumes after submission.
                // Safe w.r.t. onHide: `settled` is already true, so it's a no-op.
                try { scannerModal.hide(); } catch (_) {}
            };
            const onHide = () => cleanup(null); // User dismissed the modal without submitting

            document.addEventListener('nexusInvenTreePartCreated', onCreated);
            modalEl.addEventListener('hidden.bs.modal', onHide);
        });
    }

    /**
     * Builds a report-shaped payload from the live modal field values so rows
     * ingested via the halted-modal path still appear correctly in the Excel export.
     */
    buildPayloadFromModalFields(lookupResult) {
        const val = (id) => document.getElementById(id)?.value?.trim() || "";
        const comic = lookupResult?.comic_data || {};

        const partName = document.getElementById('combined_title_preview')?.textContent.trim() || val('edit_title');

        // Variant resolution for the halted-modal path: prefer what the user typed in the
        // modal's Variant Name field, then Metron data, then derive from the combined title
        // (e.g. "... - Cover D Fabrizio De Tommaso Variant"), and finally fall back to the
        // UPC extension letter. Fallback rows (Cover D) have an empty comic.variant.
        let variant = val('edit_variant') || comic.variant || "";
        if (!variant) {
            const coverMatch = partName.match(/[-\u2013\u2014]\s*Cover\s+([A-Z])\b(.*)$/i);
            if (coverMatch) {
                variant = `Cover ${coverMatch[1].toUpperCase()}` + (coverMatch[2] ? ` ${coverMatch[2].trim()}` : "");
            } else {
                const letter = getVariantLetterFromUPC(val('edit_upc'));
                if (letter) variant = `Cover ${letter} Variant`;
            }
        }

        return {
            part: {
                name: partName,
                IPN: val('edit_ipn'),
                barcode: val('edit_upc')
            },
            pricing: {
                retail_price: val('edit_price'),
                discounted_price: val('edit_discounted_price')
            },
            stock: {
                quantity: parseInt(val('edit_qty'), 10) || 1
            },
            metadata: {
                publisher: comic.publisher || "Unknown Publisher",
                series: comic.series || "",
                issue: comic.issue || "",
                variant,
                store_date: comic.store_date || "",
                metron_id: comic.metron_id || ""
            }
        };
    }

    promptForLongTitle(rowId, currentTitle) {
        return new Promise((resolve) => {
            const existingOverlay = document.getElementById("nexusTitlePromptOverlay");
            if (existingOverlay) existingOverlay.remove();

            const overlay = document.createElement("div");
            overlay.id = "nexusTitlePromptOverlay";
            overlay.style.cssText = `
                position: fixed; top: 0; left: 0; width: 100vw; height: 100vh;
                background: rgba(0, 0, 0, 0.6); z-index: 99999;
                display: flex; align-items: center; justify-content: center;
                font-family: inherit;
            `;

            const dialog = document.createElement("div");
            dialog.style.cssText = `
                background: #1e1e1e; color: #f1f1f1; padding: 24px; border-radius: 8px;
                width: 500px; max-width: 90%; box-shadow: 0 4px 20px rgba(0,0,0,0.5);
                border: 1px solid #333;
            `;

            dialog.innerHTML = `
                <h3 style="margin-top: 0; color: #ffc107;">⚠️ Long Title Detected (Row ${rowId})</h3>
                <p style="font-size: 14px; color: #bbb; margin-bottom: 12px;">
                    The resolved comic issue title is <strong>${currentTitle.length} characters</strong> long (exceeds the 100-character limit). Please review and edit the title below before continuing:
                </p>
                <div style="margin-bottom: 16px;">
                    <input type="text" id="nexusLongTitleInput" value="${currentTitle.replace(/"/g, '&quot;')}" placeholder="${currentTitle.replace(/"/g, '&quot;')}" style="
                        width: 100%; padding: 10px; background: #2a2a2a; border: 1px solid #444;
                        color: #fff; border-radius: 4px; font-size: 14px; box-sizing: border-box;
                    ">
                    <div id="nexusLongTitleCounter" style="font-size: 11px; text-align: right; margin-top: 4px; color: #888;"></div>
                </div>
                <div style="display: flex; justify-content: flex-end; gap: 10px;">
                    <button id="nexusCancelBatchBtn" type="button" style="
                        padding: 8px 16px; background: #444; color: #fff; border: none;
                        border-radius: 4px; cursor: pointer; font-weight: bold;
                    ">Stop Batch</button>
                    <button id="nexusSubmitTitleBtn" type="button" style="
                        padding: 8px 16px; background: #007bff; color: #fff; border: none;
                        border-radius: 4px; cursor: pointer; font-weight: bold;
                    ">Confirm & Continue</button>
                </div>
            `;

            overlay.appendChild(dialog);
            document.body.appendChild(overlay);

            const inputField = document.getElementById("nexusLongTitleInput");
            const counterDiv = document.getElementById("nexusLongTitleCounter");

            const updateCounter = () => {
                const len = inputField.value.length;
                counterDiv.textContent = `${len} / 100 chars`;
                if (len > 100) {
                    counterDiv.style.color = "#ff4d4d";
                    counterDiv.style.fontWeight = "bold";
                } else {
                    counterDiv.style.color = "#888";
                    counterDiv.style.fontWeight = "normal";
                }
            };

            updateCounter();
            inputField.addEventListener("input", updateCounter);

            inputField.focus();
            inputField.select();

            const cleanup = (resultValue) => {
                overlay.remove();
                resolve(resultValue);
            };

            document.getElementById("nexusSubmitTitleBtn").addEventListener("click", () => {
                cleanup(inputField.value.trim());
            });

            document.getElementById("nexusCancelBatchBtn").addEventListener("click", () => {
                cleanup(null);
            });

            inputField.addEventListener("keydown", (e) => {
                if (e.key === "Enter") {
                    cleanup(inputField.value.trim());
                } else if (e.key === "Escape") {
                    cleanup(null);
                }
            });
        });
    }

    promptForPriceAdjustment(rowId, currentTitle, currentUpc, discountedPrice, quantity) {
        return new Promise((resolve) => {
            const existingOverlay = document.getElementById("nexusPricePromptOverlay");
            if (existingOverlay) existingOverlay.remove();

            const overlay = document.createElement("div");
            overlay.id = "nexusPricePromptOverlay";
            overlay.style.cssText = `
                position: fixed; top: 0; left: 0; width: 100vw; height: 100vh;
                background: rgba(0, 0, 0, 0.6); z-index: 99999;
                display: flex; align-items: center; justify-content: center;
                font-family: inherit;
            `;

            const dialog = document.createElement("div");
            dialog.style.cssText = `
                background: #1e1e1e; color: #f1f1f1; padding: 24px; border-radius: 8px;
                width: 520px; max-width: 90%; box-shadow: 0 4px 20px rgba(0,0,0,0.5);
                border: 1px solid #333;
            `;

            const suggestedPrice = (discountedPrice / quantity).toFixed(2);

            dialog.innerHTML = `
                <h3 style="margin-top: 0; color: #ffc107;">🧮 Price/Quantity Match Detected (Row ${rowId})</h3>
                <p style="font-size: 13px; color: #bbb; margin-bottom: 16px;">
                    The discounted price matches the quantity (<strong>${discountedPrice}</strong>). Suggested price adjustment is <strong>$${suggestedPrice}</strong>. You may also review or edit the part name and UPC below:
                </p>
                <div style="margin-bottom: 12px;">
                    <label style="display: block; font-size: 12px; color: #888; margin-bottom: 4px;">Part Name / Title</label>
                    <input type="text" id="nexusPromptTitleInput" value="${currentTitle.replace(/"/g, '&quot;')}" style="
                        width: 100%; padding: 10px; background: #2a2a2a; border: 1px solid #444;
                        color: #fff; border-radius: 4px; font-size: 14px; box-sizing: border-box;
                    ">
                </div>
                <div style="margin-bottom: 12px;">
                    <label style="display: block; font-size: 12px; color: #888; margin-bottom: 4px;">UPC / Barcode</label>
                    <input type="text" id="nexusPromptUpcInput" value="${currentUpc.replace(/"/g, '&quot;')}" style="
                        width: 100%; padding: 10px; background: #2a2a2a; border: 1px solid #444;
                        color: #fff; border-radius: 4px; font-size: 14px; box-sizing: border-box;
                    ">
                </div>
                <div style="margin-bottom: 20px;">
                    <label style="display: block; font-size: 12px; color: #888; margin-bottom: 4px;">Adjusted Discounted Price ($)</label>
                    <input type="text" id="nexusPromptPriceInput" value="${suggestedPrice}" style="
                        width: 100%; padding: 10px; background: #2a2a2a; border: 1px solid #444;
                        color: #fff; border-radius: 4px; font-size: 14px; box-sizing: border-box;
                    ">
                </div>
                <div style="display: flex; justify-content: flex-end; gap: 10px;">
                    <button id="nexusCancelPriceBtn" type="button" style="
                        padding: 8px 16px; background: #444; color: #fff; border: none;
                        border-radius: 4px; cursor: pointer; font-weight: bold;
                    ">Stop Batch</button>
                    <button id="nexusSubmitPriceBtn" type="button" style="
                        padding: 8px 16px; background: #007bff; color: #fff; border: none;
                        border-radius: 4px; cursor: pointer; font-weight: bold;
                    ">Confirm & Continue</button>
                </div>
            `;

            overlay.appendChild(dialog);
            document.body.appendChild(overlay);

            const titleInput = document.getElementById("nexusPromptTitleInput");
            titleInput.focus();
            titleInput.select();

            const cleanup = (resultObj) => {
                overlay.remove();
                resolve(resultObj);
            };

            const submitValues = () => {
                cleanup({
                    title: document.getElementById("nexusPromptTitleInput").value.trim(),
                    upc: document.getElementById("nexusPromptUpcInput").value.trim(),
                    price: document.getElementById("nexusPromptPriceInput").value.trim()
                });
            };

            document.getElementById("nexusSubmitPriceBtn").addEventListener("click", submitValues);
            document.getElementById("nexusCancelPriceBtn").addEventListener("click", () => cleanup(null));

            dialog.addEventListener("keydown", (e) => {
                if (e.key === "Enter") {
                    submitValues();
                } else if (e.key === "Escape") {
                    cleanup(null);
                }
            });
        });
    }

    updateProgress(current, total, progressBar) {
        if (progressBar) {
            const percentage = Math.round((current / total) * 100);
            progressBar.style.width = `${percentage}%`;
            progressBar.textContent = `${percentage}% (${current}/${total})`;
            
            progressBar.classList.remove('bg-success');
            progressBar.classList.add('bg-primary');
        }
    }

    async finalizeProgress(progressBar, progressContainer) {
        if (progressBar) {
            progressBar.style.width = "100%";
            progressBar.textContent = "100% (Complete)";
            progressBar.classList.remove('bg-primary');
            progressBar.classList.add('bg-success');
        }

        await Cabal.sleep(10000);

        if (progressBar) {
            progressBar.style.width = "0%";
            progressBar.textContent = "0%";
            progressBar.classList.remove('bg-success');
            progressBar.classList.add('bg-primary');
        }

        if (progressContainer) {
            progressContainer.style.display = "none";
        }
    }

    stop() {
        this.shouldStop = true;
    }

    recordSuccess(rowId, title, upc, payload, createdPartId = null) {
        const entry = { rowId, title, upc, payload, createdPartId };
        this.successfulEntries.push(entry);

        const prefix = this.dryRun ? "🧪 [DRY RUN SUCCESS]" : "✅ [LIVE CREATED]";
        this.logToUI(`${prefix} Part: "${payload.part.name}" | IPN: ${payload.part.IPN} | Barcode: ${payload.part.barcode}`);
    }

    recordFailure(rowId, row, reason) {
        const title = String(row?.Title || row?.title || row?.[0] || "").trim();
        const upc = String(row?.UPC || row?.upc || row?.[1] || "").trim();

        const entry = { rowId, row, title, upc, reason };
        this.failedEntries.push(entry);

        this.logToUI(`❌ [FAILED] Row ${rowId} ("${title}") -> Reason: ${reason}`);
    }

    logToUI(message) {
        console.log(message);

        const logTextArea = document.getElementById("sessionIpnLog");
        if (logTextArea) {
            logTextArea.value += message + "\n";
            logTextArea.scrollTop = logTextArea.scrollHeight;
        }
    }

    printSummary() {
        let summary = `\n========================================\n`;
        summary += `🏁 BATCH PROCESS COMPLETE (${this.dryRun ? "DRY RUN" : "LIVE"})\n`;
        summary += ` Total Processed: ${this.successfulEntries.length + this.failedEntries.length}\n`;
        summary += ` Successful: ${this.successfulEntries.length}\n`;
        summary += ` Failed: ${this.failedEntries.length}\n`;
        summary += ` Variant Fallbacks (no unique data): ${this.variantFallbackEntries.length}\n`;
        summary += `========================================\n`;

        if (this.failedEntries.length > 0) {
            summary += `\nFAILED ITEMS BREAKDOWN:\n`;
            this.failedEntries.forEach(f => {
                summary += `• Row ${f.rowId} [UPC: ${f.upc || 'N/A'}] "${f.title}": ${f.reason}\n`;
            });
        }

        if (this.variantFallbackEntries.length > 0) {
            summary += `\nVARIANT FALLBACK BREAKDOWN:\n`;
            this.variantFallbackEntries.forEach(f => {
                summary += `• Row ${f.rowId} [${f.coverLetter}, UPC: ${f.upc || 'N/A'}] "${f.title}" — ${f.resolutionStatus}\n`;
            });
        }

        this.logToUI(summary);
    }

    exportBatchReportToExcel() {
        const timestamp = new Date().toISOString().replace(/[-:T.]/g, "").slice(0, 14);
        const modePrefix = this.dryRun ? "DryRun" : "Live";
        const fileName = `Batch_Ingestion_${modePrefix}_Report_${timestamp}.xlsx`;

        const insertedData = this.successfulEntries.map(e => ({
            "Batch Row ID": e.rowId,
            "InvenTree Part PK": e.createdPartId || "",
            "Part Name": e.payload.part.name,
            "IPN": e.payload.part.IPN,
            "UPC / Barcode": e.payload.part.barcode,
            "Retail Price": e.payload.pricing.retail_price,
            "Discounted Price": e.payload.pricing.discounted_price,
            "Quantity": e.payload.stock.quantity,
            "Publisher": e.payload.metadata.publisher,
            "Series": e.payload.metadata.series,
            "Issue": e.payload.metadata.issue,
            "Variant": e.payload.metadata.variant,
            "Store Date": e.payload.metadata.store_date,
            "Metron ID": e.payload.metadata.metron_id || ""
        }));

        const erroredData = this.failedEntries.map(e => ({
            ...(e.originalRow || e.row || {}),
            "Batch Row ID": e.rowId,
            "Failure Reason": e.reason
        }));

        if (typeof XLSX !== "undefined") {
            const wb = XLSX.utils.book_new();

            const wsInserted = XLSX.utils.json_to_sheet(
                insertedData.length > 0 ? insertedData : [{"Status": "No items successfully processed"}]
            );

            XLSX.utils.book_append_sheet(wb, wsInserted, this.dryRun ? "Simulated Inserted" : "Inserted");

            XLSX.writeFile(wb, fileName);
            this.logToUI(`\n📊 Excel Report exported successfully: ${fileName}`);
        } else {
            this.logToUI("\n⚠️ SheetJS (XLSX) library not found on page. Generating fallback CSV download...");
            this.downloadFallbackCsv(insertedData, `Batch_Inserted_${timestamp}.csv`);
        }

        // Errored rows get their own companion file (like the variant fallback report)
        if (erroredData.length > 0) {
            const erroredFileName = `Batch_Ingestion_Error_${modePrefix}_${timestamp}.xlsx`;

            if (typeof XLSX !== "undefined") {
                const wbErrored = XLSX.utils.book_new();
                const wsErrored = XLSX.utils.json_to_sheet(erroredData);
                XLSX.utils.book_append_sheet(wbErrored, wsErrored, "Errored");

                XLSX.writeFile(wbErrored, erroredFileName);
                this.logToUI(`📊 Error Report exported successfully: ${erroredFileName}`);
            } else {
                this.downloadFallbackCsv(erroredData, `Batch_Ingestion_Error_${timestamp}.csv`);
            }
        } else {
            this.logToUI("\n✅ No errored items — no error report generated.");
        }
    }

    /**
     * Companion report for rows where Metron had no unique variant data (Spectacle
     * fell back to anchor/Cover A). Emitted with exactly the Nexus upload schema
     * columns (Title, UPC, Retail, Discounted Price, Qty — or Title, UPC, Qty for
     * Penguin) so the file can be filled in and re-uploaded through Nexus as a
     * second pass. Drops next to the main batch report in Downloads.
     */
    exportVariantFallbackReportToExcel() {
        if (!this.variantFallbackEntries || this.variantFallbackEntries.length === 0) {
            this.logToUI(`\n✅ No variant fallbacks detected — no fallback report generated.`);
            return;
        }

        const timestamp = new Date().toISOString().replace(/[-:T.]/g, "").slice(0, 14);
        const modePrefix = this.dryRun ? "DryRun" : "Live";
        const fileName = `Batch_Variant_Fallback_${modePrefix}_${timestamp}.xlsx`;

        const isPenguin = typeof window !== "undefined" && window.isPenguinFile === true;

        // Map the normalized batch row back onto the upload CSV schema so this file
        // can be re-uploaded through Nexus directly. Blank out missing prices (the
        // batch parser coerces absent values to 0) so holes are easy to spot.
        const fallbackData = this.variantFallbackEntries.map(e => {
            const src = e.row || {};
            const baseRow = {
                "Title": String(src.title ?? e.title ?? "").trim(),
                "UPC": String(src.upc ?? e.upc ?? "").trim(),
            };

            if (!isPenguin) {
                const retail = parseFloat(src.retail);
                const discountedPrice = parseFloat(src.discounted_price);
                baseRow["Retail"] = Number.isFinite(retail) && retail > 0 ? retail : "";
                baseRow["Discounted Price"] = Number.isFinite(discountedPrice) && discountedPrice > 0 ? discountedPrice : "";
            }

            const qty = parseInt(src.qty, 10);
            baseRow["Qty"] = Number.isFinite(qty) && qty > 0 ? qty : 1;

            return baseRow;
        });

        if (typeof XLSX !== "undefined") {
            const wb = XLSX.utils.book_new();
            const wsFallback = XLSX.utils.json_to_sheet(fallbackData);
            XLSX.utils.book_append_sheet(wb, wsFallback, "Variant Fallback");

            XLSX.writeFile(wb, fileName);
            this.logToUI(`\n📊 Variant fallback report exported: ${fileName} (${fallbackData.length} row${fallbackData.length === 1 ? "" : "s"})`);
        } else {
            this.logToUI("\n⚠️ SheetJS (XLSX) library not found on page. Generating fallback CSV download...");
            this.downloadFallbackCsv(fallbackData, `Batch_Variant_Fallback_${timestamp}.csv`);
        }
    }

    downloadFallbackCsv(dataArray, filename) {
        if (!dataArray || dataArray.length === 0) return;

        const headers = Object.keys(dataArray[0]).join(",");
        const rows = dataArray.map(obj => 
            Object.values(obj).map(val => `"${String(val).replace(/"/g, '""')}"`).join(",")
        );

        const csvContent = "data:text/csv;charset=utf-8," + [headers, ...rows].join("\n");
        const encodedUri = encodeURI(csvContent);
        const link = document.createElement("a");
        link.setAttribute("href", encodedUri);
        link.setAttribute("download", filename);
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
    }
}
