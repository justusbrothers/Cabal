// /plugins/Cabal/cabal/static/cabal/js/studio/studio.js

document.addEventListener('DOMContentLoaded', function() {
    const updateBtn = document.getElementById('updateStudioBtn');
    const roomInput = document.getElementById('vdoRoomInput');
    const whatnotShowInput = document.getElementById('whatnotShowInput');
    const whatnotChatInput = document.getElementById('whatnotChatInput');

    const vdoFrame = document.getElementById('vdoFrame');
    const whatnotShowFrame = document.getElementById('whatnotShowFrame');
    const whatnotChatFrame = document.getElementById('whatnotChatFrame');
    const guestLink = document.getElementById('guestLink');

    function loadStudio() {
        const room = roomInput.value.trim() || 'just-us-brothers';
        const showUrl = whatnotShowInput.value.trim();
        const chatUrl = whatnotChatInput.value.trim();

        // Set VDO.Ninja Director URL with clean output and transparent flags
        vdoFrame.src = `https://vdo.ninja/?director=${encodeURIComponent(room)}&cleanoutput&transparent`;

        // Update guest push invite link target
        guestLink.href = `https://vdo.ninja/?push=${encodeURIComponent(room)}`;

        if (showUrl) {
            whatnotShowFrame.src = showUrl;
        }
        if (chatUrl) {
            whatnotChatFrame.src = chatUrl;
        }
    }

    updateBtn.addEventListener('click', loadStudio);

    // Initial load with default room
    loadStudio();

    // Optional: postMessage handler for quick controls
    document.getElementById('muteMicBtn').addEventListener('click', () => {
        if (vdoFrame.contentWindow) {
            vdoFrame.contentWindow.postMessage({ action: 'mic', value: 'toggle' }, '*');
        }
    });

    document.getElementById('toggleCamBtn').addEventListener('click', () => {
        if (vdoFrame.contentWindow) {
            vdoFrame.contentWindow.postMessage({ action: 'camera', value: 'toggle' }, '*');
        }
    });
});
