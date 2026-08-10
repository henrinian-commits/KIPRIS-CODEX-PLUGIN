---
name: kipris-patent-research
description: Use only when the user explicitly invokes KIPRIS, selects the KIPRIS plugin, or clearly asks to run a KIPRIS Plus Korean patent workflow. Do not use for unrelated general conversation or generic web research.
---

# KIPRIS patent research

KIPRIS tools are intended for explicitly initiated KIPRIS patent research workflows. Do not
proactively use them for unrelated general conversation.

1. Start ordinary patent discovery with `search_patents`. Use `right_type="patent"` for a patent-only
   request; include utility models only when the user asks for them or for both right types.
2. A KIPRIS keyword hit is a candidate, not proof of technical relevance. When the user requests
   literal or direct occurrence in titles or abstracts, pass the requested phrases through
   `exact_terms` and report the returned `match_evidence`.
3. Always read `review_scope`. State the screened count, screened date range, and whether another
   API page exists. Never describe `api_total_count` as though every result was reviewed.
4. Show candidate patents with title and application/publication/registration numbers, then let the
   user choose what to inspect. Display announcement (공고) numbers separately when present.
5. Clearly separate KIPRIS-returned fields, deterministic exact-match evidence, and model
   interpretation. Label technical-relevance commentary as model interpretation.
6. Use `get_patent` only when detail is needed. Identifier matching is exact, and the tool does not
   download the full-text PDF or expose claim text in an ordinary detail request.
7. Use `get_representative_drawing` only after the user asks for the representative drawing.
8. Use `read_fulltext` only after an explicit request to read the full text/gazette, analyze claims,
   inspect the description/embodiments/drawings, or retrieve specified PDF pages.
9. Reuse cached results and do not repeat KIPRIS API calls without need. Free accounts have a
   combined monthly call limit. Continue to another search page only when the requested coverage
   requires it and disclose each additional page reviewed.
10. If a large full-text response has `has_more: true`, continue with `next_chunk` only when needed.
11. `get_usage_stats` is a local estimate, not KIPRIS account-authoritative quota data.
