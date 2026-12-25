(() => {
    const BASE = "/static/nex/audio/voice/";

    let enabled = localStorage.getItem("voiceEnabled") === "true";
    let manifest = {};
    let currentAudio = null;

    const toggle = document.getElementById("voiceToggle");

    async function loadManifest() {
        try {
            const response = await fetch(
                BASE + "manifest.json",
                { cache: "no-cache" }
            );

            if (!response.ok) return;

            manifest = await response.json();

            console.log("Voice manifest loaded");
        } catch (error) {
            console.warn("Voice manifest unavailable", error);
        }
    }

    function getLanguage() {
        return document.documentElement.lang || "ru";
    }

    function normalize(text) {
        return String(text)
            .replace(/\s+/g, " ")
            .trim()
            .toLowerCase();
    }

    function stopVoice() {
        if (currentAudio) {
            currentAudio.pause();
            currentAudio = null;
        }
    }

    function updateToggle() {
        if (!toggle) return;

        toggle.setAttribute(
            "aria-pressed",
            String(enabled)
        );

        toggle.classList.toggle("voice-active", enabled);
    }

    function playVoice(text) {
        if (!enabled || !text) return;

        const lang = getLanguage();
        const target = normalize(text);

        let key = text;

        if (!manifest[key]) {
            key = Object.keys(manifest).find(item => {
                const translated = tr(item);

                return normalize(item) === target ||
                    normalize(translated) === target;
            });
        }

        const path = manifest[key]?.[lang];

        if (!path) return;

        stopVoice();

        currentAudio = new Audio(BASE + path);
        currentAudio.volume = 1.0;

        currentAudio.play().catch(error => {
            console.warn("Voice playback:", error);
        });
    }

    window.playVoice = playVoice;

    if (toggle) {
        toggle.addEventListener("click", () => {
            enabled = !enabled;

            localStorage.setItem(
                "voiceEnabled",
                String(enabled)
            );

            updateToggle();

            if (enabled) {
                playVoice("Голосовое сопровождение");
            } else {
                stopVoice();
            }
        });
    }

    document.addEventListener("click", event => {
        const button = event.target.closest(
            "button, [role='button']"
        );

        if (!button) return;

        if (button.id === "voiceToggle") return;
        if (button.closest(".board")) return;

        const text =
            button.getAttribute("aria-label") ||
            button.textContent.trim();

        playVoice(text);
    }, true);

    document.addEventListener("change", event => {
        if (event.target.matches("select")) {
            const option =
                event.target.selectedOptions[0];

            if (option) {
                playVoice(option.textContent.trim());
            }
        }
    });

    loadManifest();
    updateToggle();
})();