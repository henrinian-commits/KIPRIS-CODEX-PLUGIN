---
name: kipris-patent-research
description: Use only when the user explicitly invokes KIPRIS, selects the KIPRIS plugin, or clearly asks to run a KIPRIS Plus Korean patent workflow. Do not use for unrelated general conversation or generic web research.
---

# KIPRIS patent research

KIPRIS tools are intended for explicitly initiated KIPRIS patent research workflows. Do not
proactively use them for unrelated general conversation.

1. Start ordinary patent discovery with `search_patents`.
2. Show candidate patents with title and application/publication/registration numbers, then let the
   user choose what to inspect.
3. Use `get_patent` only when detail is needed. It does not download the full text.
4. Use `get_representative_drawing` only after the user asks for the representative drawing.
5. Use `read_fulltext` only after an explicit request to read the full text/gazette, analyze claims,
   inspect the description/embodiments/drawings, or retrieve specified PDF pages.
6. Reuse cached results and do not repeat KIPRIS API calls without need. Free accounts have a
   combined monthly call limit.
7. Clearly distinguish fields returned directly by KIPRIS from model interpretation.
8. Display publication (공개) and registration numbers clearly; display announcement (공고) number
   separately when present.
9. If a large full-text response has `has_more: true`, continue with `next_chunk` only when needed.
10. `get_usage_stats` is a local estimate, not KIPRIS account-authoritative quota data.
