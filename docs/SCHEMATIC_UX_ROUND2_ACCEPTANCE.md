# Schematic UX Round 2 — acceptance checklist

Date: 2026-12-21. Scope: the four user feedback items of 2026-12-21.

1. Classic (non-GB) mode draws every device as a plain rounded box (label + pins), never as a GB symbol. GB mode keeps GB symbols.
2. Device pin geometry is shared for drawing and hit testing: classic = pin box; GB = symbol bbox + pin offsets (mirrored when `data.mirror` is set).
3. `data.mirror` on a device (v/h) flips the pin positions for drawing, wire ends and snapping; the switch panel exposes it.
4. Classic mode snapping uses pin magnets and the pin grid again (`snapNodePosition` must not early-return for non-GB).
5. Export preview opens a two-column Schematic Studio: live preview, node picker, name/params editor, rotation and mirror controls, add-text annotation, re-preview after apply; export uses the same annotated SVG.

Automated checks:
- `node --test frontend/tests/gb_symbols.test.mjs` — mirror math + gate unit tests.
- `node frontend/e2e/schematic_studio.mjs` — screenshot flow: dialog opens, preview ready, apply rotates/mirrors, add-text visible in preview; screenshots in `reports/e2e/round2_studio/`.
- `node frontend/e2e/export_dialog_preview.mjs` — existing preview contract still passes.
- `node frontend/tools/verify_app_parity.js` — parity guard passes with changed bodies allowlisted.
