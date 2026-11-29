# Session notes — building the Phase 2 presentation (29 Nov 2026)

Handoff for whoever picks up the slides. This is a written summary of the working session that produced
`phase2/presentation/` (not a raw chat log — the repo rules forbid committing private chat exports). It
captures what was built, the decisions behind it, where everything comes from, and what is still open.

## What we set out to do
Build the **Phase 2 presentation** as an HTML deck (so it can be screen-shared live in the Zoom recording and
embed our own visualizations), aesthetic and visualization-led, matching the course rubric. The demo video is
screen-shared separately during recording.

## Rubric points we designed to (`Project-Description.pdf`)
- **Presentation slides (20 pts):** visual appeal, structural flow, readability, consistent style; balanced
  content + visual elements; **submitted as PDF** (export instructions in README).
- **Video (20 pts):** 12–15 min; **topic + all members' full names shown at the start**; every member speaks;
  screen shows slides + live demo.
- **Execution & findings (30 pts):** success + depth of unique discoveries + correct AI methodology. We lead
  with the honest-vs-leaky evaluation story because that is our strongest "unique discovery".
- Report sections (Intro / Data & Method / Implementation / Results / Discussion / Conclusion) are the deck's
  backbone.

## Suggested flow (18 slides, ~13–14 min)
1 Title · 2 Problem · 3 What it does · 4 System (3 AI parts) · 5 Data collection (7 days) ·
6 **Interactive kNN** · 7 t-SNE separability · 8 **Honest vs leaky** (the key finding) · 9 Accuracy vs chance ·
10 **Interactive neighbour graph** · 11 Confusion matrix · 12 Phone×place · 13 Floor detection ·
14 Wi-Fi negative result · 15 **Interactive routing map** · 16 Live demo (screen-share) · 17 Discussion ·
18 Conclusion.

## What's in the deck
- Hand-authored single-file HTML (`index.html`): dark "navigation-instrument" theme, 16:9, keyboard nav,
  progress bar + dots, print-to-PDF CSS (one slide per page). Palette matches our figures (blue = honest,
  amber = leaky, green = works).
- **7 embedded analysis figures** from the results pack / day3 (see README table).
- **3 interactive visualizations** we built so the team presents by pointing, not only talking:
  - kNN classifier demo (illustrative synthetic 2D clusters, deterministic).
  - Neighbour graph on the real floor plan, nodes sized/coloured by **real** self-match % (numbers read from
    `fig_knn_neighbour_graph`: e.g. gate 92, canteen 79, y4502 74, sr9 32, y5302 19, lift_stairs 13 …).
  - Routing map: real coordinates + corridor graph from `phase2/v3/upload/map/floorplan.json` (trimmed into
    `geo.json`), Dijkstra shortest path including lift/escalator links.

## Key numbers used (all from `PROJECT-STORY.md` / `PROCESS-LOG.md`)
- Honest headline: **LOSO 191/379 = 50.4%** place accuracy (chance 3.8%, 26 places); demo phone **iPhone 18
  60/85 = 70.6%**; split20 527/1092 = 48.3%. Leaky random-window = 99.1% (shown only beside the honest one).
- Pilot leakage: 94% → honest ~50%.
- Floor: barometer step-tracking 26/26, 42/42; floor rule (d) recovered a dropout 20/32 → 30/32; iPhone
  barometer good, one Samsung's unusable.
- Wi-Fi: ~10% revisit — a log covering a stop is not a fingerprint; kept as weak extra only.
- Requests: Gemini 124/128. Routing: A* = Dijkstra on 650/650 pairs; floor plan 0.75 m RMS vs Google pins.
- Live: 28-Nov night trial replayed clean — floor 5→4→5 tracked, 55 stands, 0 "not sure"
  (`phase2/v3/live-trial-2026-11-28/recordings-night/`, PROCESS-LOG 100).

## Decisions made this session
- Build as **hand-authored HTML** (not the Slides artifact type) so we can embed our exact figures + custom
  interactive viz and screen-share it.
- **Visualization-led**: when the first draft read as "a normal text deck", we replaced the static kNN-graph
  image with a live interactive version and added the kNN-demo and routing-map interactives.
- Lead with honest-vs-leaky; keep the leaky number only next to the honest one.
- Put the deck in `WalkSense-Work/presentation/` (personal workspace) and copy it here to the shared repo.

## Still open — for the teammate continuing
1. **Slide 1 full names + roles** — four dashed `<full name>` placeholders; fill real names (needed at the
   start of the video per rubric). Current role guesses: Benedicta = collection & app; Michael = modelling &
   analysis; Tian = collection & UI; Chris = collection — correct as needed.
2. **Demo (slide 16)** — decide: live screen-share during Zoom (current placeholder), or embed the recorded
   demo video into the slide.
3. **"New docs"** — the user mentioned new project docs were added to the folder, but none dated that day were
   found in the project folder, Downloads, or Drive. If such docs exist, fold their content in.
4. Optional: embed the real app `phase2/map-ui/dist/Wayfind.html` as a live panel.
5. **Course rule:** an LLM may only polish our own writing. Rewrite the deck copy in our own words before it
   counts as report/presentation text; the figures and numbers are ours.
6. Export the final **PDF** for submission (README has the steps).

## Also committed this session (context)
- `phase2/v3/live-trial-2026-11-28/recordings-night/` + `replay_night.py` + `out/trial_2026-11-28-night.json`
  (the clean late-night live trial, PROCESS-LOG 100).

A private live copy of the deck was also published to claude.ai (owner-only; the local `index.html` is the
source of truth — edit that and re-export).
