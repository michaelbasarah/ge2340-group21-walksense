# Phase 2 report: scaffold (internal team notes, not report text)

`main.tex` is the official `Phase2_Template.tex` with the section titles, their order and `ge2340_project.sty` unchanged, and with everything **except the prose** already in place:

- title, four authors (names from the Phase 1 proposal; **IDs and emails still `[ID]` / `[email]`**), public repo link
- Fig. 1: pipeline diagram (TikZ), Fig. 2: honest vs leaky, Fig. 3: phone x place, Fig. 4: floor timeline (copied from `phase2/new/results-pack/out/*_report.png`)
- Table 1: sessions, Table 2: positioning results (honest vs leaky), Table 3: floor / request matching / routing; every number traced to `results-pack/out/` or a PROCESS-LOG entry (sources in `%` comments under each table)
- 14 real references in IEEE style (each must be cited in the final text; drop the ones you don't use)
- one red **TEAM WRITES** box per section: the facts, numbers and log entries that section needs, plus a word budget

## Why the prose is not written
Project Description, LLM policy: *"You are NOT allowed to use these tools to generate text from scratch."* Repo `CLAUDE.md`: *"Do not draft report prose for submission."* A plagiarism/honesty failure caps the score at 40. Write each paragraph yourselves from the box, then an LLM may polish it.

## Compile
Overleaf -> New project -> Upload `main.tex`, `ge2340_project.sty`, `fig/` -> compiler pdfLaTeX. (Not compiled locally: no LaTeX on this machine. Check the first Overleaf build for errors.)

## Rubric checklist (Report = 30 pts; Execution & findings = 30 pts)
- [ ] All six required sections, titles unchanged, no instruction text left, **0 red boxes**
- [ ] **4 to 6 pages including references.** Floats take about 2.5 pages, so prose ≈ 1,600 to 2,000 words total (budgets are in each box). If over 6: shrink Fig. 4 or move Fig. 3 out.
- [ ] Every table and figure referenced in the text; every `\bibitem` cited
- [ ] Captions reread and reworded in your own words (they are short factual labels now)
- [ ] Unique findings made explicit (graders reward "depth of unique discoveries"): leakage 99.1% vs 50.4%; WiGLE logs are not fingerprints; S24 barometer; A56 hard-iron offset found without labels; live-trial bug; smoothing did not help
- [ ] Failure cases included (rubric asks for them): 27-Nov held-out 5/11, live trial, no scored live walk, user tests dropped
- [ ] Real student IDs + emails; demo/video link
- [ ] One voice: one person does a final pass so it reads as one report, not four parts

## Claims NOT to make (they contradict our files; see PROCESS-LOG 104)
- "Floors are never confused": the kNN put 374 of 4550 windows (8.2%) on the wrong floor; the barometer is what gives the floor.
- "26/26 and 42/42 on every session": step tracking also has 23/27 and 29/32.
- "iPhones lead": ip18 60/85, A56 30/53, ip16 63/122, A55 21/53, S24 17/66.
- "Request matching is solved": 124/128 is Gemini prompt v1; the app's current prompt is not scored; the hard queries were LLM-drafted and not all reviewed.
- "Works live": the 28-Nov night replay has no per-stand truth, so it is not an accuracy number.
- Never quote 94% or 99.1% as results; only next to the honest number.
