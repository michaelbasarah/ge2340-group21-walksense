# Phase 2 report (`main.tex`)

Full draft of the Phase 2 report on the official `Phase2_Template.tex` (section titles, order and `ge2340_project.sty` unchanged). The first version (entry 106) was a scaffold only. On 30 Nov the user said the course staff allow and encourage AI help for the project (only quizzes and exams exclude it), so the prose was written (entry 107). The written LLM policy in `Project-Description.pdf` still says "not ... from scratch". Keep the instructor's permission in writing, and consider adding a one-line AI-use acknowledgement.

Contents: 6 sections (about 2,180 words of prose), Fig. 1 pipeline (TikZ), Fig. 2 honest vs leaky, Fig. 3 phone x place, Fig. 4 floor timeline, Table 1 sessions, Table 2 positioning, Table 3 floor/requests/routing, 14 references, all cited. Every number is traced to `phase2/new/results-pack/out/` or a PROCESS-LOG entry (sources in `%` comments under each table).

## Compile
Overleaf -> New project -> Upload `main.tex`, `ge2340_project.sty`, `fig/` -> compiler pdfLaTeX. Not compiled locally (no LaTeX on this machine), so check the first build.

## Before submitting
- [ ] Student IDs + emails (author block), demo/video link (top of page 1)
- [ ] **Page count 4 to 6 incl. references.** The estimate is about 6, so check it. If over: drop Fig. 4 (the floor timeline, Table 3 already has the numbers), or set its width to 0.35, or cut the "Requests and routing" paragraph to two sentences.
- [ ] Floats sit near their text (move a `\begin{figure}` block if LaTeX pushes it to the end)
- [ ] Every member reads it once; change anything that does not sound like us
- [ ] Optional: a one-line AI-use acknowledgement

## Claims deliberately NOT made (they contradict our files; PROCESS-LOG 104)
- "Floors never confused": the kNN alone puts 8.2% of windows on the wrong floor; the barometer gives the floor.
- "Floor perfect every session": step tracking also has 23/27 and 29/32.
- "iPhones lead": the A56 (30/53) is above ip16 (63/122).
- "Request matching solved": 124/128 is Gemini prompt v1; the app's current prompt is unscored; the hard queries were LLM-drafted.
- "Works live": the 28-Nov night replay has no per-stand truth.
- 94% and 99.1% appear only as leakage examples, never as results.
