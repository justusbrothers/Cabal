// /plugins/Cabal/cabal/static/cabal/js/cabal/skins.js

/* Cabal skins registry.
   Each skin: { id, label, accent }
   - `accent` is the skin's canonical accent hex. Non-neutral skins carry one;
     neutral carries null and defers to the stored accent swatch.
   - skins.css holds the token bundle per skin (keyed on html[data-skin]).
   - style_sync.js consumes CabalSkins.resolveAccent(state) to drive the
     runtime accent injection, so the accent system stays the single source
     of truth for accent colors. */
(function () {
    'use strict';

    const skins = {
        neutral:   { id: 'neutral',   label: 'Neutral',   accent: null },
        bloodline: { id: 'bloodline', label: 'Bloodline', accent: '#a5202f' },
        circuit:   { id: 'circuit',   label: 'Circuit',   accent: '#00e5ff' },
        slate:     { id: 'slate',     label: 'Slate',     accent: '#5a6b7c' }
    };

    const CabalSkins = {
        list() {
            return Object.values(skins);
        },

        get(id) {
            return skins[id] || null;
        },

        /* Returns the skin's accent hex, or null when the skin defers to the
           stored accent swatch (neutral). Caller owns swatch fallback. */
        resolveAccent(state) {
            const skin = skins[(state && state.skin) || 'neutral'] || skins.neutral;
            return skin.accent;
        },

        /* Applies a skin to a document: sets data-skin and returns the skin. */
        apply(doc, id) {
            const skin = skins[id] || skins.neutral;
            if (doc && doc.documentElement) {
                doc.documentElement.setAttribute('data-skin', skin.id);
            }
            return skin;
        }
    };

    window.CabalSkins = CabalSkins;
})();
