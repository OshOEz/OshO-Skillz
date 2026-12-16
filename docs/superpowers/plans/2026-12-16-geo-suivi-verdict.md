# osho-geo 0.6.0 : suivi en flux et verdict du rapport

Design approved by the maintainer on 2026-12-16 (mock-up "Salle de contrôle", in the Claude artifact "Pistes de design osho-geo").

**Goal:** a live dashboard that shows the audit moving (steps, stream, results filling in), and a report whose cover opens on who cites the site.

## Approaches

Three dashboards were drawn: control room (kept: the densest and the most "crawling"), map of the crawl, timeline. The report is not redesigned: two redesigns were drawn and set aside, only the verdict is added. The design plugins first considered (Unslop, Hallmark) are not installed: their rules were applied by hand.

## Decisions

- The live score and citations come from `assemble.build`, the report's own code: the dashboard never shows a figure the report would contradict.
- The stream is deduced from the audit files (`suivi.events`) and remembered by the server while it runs (`suivi.Journal`). An engine's file holds no time per question: one new answer is shown as itself, several at once as one summary line.
- Brand colours stay out of this public plugin: `~/.osho-geo/habillage/suivi.css`, when it exists, is added after the page's own stylesheet. Without it the page is green, as before.
- The verdict is a sentence that works for any brand, whatever its gender: "69 réponses d'IA sur 95 citent Atelier Exemple", then one bar per engine, the one that cites most first. It replaces the "site cité par" figures of the cover. No readable answer: no verdict.
- The client's logo is read on the audited site at each audit (`logo.py`, called by `collect.py domain`) and shown by the dashboard only. No logo is shipped.

## Tasks

1. `suivi.py`: live `score` details, `marks` per engine, `events`, `Journal`, `SKIN`. Tests in `test_suivi.py`.
2. `suivi.html`: three columns (steps, stream, results), then pages and findings. The alert, the report links, dark mode, phone width and reduced motion stay.
3. `render.py` + `rapport.css`: the verdict, on screen and in the PDF. Tests in `test_render.py`.
4. Docs, version 0.6.0, the maintainer's own `suivi.css`.

## Review focus

- A file half written, or of an unexpected type, never takes the page down nor repeats an event.
- A dashboard opened after the audit shows a summary, not 96 lines with the same time.
- Two tabs open at once do not double the stream.
- Text from audited pages is shown as text, never as HTML.
- A report without any engine answer has no verdict and no empty frame.
