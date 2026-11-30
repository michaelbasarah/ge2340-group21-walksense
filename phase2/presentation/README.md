# WalkSense — Phase 2 presentation deck

A self-contained HTML slide deck for the Phase 2 video + slides deliverable. Open `index.html` in any
browser. No build step, no internet needed except Google Fonts (degrades to system fonts offline).

## Present
- **← / →** or **Space** — move between slides · **F** — fullscreen · **H** — show / hide the key help · click the dots to jump.
- 20 slides, 16:9. Scales to any window size (good for screen-sharing in Zoom).

## Export the PDF (the slides deliverable must be PDF)
Open `index.html` in a browser → **Ctrl/⌘-P** → **Save as PDF** → **Landscape**, margins **None**,
enable **Background graphics**. Print CSS lays out one slide per page, with its own footer and page number.

## Five live, interactive visualizations (not images)
- **Slide 6 — kNN classifier.** Move the cursor over the plot; it finds the *k* nearest fingerprints and
  votes. k = 1/3/5/7 buttons. Illustrative 2D stand-in for the 3-axis magnetic features.
- **Slide 8 — data explorer (live, team-built).** `viz/explore.html` (copy of `phase2/new/day3/out/explore.html`) in an iframe, loaded when the slide opens. PCA / t-SNE / MDS views, colour by place / phone / session.
- **Slide 9 — kNN playground (live, team-built).** `viz/knn_playground.html` (copy of `phase2/new/day3/out/knn_playground.html`): sliders, real windows, votes. Both use plotly from jsDelivr, so they need internet; "Open full screen" opens them in a new tab. Click outside the frame to get the deck's arrow keys back. Re-copy after a pipeline rerun.
- **Slide 12 — neighbour graph.** Both floors from our real surveyed coordinates; each place sized/coloured
  by its **real** self-match % (from `fig_knn_neighbour_graph`), written next to it; hover highlights one.
- **Slide 17 — routing map.** Pick From/To (any of 26 places, either floor); shortest path (Dijkstra) is
  drawn over the real corridor graph with distance + lift/escalator used. Same rules as the app (escalators one way); compared with
  `route.plan` on all 650 pairs in `route_check_2026-11-30.txt`.

## Files
- `index.html` — the whole deck (HTML + CSS + JS, single file). The floor-plan geometry is inlined in a
  `<script id="geo">` block.
- `geo.json` — the same geometry, kept as a readable source (trimmed from `phase2/v3/upload/map/floorplan.json`).
- `fig/*.png` — the embedded analysis figures (see sources below).

## Where the figures came from (regenerate)
All from `phase2/new/results-pack/` and `phase2/new/day3/`:
| In deck | Source figure |
|---|---|
| `honest-vs-leaky.png` | `results-pack/out/fig_honest_vs_leaky_slide.png` |
| `accuracy-tests.png` | `results-pack/out/fig_accuracy_vs_chance_slide.png` |
| `phone-place.png` | `results-pack/out/fig_phone_place_slide.png` |
| `floor-timeline.png` | `results-pack/out/fig_floor_timeline_slide.png` |
| `tsne.png` | `day3/out/fig_embed_magnetic_B_xyz_tsne.png` (slide 7 shows `tsne-crop.png`: the same picture without the title and left margin) |
| `app-live.jpg` | screenshot of the v3 app replaying `20261128-231922.zip` (slide 16) |
| `knn-graph.png` | `day3/out/fig_knn_neighbour_graph.png` (now also rebuilt live on slide 10) |
| `confusion.png` | `day3/out/fig_confusion.png` |

Rebuild the figures: `python phase2/new/results-pack/...` and `phase2/new/day3/` scripts (see their READMEs).

## Still TODO (see SESSION-NOTES.md)
0. **Claims to fix by the team before recording:** list in PROCESS-LOG entry 104.
1. **Slide 1:** replace the four dashed `<full name>` placeholders + roles with real names.
2. **Slide 18 (demo):** decide live screen-share vs embedding the actual video.
3. Optional: embed the real app (`phase2/map-ui/dist/Wayfind.html`) as a live panel.

Every number in the deck is traceable to `PROJECT-STORY.md` / `PROCESS-LOG.md`. Course rule: an LLM may only
polish our own writing — treat the deck copy as a draft to rewrite in our own words where needed.
