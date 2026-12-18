// Convergence tool JavaScript

// Fetch version info from config file
function getVersion() {
    // In a real implementation, this would fetch the version dynamically
    // For now we'll use the static value since we're not making HTTP requests here
    return "v 0.0.2";
}

// Populate version indicators on page load
document.addEventListener("DOMContentLoaded", function () {
    // Update both version indicators with current version
    const version = getVersion();
    const versionElements = document.querySelectorAll('#versionIndicator, #versionIndicatorBottom');
    versionElements.forEach(el => el.textContent = version);

    // DOM elements
    const zipInput = document.getElementById("zipInput");
    const dropZone = document.getElementById("dropZone");
    const fileNameDisplay = document.getElementById("fileNameDisplay");
    const fileNameText = document.getElementById("fileNameText");
    const showDate = document.getElementById("showDate");
    const assembleBtn = document.getElementById("assembleBtn");
    const drawerToggleBtn = document.getElementById("drawerToggleBtn");
    const pipelineDrawer = document.getElementById("pipelineDrawer");
    const drawerCloseBtn = document.getElementById("drawerCloseBtn");
    const massagerToggle = document.getElementById("massagerToggle");
    const subpullsToggle = document.getElementById("subpullsToggle");
    const syncrothToggle = document.getElementById("syncrothToggle");
    
    // Status elements
    const statusFeed = document.getElementById("statusFeed");
    const statusText = document.getElementById("statusText");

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

    // Toggle drawer visibility
    if (drawerToggleBtn && pipelineDrawer) {
        drawerToggleBtn.addEventListener("click", function () {
            pipelineDrawer.classList.toggle("open");
            const isOpen = pipelineDrawer.classList.contains("open");
            drawerToggleBtn.innerHTML = isOpen ? 
                '<i class="bi bi-x-lg me-2"></i>Hide Pipeline Steps' : 
                '<i class="bi bi-gear me-2"></i>Configure Pipeline Steps';
        });
    } else {
        console.warn("Drawer elements not found in DOM");
    }

    // Close drawer when clicking close button
    if (drawerCloseBtn && pipelineDrawer) {
        drawerCloseBtn.addEventListener("click", function () {
            pipelineDrawer.classList.remove("open");
            drawerToggleBtn.innerHTML = '<i class="bi bi-gear me-2"></i>Configure Pipeline Steps';
        });
    } else {
        console.warn("Drawer close button or drawer not found in DOM");
    }

    // Handle file drop zone click
    dropZone.addEventListener("click", function () {
        zipInput.click();
    });

    // Update filename display when a file is selected
    zipInput.addEventListener("change", function (event) {
        if (event.target.files.length > 0) {
            const fileName = event.target.files[0].name;
            fileNameText.textContent = fileName;
            fileNameDisplay.classList.remove("d-none");
            
            // Enable assemble button
            assembleBtn.disabled = false;
        }
    });

    // Handle drag and drop events for the drop zone
    ["dragenter", "dragover", "dragleave", "drop"].forEach(eventName => {
        dropZone.addEventListener(eventName, preventDefaults, false);
    });
    
    function preventDefaults(e) {
        e.preventDefault();
        e.stopPropagation();
    }

    ["dragenter", "dragover"].forEach(eventName => {
        dropZone.addEventListener(eventName, highlight, false);
    });

    ["dragleave", "drop"].forEach(eventName => {
        dropZone.addEventListener(eventName, unhighlight, false);
    });

    function highlight() {
        dropZone.style.borderColor = "rgba(143, 208, 255, 0.6)";
        dropZone.style.backgroundColor = "rgba(30, 35, 65, 0.9)";
    }

    function unhighlight() {
        dropZone.style.borderColor = "rgba(143, 208, 255, 0.3)";
        dropZone.style.backgroundColor = "rgba(30, 35, 65, 0.7)";
    }

    // Handle dropped files
    dropZone.addEventListener("drop", handleDrop, false);
    
    function handleDrop(e) {
        const dt = e.dataTransfer;
        const files = dt.files;
        
        if (files.length > 0) {
            zipInput.files = files;
            
            const fileName = files[0].name;
            fileNameText.textContent = fileName;
            fileNameDisplay.classList.remove("d-none");
            
            // Enable assemble button
            assembleBtn.disabled = false;
        }
    }

    // Assemble form submission handler
    document.getElementById("assembleForm").addEventListener("submit", async function (e) {
        e.preventDefault();
        
        const formData = new FormData(this);
        
        // Get the selected pipeline step options
        const massagerEnabled = massagerToggle.checked;
        const subpullsEnabled = subpullsToggle.checked;
        const syncrothEnabled = syncrothToggle.checked;
        
        // Add checkbox states to form data for backend processing
        formData.append("massager_enabled", massagerEnabled);
        // formData.append("subpulls_enabled", subpullsEnabled);
        formData.append("subpulls_enabled", false);
        // formData.append("syncroth_enabled", syncrothEnabled);
        formData.append("syncroth_enabled", false);

        // Show status feed and start ticker
        statusFeed.classList.remove("d-none");
        startTicker();

        try {
            const response = await fetch("/plugin/cabal/convergence/assemble/", {
                method: "POST",
                body: formData,
                headers: {
                    "X-CSRFToken": getCSRFToken(),
                }
            });

            if (!response.ok) {
                throw new Error(`HTTP error! Status: ${response.status}`);
            }

            const blob = await response.blob();
            
            // Clean up previous download link
            if (lastBlobUrl) {
                URL.revokeObjectURL(lastBlobUrl);
            }
            
            lastBlobUrl = URL.createObjectURL(blob);
            const a = document.createElement("a");
            a.href = lastBlobUrl;
            a.download = `${new Date().toISOString().split('T')[0]}-convergence-results.zip`;
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
            
            // Reset form
            zipInput.value = "";
            fileNameDisplay.classList.add("d-none");
            assembleBtn.disabled = true;
            
            statusFeed.classList.add("d-none");
            stopTicker();

        } catch (error) {
            console.error("Error:", error);
            alert(`An error occurred: ${error.message}`);
            statusFeed.classList.add("d-none");
            stopTicker();
        }
    });

    function getCSRFToken() {
        const input = document.querySelector('#assembleForm [name="csrfmiddlewaretoken"]');
        return input ? input.value : "";
    }

    // Set default show date to next Wednesday
    const today = new Date();
    const dayOfWeek = today.getDay();  // 0 = Sunday, 1 = Monday, etc.
    let daysUntilWednesday = 3 - dayOfWeek;
    if (dayOfWeek > 3 || (dayOfWeek === 3 && today.getHours() >= 12)) {
        daysUntilWednesday += 7;
    }
    
    const nextWednesday = new Date(today);
    nextWednesday.setDate(today.getDate() + daysUntilWednesday);
    showDate.valueAsDate = nextWednesday;

    // Set up form submission on Enter key
    document.addEventListener("keydown", function (e) {
        if (e.key === "Enter" && e.target.tagName !== "TEXTAREA") {
            const form = document.getElementById("assembleForm");
            if (!form.contains(e.target)) return;
            
            if (assembleBtn.disabled) {
                // Prevent submission when button is disabled
                e.preventDefault();
            }
        }
    });
});