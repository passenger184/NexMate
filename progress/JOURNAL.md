# progress/JOURNAL.md — Dated Work Log

Append a short entry per work session. Newest at the bottom. Keep entries
factual and specific — what was done, what was tested, what assumption was
made and why (per `AGENTS.md`'s guidance on low-stakes ambiguity).

## [2026-08-23]

- Session 1 (scaffolding): spec docs, ADR log created.
- Session 2: researched doc sources + stack APIs before coding (researcher
  agent). Key findings: git-repo docs dead → crawl docs.frappe.io `{url}.md`
  markdown alternates; MarkdownNodeParser has no size cap → hybrid resplit;
  litellm reads OLLAMA_API_BASE natively, we map OLLAMA_BASE_URL explicitly
  in generator.py instead. Logged as ADRs in DECISIONS.md.
- Built `ingestion/scrape_or_load_docs.py`: sitemap crawl (1,836 matching
  URLs), `{url}.md` fetch with canonical-redirect fallback and out-of-scope
  guard. Two bugs found and fixed during verification: (1) fallback fetched
  canonical HTML because `.md` suffix missing; (2) first fetch after
  refactor dropped the `.md` suffix entirely. Final corpus: **1,606 pages**
  cached under `data/raw_docs/`; 174 permanent failures (dead sitemap
  entries + aliases now redirecting to other Frappe products) recorded in
  `_failed_urls.txt`. Full re-crawl exits 1 by design (fail loud) due to
  those permanent dead ends.
- Built `ingestion/chunk_and_embed.py`, verified on 15-page smoke test
  end-to-end into cosine-space Chroma.
- Installed pinned deps on Python 3.14.4; installed CPU-only torch from the
  PyTorch CPU index BEFORE requirements.txt to avoid ~4GB of CUDA wheels
  this box will never use (README must tell setup users the same two-step
  install).
- Wrote `rag/retriever.py`, `rag/generator.py` (single litellm call site,
  grounded-only system prompt, citation markers), `service/main.py`
  (/ask contract per spec). Syntax-checked only — runtime test pending
  embed completion. Assumption logged: confidence thresholds 0.55/0.35 are
  placeholders to calibrate against EVALUATION.md's negative cases.
- Assumption: versioned subtrees (/erpnext/v13|v14|v15/) excluded from
  Phase 1 corpus to avoid mixing conflicting version guidance without any
  version-detection to disambiguate (DECISIONS.md).
- Full run in flight at session end: 44,279 chunks embedding into Chroma
  (~30 min remaining). Chunk stats flagged for follow-up: max 4,751 chars
  (> bge 512-token window → truncated embeddings), min 3 chars junk stubs.
- Full-corpus index iterations (all embedded into cosine-space Chroma):
  v1 44,279 chunks — probe exposed two corpus defects. (a) Wiki alias URLs
  serve `{alias}.md` with 200 instead of 404, so pages were double-cached
  under old+new paths: 1,606 files were only 1,000 distinct docs; fixed by
  canonical-URL dedupe in `_load_documents` + physical prune. (b) Ten wiki
  pages embed screenshots as multi-KB base64 data-URIs; those became
  ~19k gibberish chunks whose near-identical vectors flooded top-k for
  unrelated queries (Sales Return FAQ dominating "override a controller").
  Fixed by stripping data-URIs at load time (`[image]` placeholder).
  v3 clean index: **1,000 docs → 7,424 chunks**; also dropped 551
  sub-50-char stub chunks.
- Retrieval tuning per spec's "tune k by manual testing": bge query-prefix
  instruction tested and rejected (no ranking improvement); RETRIEVAL_K
  raised 5→8 after k=10 probes showed relevant pages at ranks 6–7;
  query-time best-chunk-per-document dedupe added to stop one page's
  sections crowding top-k. Result: 12/15 eval questions retrieve clearly-
  relevant material top-3. Known misses logged in CURRENT.md.
- Confidence thresholds recalibrated from measured distributions:
  dev 0.766–0.848 vs negatives 0.623–0.719 → high≥0.73, no_match<0.60.
- Wrote `.env` from example; Ollama health check FAILED from WSL at all
  four candidate addresses (localhost/127.0.0.1/NAT gw/DNS IP). Session
  paused awaiting user action on Windows side or provider switch.
- (same session, continued) User made Ollama reachable at
  http://172.30.224.1:11434 (NAT gateway). Installed models: phi4-mini,
  qwen2.5-coder:7b; llama3.1:8b NOT installed — used qwen2.5-coder:7b via
  .env only, no pull needed.
- Live /ask verification loop with three prompt/threshold iterations:
  (1) phi4-mini echoed context passages verbatim → added anti-echo rules;
  (2) phi4-mini then over-declined on partially-covered questions (e.g.
  frappe.whitelist, whose explanation IS in corpus across rest_api.md +
  ajax-call pages) → allowed partial answers; switched to
  qwen2.5-coder:7b which synthesizes properly; (3) negatives initially
  classified "low" and spent an LLM call to decline → raised LOW cutoff
  to 0.72 so off-domain questions no_match deterministically.
- Discovery of the phase's key failure mode: on "override a controller"
  (retrieval miss, top score 0.766 from Credit-Limit keyword overlap)
  qwen2.5-coder fabricated a confident, plausible, UNGROUNDED answer —
  exactly what PROJECT.md forbids. Mitigation: HIGH threshold raised to
  0.80 (mediocre retrieval → "low" label) + anti-keyword-overlap prompt
  rule; fabrication persists at "low" confidence. Root cause is bge not
  surfacing override_doctype_class for this phrasing; hybrid keyword
  search logged as the future fix.
- Final live sweep: 15/15 dev questions answered through POST /ask,
  13 grounded+cited correctly; 3/3 negatives → no_match/empty sources.
- Model note: generation quality is highly model-dependent (echo vs
  decline vs synthesize); recorded so future model swaps get re-tested.

## [2026-08-23] — session 3: RAGAS baseline, Frappe app, README (Phase-1 DoD)

- Re-indexed (v4) to pick up title cleanup; same 7,424 chunks.
- Frappe app built from researcher-verified v15/v16 conventions: flit
  pyproject skeleton, modules.txt/patches.txt, hooks (app_include_js/css +
  extend_bootinfo), boot.py exposing copilot_api_base from site_config,
  vanilla-JS sidebar bundle with XSS escaping, sources list, confidence
  badges, distinct no_match styling. NOT bench-tested — no bench here.
- FastAPI gained CORS middleware (COPILOT_CORS_ORIGINS env, default `*` —
  acceptable because service binds localhost and holds no secrets).
- RAGAS baseline recorded (see CURRENT.md table): faithfulness 0.992,
  answer_relevancy 0.941, context_precision 0.562. Judge noise caveats
  noted per-row in the results JSON.
- Dependency archaeology for ragas: latest (0.4.x) requires scikit-network
  → no cp314 wheel + no compiler on this box → pinned ragas==0.2.15; that
  needed the 0.3-era langchain family (1.x removed chat_models.vertexai);
  ragas 0.2.x then broke under Python 3.14 asyncio (wait_for/timeouts
  task-context) → scoring isolated into `.venv-eval` (uv-managed Python
  3.12). Two-phase harness: `generate` (main venv) then `score` (.venv-eval).
- Flagged additions beyond the locked stack: ragas+langchain family
  (sanctioned by ARCHITECTURE "Evaluation: RAGAS"), uv as a dev tool only,
  requests/python-dotenv already noted earlier.
- Wrote root README (clean-machine setup incl. CPU-torch-first install,
  two-phase eval commands) + frappe_app/README.
- DoD checklist: all items done except real-bench verification of the
  sidebar (impossible on this box) — stated honestly in CURRENT.md.

## [2026-08-24] — session 4: verification run + hybrid retrieval rebuild

- Tester-subagent independent verification (live service, HEAD d3538e3):
  9/15 clean, Q3 fabrication confirmed fixed by the tightened gate, but the
  gate caused a coverage regression (Q5/Q6/Q15 refuse at 0.788-0.797 vs
  0.80) and N2/N3 negatives return low+sources instead of no_match; Q7/Q12
  citation/grounding defects; one stale /erpnext/v13/ page found embedded.
  Findings logged in CURRENT.md; DoD item 2 declared failing.
- Implemented hybrid retrieval per the pre-logged plan: in-house Okapi BM25
  over the Chroma corpus (no rank-bm25 dep), RRF fusion, second-chunk-per-doc
  rule for near-tied lexical evidence, suffix-folding tokenizer. Iterations:
  - First coverage-veto design used IDF-weighted term coverage but weighted
    unseen query terms at ZERO -> fabricated-feature negatives passed the
    veto. Fixed: unseen terms weigh max-IDF; plus a dedicated veto for terms
    absent from the entire corpus (df=0 is the fabrication signal; merely
    rare jargon like 'orm' df~10 must NOT veto - first attempt at an
    idf>=6 threshold veto broke Q7/Q14 and was replaced by the df=0 rule).
  - Header-boost experiment REVERTED same session: boosting title/section
    matches let every page titled '*controller*' sweep Q3's rankings and
    buried hooks.md deeper. Replaced by FUSION_KEYWORD_WEIGHT=1.5 +
    DOC_SECOND_CHUNK_MIN_RELATIVE_BM25=0.9, which admits the winning section
    of a multi-section page when siblings tie lexically.
- Gate recalibration on measured distributions: rescue band cos>=0.74 with
  cov>=0.45; final probe separation: 15/15 positives high, 3/3 negatives
  no_match (data/sweep_2026-08-24_hybrid_v2.json).
- Incident during v13 purge: my naive '/erpnext/v' substring filter matched
  /erpnext/v(aluation|at|olunteer)... and deleted 5 legitimate chunks;
  repaired by re-embedding those pages through the standard pipeline
  (index 7424 -> 7405 -> 7410). Root cause fixed properly with
  config.is_excluded_doc_path() now shared by crawler AND loader (the
  crawler had the same latent bug since the pattern was introduced).
- Generator: added verbatim-identifier prompt rule + deterministic
  backticked-identifier grounding check with ONE corrective escalation
  (steered toward replacement-over-deletion after the first wording made
  the model decline instead of substituting on_update for after_save).
- Final full live sweep: 15/15 high confidence, all with sources and inline
  [n] markers; 3/3 negatives exact no_match shape (empty sources, ~1s,
  no LLM call). Grounding spot-verified against corpus text via grep:
  Q12 bench commands verbatim in bench-commands-cheatsheet.md /
  frappe-commands.md / bench-procfile.md; Q7 before_migrate/after_migrate in
  hooks.md and 'clean and map the data' steps verbatim in
  accounting-migration-overview.md; Q10 integration-user/API-credentials
  verbatim; Q15 System-Settings traceback toggle verbatim in security-faqs;
  Q3 answers extend_doctype_class from hooks.md (corpus marks it preferred
  in v16+); Q6 answers on_update per executing-code-on-doctype-events.md.
- New tooling: evaluation/retrieval_probe.py prints fused scores + gate
  decision for the whole question set (used for calibration).
- Assumption logged: negative-test expectation is the DESIGNED behavior -
  N2/N3-class probes now return no_match+empty sources via the df=0 veto,
  not the old low+sources shape; EVALUATION.md's letter ('must correctly
  decline') and letter-of-contract both satisfied.
- Not done this session: RAGAS re-score post-retrieval-change (baseline
  stands; harness ready), real-bench sidebar install (still impossible here).

## [2026-08-24] — session 5: Phase 1 closed, Phase 2 opened

- RAGAS re-score attempt: generate phase completed against the hybrid
  pipeline (data/ragas_samples_2026-08-24T11:32:30Z.json — 15/15 rows,
  all confidence=high, 8 contexts each; harness bug fixed first:
  ragas_eval.py still called classify_confidence with the pre-hybrid
  signature). Scoring phase (~40 min) was launched detached and then
  ABORTED mid-run by user order: Phase 1 is functionally complete enough;
  drop bench install + re-score. Samples file kept so a future session
  can score it directly without regenerating (command in CURRENT.md).

  **RECOVERY 2026-09-09 (session 20):** the scoring phase had in fact
  COMPLETED on 2026-09-08 — `data/ragas_baseline_2026-08-24T11:32:30Z_124955.json`
  exists with timestamp 2026-08-24T11:32:30Z, but no session ever logged it.
  Verified before recording: (1) result rows match the samples file
  row-by-row (questions, answers, contexts, ground_truth all identical);
  (2) means recomputed from raw rows = stored values exactly (0.734/0.939/
  0.564). Env confirmed reproducible: ragas 0.2.15, .venv-eval Python
  3.12.14, judge qwen2.5-coder:7b reachable via OLLAMA_BASE_URL,
  bge-small embeddings cached. NO new score run was needed — the artifact
  was complete; it was a logging gap, not a scoring gap. Per-row detail:
  faithfulness 8/15 valid (5×1.0, Q3 0.0, Q7 0.5, Q11 0.375; Q12–Q15 all
  NaN = judge JSON-parse failures on the small local judge); answer
  relevancy 11/15 (Q12–Q15 NaN); context precision 9/15 (Q10–Q11, Q12–Q15
  NaN). Pre-hybrid for comparison: 0.992 (12 valid) / 0.941 (15) / 0.562
  (15). CURRENT.md RAGAS section rewritten with the post-hybrid table as
  the recorded baseline.
- Researcher-subagent invocation for the runbook failed twice with
  provider network errors; fell back to direct read-through of the
  evaluation harness instead (same outcome, no code risk encountered).
- ROADMAP.md phase pointer moved to Phase 2 with an honest Phase 1 status
  line (functionally complete, user-accepted; deferred items listed).
- Phase 2 Task 1 outlined in CURRENT.md: PROJECT_ROOT config + canonical
  symlink-aware path-safety helper + Tier-1 read_file + traversal-rejection
  verification, per docs/PHASE_2_SPEC.md and SECURITY.md guardrails.

## [2026-08-24] — session 6: docs audit + Phase 2 Task 1

- Full doc-set audit at user request (all 15 .md files + opencode.json).
  Fixes applied: AGENTS.md duplicate "5" in read order, stale PHASE_1_SPEC
  references made phase-agnostic, ADR location corrected to DECISIONS.md
  (the `decisions/` dir it named was empty); EVALUATION.md Phase-1 DoD
  boxes ticked to match tester-verified reality; UI_SPEC.md pointed from
  nonexistent MEMORY_SPEC.md to PHASE_4_SPEC.md; README bench-install typo
  (erpnot->erpnext); SECURITY.md current-phase section refreshed for the
  Phase 2 transition; CHANGELOG.md backfilled with real history;
  opencode.json instructions now include CHANGELOG.md (restart needed to
  take effect). No guardrail-weakening changes anywhere.
- Phase 2 Task 1 built and verified. Design decision logged here rather
  than as an ADR (implementation detail, not a stack choice): path safety
  is resolve-THEN-verify — Path.resolve() collapses symlinks/'..' before
  containment is checked against resolved PROJECT_ROOT — so a symlink
  inside the root pointing outside is rejected on its DESTINATION.
  Rejection raises with both the requested and resolved paths (loud, no
  sanitization/redirect), per SECURITY.md wording. In-root symlinks are
  allowed (they're legitimate project structure).
- tools/files.py caps reads at MAX_READ_FILE_BYTES (1MB default) instead
  of truncating silently — truncation would corrupt any code explanation
  built on it; raising the cap is a deliberate act. Strict UTF-8 decode:
  binary content refuses loudly rather than returning mojibake.
- Verification: 15/15 stdlib-unittest cases green; live curl checks via
  restarted service — real file OK, ../..-traversal / /etc/passwd /
  symlink-out all HTTP 400 with explanatory detail, missing file 404,
  oversized/binary covered by unit tests. Spec DoD item "path-traversal
  attempt verified rejected, not silently redirected": done.

## [2026-08-24] — session 6, continued: Phase 2 Task 2 (Tier-1 search + explain)

- search: git ls-files --cached --others --exclude-standard as the file
  universe (gitignore-aware AND includes new untracked files — the two
  naive alternatives each fail one way). Regex-first with silent literal
  fallback (declared in the response), grep-style case-sensitive default.
  Every listed file re-scoped through resolve_in_project before reading —
  the gitignore filter is a quality feature; pathsafe remains THE
  boundary. Honest counters for skipped binary/large and truncation.
- explain: term extraction (quoted > identifier-length-ranked > noise-
  filtered), then scoring = position-weight x specificity(x3 for
  snake/CamelCase) x per-term match count CAPPED AT 5. The cap matters:
  first live iteration let 'response/client/parse' hit-storms in ingestion
  scripts outrank service/main.py for a read_file KeyError description;
  after the fix service/main.py:194-218 ranks #1 and the walkthrough cites
  only real identifiers. Excerpts window around hits; sources report the
  true excerpt span (min/max-of-hits spans were misleadingly wide).
- LLM access via rag.generator._complete + _ungrounded_identifiers reuse —
  still exactly one litellm call site in the codebase; explain's prompt
  requires `path` + plain line-number citations so the backtick grounding
  net stays compatible.
- Zero-hit or zero-term descriptions decline WITHOUT an LLM call (asserted
  by tests), matching the /ask no_match philosophy for Tier 1.
- Verification: 30/30 unittest (incl. decoy-file regression + excerpt-span
  tests); live search 18 hits/65 files with .env excluded; live explain
  grounded walkthrough of the read_file flow.

- Phase 2 Task 3 (Tier-2 edit flow): two-endpoint design over an ephemeral
  server-side proposal store (uuid id, 15-min TTL, 50-slot cap, one-shot on
  apply). Gate ordering refined during testing: the clean-tree check is
  target-aware — an untracked TARGET file gets the precise "not in version
  control" refusal (with git add guidance) instead of a generic
  commit-or-stash, because '?? <target>' in porcelain IS the dirt; apply
  re-checks tracked -> stale-content -> clean in that order so a changed
  target reports stale_proposal (the diff the user saw is void) even when
  unrelated dirt also exists. find must match exactly once; ambiguity
  refused with observed counts — this caught ME twice live when my own
  find strings ignored line-wrapping (0 occurrences), which is precisely
  the sloppy-edit class the gate exists to stop.
- Live end-to-end per DoD: prerequisite commit of session work first
  (ae49a87 — the clean-tree gate correctly refuses otherwise), then three
  real doc-drift fixes through the full propose->diff->confirm->apply->
  commit cycle: 8a520b3 (README chunk count 7400->7410 post-purge),
  9552c00 (README retrieval description matches hybrid RRF reality),
  c986988 (DEVELOPMENT gains the unittest command). Each verified as its
  own single-file commit via git show --name-only.
- Live refusals demonstrated: dirty-tree 409 naming the stray file,
  .env ignored-file 400 (won't touch secrets silently),
  confirmation-required 400, ambiguous-match 400 x2. Tree ended clean.

## [2026-08-24] — session 7: Phase 3 (Company Knowledge)

- SECURITY.md cloud-provider precondition checked before ingesting company
  material: GENERATION_PROVIDER=ollama (local) — no third-party exposure,
  no confirmation needed per the rule's wording.
- Assumption logged (spec said "ask what internal docs exist"): the repo's
  own markdown IS the internal-docs corpus on this box — root *.md +
  docs/*.md + progress/*.md as company_doc; user can point at external
  material later, ingest_project.py re-runs idempotently.
- ingest_project.py: stdlib ast boundary chunking for .py (no tree-sitter
  per spec), MarkdownNodeParser for .md, same resplit budget as public
  pipeline. Idempotent sync deletes only our_code/company_doc chunks.
- Two live-found bugs fixed during verification:
  (1) standalone module-docstring chunks lost best-per-document dedupe to
  symbol chunks → P1 got the intro without the mechanism and generation
  honestly declined; fix = merge preamble into first symbol chunk.
  (2) indexing our own journals put past negative probes in-corpus:
  auto_sync_with_jupiter df=4 defeated the df=0 veto AND an earlier
  leftover unconditional-rescue block (stale duplicate from the Phase-1
  gate edit) kept it high after the rare-term guard was added. Both fixed;
  N2 now low+sources (honest decline). Lesson: when editing gate ladders,
  grep for superseded blocks.
- Also: corpus_df initially looked up unfolded surface forms (pathsafe →
  pathsaf phantom df=0); normalize inside corpus_df. And uvicorn must be
  launched with setsid like any long-lived child — a timed-out parent
  shell otherwise takes the service down with its process group mid-probe.
- Phase 3 sweep saved to data/phase3_sweep.json (P1–P6, D2, negatives).

## [2026-08-24] — session 8: Phase 4 (Project Memory)

- Session store: JSON files under data/sessions/, id validated against a
  strict pattern BEFORE any path composition (traversal-proof), budgets
  applied at read time, atomic writes via tmp+replace. Both sides of an
  exchange stored per /ask call.
- Key design find: per-turn retrieval runs before generation, so pure
  anaphora ("which constant did you cite?") refuses at the gate before
  memory can matter. Added condense_followup — one LLM call rewriting the
  follow-up against history BEFORE retrieval; all gates then run on the
  rewritten query unchanged. Two prompt iterations: v1 paraphrased
  ("dampens" vs corpus "dampener") and kept filler ("which named..."),
  sinking IDF-weighted coverage to 0.365 < 0.45 despite cos 0.756 and the
  right #1 source; v2 demands verbatim symbols + no scaffolding. Turn-2
  with this specific small model still won't copy RRF_K; turn-3-style
  rewrites referencing BM25_K1/BM25_B work and correctly answered RRF_K=60.
  Documented as model-compliance limitation, not architecture gap.
- Resolved-issue memory: ONE chunk per applied edit (motive + message +
  diff), url_or_path embeds commit hash so dedupe can't collapse multiple
  resolutions of the same file. apply_edit indexes AFTER the commit (edit
  already safe) but surfaces failures loudly in the response (`memory`
  field). Backfills use --context supplied from actual knowledge of why
  each doc fix happened — never invented.
- Live verification: continuity incl. second-order follow-up answered
  RRF_K=60 in config.py [3]; stateless control shows no memory;
  reset clears thread but resolutions still retrieve ("README wrong chunk
  count" → high, recounts 8a520b3); auto-index on real edit 6235935.
- Dirty-tree gate refused my own first README edit attempt because Phase 4
  implementation was uncommitted — correct behavior; committed prerequisite
  d21c9ed first, exactly as designed.

## [2026-08-24] — session 9: Phase 5 (read-only ERPNext API tool)

- User supplied live instance (localhost:8081) + API credentials; stored
  ONLY in .env (gitignored, verified zero diff). Connectivity verified
  BEFORE any code: ping -> pong 200; DocType/Customer read confirmed.
- Client design per SECURITY.md read-only rule: the module exposes only
  GET-shaped helpers — no post/put/delete exists to misuse (test asserts
  this). Segments percent-encoded with safe=""; traversal input becomes
  an escaped literal segment instead of a path. Auth header built per
  request from env; error bodies truncated to 300 chars and never include
  auth material. Response cap 2MB; timeout loud as ErpnextUnavailable.
- Live bug caught before sign-off: get_doctype_schema omitted the
  "DocType/" prefix so it silently queried /api/resource/{doctype} (the
  document LIST) and returned data=[] — looked like "no schema" instead
  of an error. Fixed by prefixing; lesson: empty-but-200 responses deserve
  suspicion when shape changes.
- Instance reality check: fresh dev instance — Customer/Item/Sales Order
  hold zero documents; User(1)/Role(3+)/Company(1) have data. Verified all
  three ops on what EXISTS: schema(Customer, 87 fields), list+filter
  (Roles disabled=0 -> 10), document(the instance's one real user, address redacted, full
  roles table). Administrator doc -> clean 403 passthrough (Frappe-
  enforced), which doubles as the permission-behavior check.
- 59/59 tests green. Endpoints: /tools/erpnext/schema|document|list.

## [2026-08-24] — session 10: Phase 6 (Orchestrator/router)

- Router design: deterministic hint overrides -> one LLM classifier call
  (strict JSON route) -> default rag on ANY failure. Routing may be wrong,
  never fatal. Version-awareness via cached read-only
  change_log.get_versions (TTL 600s): live Frappe 16.31.0 / ERPNext
  16.32.3 injected into rag + erpnext prompts; instance down degrades to
  status=unavailable with empty preamble, answers continue.
- ERPNext branch: LLM extracts {op,doctype,...} JSON; small model needed
  the fence/prose-tolerant parser + ONE corrective escalation (first live
  run returned conversational prose and the honest low-failure path fired;
  after escalation "0 submitted Sales Orders... [1]" works).
- Two retrieval findings fixed live:
  (1) FUSION_COMPANY_BOOST hijacked GENERIC how-tos — but removing it
  wasn't enough because (2) our own EVALUATION.md/PROJECT.md/ragas_eval.py
  quote eval questions verbatim, so global BM25 ranked them above the real
  tutorial. Fix = scope-aware retrieval: PROJECT_SCOPE_HINTS gate both the
  boost AND company-pool participation; generic questions search public
  docs only. /ask keeps legacy always-company behavior (its sweep passed);
  /orchestrate is scope-aware.
- Also fixed: code-route sources lost titles in shape mapping (explain
  returns path/lines keys); image-markdown leak into prose (prompt rule).
- Live matrix: erpnext schema + honest-zero count + code walkthrough with
  line spans + rag generic/scoped split + misroute guard all PASS; versions
  live in every response.

## [2026-08-24] — session 11: Phase 7 (Employee/User mode)

- Mode implemented as a parameter on the SAME orchestrator
  (handle_question gains mode), not a parallel pipeline — per ROADMAP's
  "restricted persona/prompt on the same orchestrator and knowledge base".
- Least-privilege mapping: code agent fully denied (route_how gets
  "+denied" suffix so the UI can badge it); erpnext schema op denied but
  document/list kept (employees ask about their DATA); rag retrieval
  forced include_company=False (internal engineering docs are developer
  material) + EMPLOYEE_SYSTEM_PROMPT: plain UI steps, no code identifiers,
  explicit contact-an administrator fallback, grounded+cited like the dev
  persona. Unknown modes refuse loudly.
- Subtle implementation choice: schema denial happens AFTER extraction so
  the refusal can name the actual DocType and redirect toward document/
  list phrasing; run_erpnext_branch gained preextracted param to avoid
  double LLM extraction calls.
- Live matrix: E1 public-docs how-to (Sales Invoice steps cited), E2 code
  denial, E3 schema denial with redirect, E4 live count "20 roles... [1]"
  (no filter -> total roles; earlier 10 was disabled=0 — consistent),
  developer control unchanged (87-field Customer answer).

## [2026-08-24] — session 12: Phase 8 (Write-capable ERPNext Agent) — ROADMAP COMPLETE

- Write capability lives in tools/erpnext_write.py, deliberately separate
  from the GET-only read client. Master flag ERPNEXT_WRITE_ENABLED checked
  at propose AND apply (proven live: 403 before enabling).
- Tier-2 pattern reused for data writes: exact preview (method+URL+body),
  one-shot TTL'd proposals, explicit confirmed=true.
- Pre-flight schema validation refuses unknown fieldnames before any HTTP
  call — live-proven with a typo'd fieldname (custmer_nme -> 400 listing
  it). Frappe ignores unknown keys silently, so this guard catches what
  the server would have swallowed.
- DELETE does not exist anywhere in the write module (test-asserted);
  multi-step actions are sequential individually-confirmed proposals.
- Server-validation honesty proven: Frappe rejected group-type
  customer_group and our error path surfaced its exact message; adapted by
  querying valid leaf groups from the instance itself.
- Audit trail verified: both live writes appended with env_label=staging,
  reasons, payload keys; update confirmed by read-back through the read
  tool ("Copilot Test Customer (renamed)").
- Two test Customers remain on staging (clearly labeled); deletable via UI.

## [2026-08-24] — session 13: sidebar rebuilt to UI_SPEC + testable preview

- User asked whether the UI matched docs/UI_SPEC.md and how to test it.
  Honest answer was no (Phase-1-minimal panel, jQuery-dependent). Rebuilt
  frappe_app/public/js/copilot.bundle.js dependency-free (~530 lines) and
  rewrote copilot.css to Frappe-var-with-fallback tokens. Preview page at
  GET /ui/preview.html (FastAPI StaticFiles mount of frappe_app/public)
  loads the identical bundle, so everything is browser-testable here.
- Approval cards bring SECURITY.md's Tier-2 flows INTO the chat: /edit →
  unified diff card (Approve & Commit / Reject); /newdoc//editdoc → ERPNext
  write preview cards with env label + reason shown before Approve.
- Writes-enabled re-proven live post-rebuild: propose returned proposal_id
  + env=staging WITHOUT applying (no side effects; expires via TTL). The
  earlier 403 in reports was the pre-enable proof, not current state.
- node --check caught one real syntax error (over-escaped quotes in a JSX-
  free template string) before deployment; fixed.

## [2026-08-24] — session 14: UI error-banner contradiction fix

- Report: `/read` showed "Can't reach the assistant" AND "No such file…"
  for one request. Root cause: submit()'s single catch fed every rejection
  into appendError, which unconditionally prepended connectivity prose —
  so a correct HTTP 404 application error was wrapped in a false claim
  that the service was down. Not a double render; one banner, two claims.
- Fix: post() tags HTTP errors (isServerError+status); appendError takes
  opts.kind — server errors render a neutral amber banner with ONLY the
  server's message ("Request failed (HTTP 404). No such file…"); network
  failures keep the red connectivity banner. Catch passes flag through.
- Verified with the bundle's actual functions (extracted + node-eval)
  against real live-service bodies: 404 read, 400 traversal, 422 array
  all render single coherent messages; TypeError fetch failure and
  non-Error rejections keep connectivity wording.

## [2026-09-03] — code-route fabrication fix (reported live)

- Report: "what files are inside the project" (route=code) returned
  architecture-vision prose presented as current reality PLUS invented
  "Error/Unexpected Behavior" and "Recommendations" sections quoting a
  "developer mentioned" comment existing nowhere. Reproduced live
  verbatim before fixing.
- Root causes: (1) EXPLAIN_SYSTEM_PROMPT asserted every input is an
  error description — false premise forcing non-error questions into
  the error template (same class as Q3/Q9); the identifier grounding
  net cannot catch plain-prose inventions like fake quotations.
  (2) Retirement gap: no listing capability existed, and nothing marked
  ARCHITECTURE.md/ROADMAP.md/FUTURE_MULTI_WORKSPACE.md as vision.
- Fix: deterministic `looks_like_error` classifier selects between the
  (hardened) error prompt and a new CODE_QA prompt that forbids error
  framing, invented sections/quotations, and requires vision docs to be
  labeled planned-not-built; `_VISION_DOCS` suffix in passage headers;
  `_looks_like_listing` + deterministic `list_project_files` tree answer
  in the orchestrator code branch (employee denial stays first).
  Misclassification degrades gracefully both ways by prompt design.
- Tests: 10 new (classifier true/false, prompt selection incl. the exact
  reported question, vision label, listing detection + live-index answer,
  employee listing denial). Full suite 98/98 green.
- Live re-verified: reported question now returns the real 81-file tree
  with no vision docs and no error sections; a genuine KeyError report
  still gets a grounded diagnosis from real excerpts.

## Session 14 — UI visual restyle per docs/UI_VISUAL_SPEC.md

- Self-check restatement: the panel read as a generic SaaS chat widget
  (white cards, blue accent, pill badges, tracked-out uppercase labels,
  shadowed toggle/panel, GitHub-green/red diff). Plan was to convert it
  to an ERP-diagnostic instrument: ink-navy surfaces, hairline borders,
  amber as the single accent, teal strictly for trust, rust strictly for
  caution. Audit confirmed the generic defaults present, so the full CSS
  was rewritten rather than patched.
- What changed and why: token table from the spec verbatim
  (--surface-base #12141C etc.); shadows removed (toggle/panel now
  hairline-bordered); all four uppercase+tracked labels reverted to
  normal case; pill confidence badges became status LEDs (dot + short
  label); middle-dot-joined meta strings replaced (route "via rag
  (heuristic)", comma-joined sources/version); diff view rebuilt as a
  terminal diff with per-line colored gutters at 12% fills; citations
  muted with monospace paths; approve button moved to amber (single
  accent), committed-confirmation stays teal; user bubble flattened to
  an amber-tint hairline box. Slide-in kept short/decisive; approve
  commit sweep added; both gated behind prefers-reduced-motion. Kept
  `font-family: inherit` for Desk-typography matching (spec asks to
  check what Desk uses — no bench on this box, so inheritance is the
  honest best-effort); system mono stack lists JetBrains/IBM Plex Mono
  first with ui-monospace fallback when absent.
- One deliberate deviation logged: UI_SPEC.md says use Desk's CSS vars
  and don't hardcode hex; UI_VISUAL_SPEC.md mandates exact dark hexes
  and explicitly wants the panel to stand apart from Desk's light
  chrome. Followed UI_VISUAL_SPEC (newer, more specific) for colors.
- Verification: node --check clean; full avoid-list grep clean; 15/15
  DOM-harness checks pass against a stub that boots the real bundle
  (toggle/panel, LED, route/source/version rendering, copy buttons,
  diff gutters, approve sweep, write-card casing, server-vs-network
  error banners).
- Harness caught a REAL pre-existing bug the suite missed: /newdoc
  parsed its JSON from the wrong regex group (the /editdoc name slot),
  so every /newdoc failed with "Payload is not valid JSON." Fixed by
  reading group 3 unconditionally; covered by the new harness check.

## Session 15 — UI rebuild to docs/UI_VISUAL_SPEC_updated.md (literal)

- The updated spec supersedes the amber instrument-panel direction
  entirely: rebuilt `frappe_app/public/css/copilot.css` to its exact
  token table (`--panel-bg #15171C` … `--danger #E5484D`), `#2E6FF2` as
  the only accent (user bubble, send arrow, focus rings). Removed per
  spec: orange Send button (now icon-only accent arrow SVG), blue
  mode-dropdown fill (neutral + custom muted chevron), all shadows,
  all tracked-out uppercase labels, middle-dot-joined meta strings.
- Structural changes the new spec forced in the bundle: citation pills
  now read `[n] path` in monospace directly under the answer (separate
  numbered sources list deleted); confidence is a quiet inline row
  BELOW the pills (checkmark/success, warning/danger) and the old
  low/no-match callout boxes are gone; diff card header follows the
  literal "Proposed fix — <file>" pattern; approve is #F2F3F5/#15171C,
  reject is ghost, equal-width flex.
- Judgment calls (low-stakes, spec-silent): toggle button went neutral
  surface-card circle (accent is restricted to bubble/send/focus, and
  amber was banned); non-http pills expose section detail via tooltip;
  write-card keeps its existing content under the same muted header
  treatment; header title set to the spec's literal "ERPNext copilot"
  casing. UI_SPEC tap-to-open behavior preserved for http pills.
- Constraints preventing exact verification: no browser/screenshot
  tooling on this box, so instead of screenshots — 21 DOM-harness
  assertions (`/tmp/opencode/ui_smoke.js`, throwaway) booting the real
  bundle against a stub DOM, all passing; `node --check` clean; served
  bytes from GET /ui/* verified byte-identical to disk. Desk font
  matching still best-effort via `font: inherit` (no bench here).
- Harness caught one REAL pre-existing bug: `/newdoc` read its JSON
  from the wrong regex capture group, so every /newdoc failed with
  "Payload is not valid JSON." Fixed (group 3 unconditionally) and
  covered by a harness check.

## Session 16 — live-testing round, five bugs fixed

- (1) Markdown nested lists flattened into one numbered list with blank
  filler lines — the old code stripped indentation with `^\s*` regexes and
  wrapped runs by first-item type. Replaced with an indent-aware block
  parser (`renderLists` in the bundle): nesting preserved, blank lines
  tolerated inside lists via lookahead, ordered/unordered runs never
  mixed, continuation lines join their item.
- (2) Citations rendered as raw malformed markdown (`[[1]text](url)`).
  Two-layer fix: SYSTEM_PROMPT + EMPLOYEE_SYSTEM_PROMPT now forbid
  markdown-link citations (bare [n] only, UI renders pills from the
  structured sources array), plus a deterministic rewrite net mirroring
  the identifier-grounding pattern for when the small model slips anyway.
- (3) Short-input validation note firing repeatedly — consecutive
  identical system notes now collapse in `systemNote`. (Exact triple-fire
  trigger not reproduced; the dedupe fixes the symptom class regardless
  of whether the cause was key auto-repeat or rapid taps, since the guard
  path never set the busy flag.)
- (4) Classifier routed "hey" to the ERPNext live-lookup tool. New
  deterministic greeting short-circuit in `handle_question` answers with
  no retrieval/tools/LLM (new `smalltalk` route, added to the response
  contract). Defense in depth: document-op extraction now requires a
  name, closing the hole where the tool ran with a missing argument.
- (5) Condensation carried the previous topic onto greetings/topic
  changes. New `should_condense_followup` gate: condense only with
  history AND an anaphoric reference AND a non-greeting; wired into both
  /ask and /orchestrate. Errs toward over-triggering (`just/cite/cited`
  count) since the condense prompt forbids adding facts.
- Tests: 15 new Python cases (greetings, anaphora gate incl. the exact
  reported phrasings, extraction name rule, prompt contract, citation
  regex shapes); persisted the DOM harness as
  `frappe_app/public/js/copilot.bundle.test.js` (`node <file>`, exit-code
  contract) with nested-list + note-dedupe sections. Full run: 113
  Python green + 25 node checks green.
- Live-verified all five against the restarted service: smalltalk route
  for "hey"; "hello" in-session answers as greeting with no Sales
  leakage; anaphoric control still condenses; answers carry bare [n]
  markers with zero markdown-link citations.

## Session 17 — NexMate naming pass (per PROJECT.md product name)

- Renamed UI-facing product references from generic placeholders to
  NexMate: sidebar header + toggle tooltip, smalltalk greeting
  ("Hey, I'm NexMate! ..."), standalone preview <title>/heading,
  README title + tagline, FastAPI OpenAPI title. Code identifiers
  (`copilot_api_base`, `localStorage` keys, app dir), comments, and
  historical CHANGELOG entries deliberately untouched.
- Fixed the node harness header check that asserted the old spec casing
  the rename replaced. Full run: 113 Python green + 25 node checks
  green; live-verified greeting, preview title, and OpenAPI title.

## Session 18 — NexPilot conversational-redesign continuation (recovery + fixes)

- Recovered the previous session's uncommitted redesign instead of
  restarting: Layer-1 exact fast-path, Layer-2 NLU classifier (6 kinds),
  capabilities.py registry, clarify/scope/troubleshoot routes, degraded
  path, input-validation fix, condense gate, telemetry, 29-case routing
  dataset + harnesses. Verified each claim against the diff before
  touching anything; no reverts, no duplicated functionality.
- Fixed the routing-eval harness (3 real bugs, all in the harness, none
  in the product): (1) NLU=None cases raised through the mock instead of
  returning None (the graceful-degradation value); (2) the `_complete`
  mock forbade calls the erpnext/conversational branches legitimately
  make — now returns canned text while rag/tools counters measure
  wiring; (3) mocks were addCleanup-stacked across cases so code-where's
  scripted decide_route leaked into later cases — now ExitStack-scoped
  per case. Dataset gained scripted `task_route` for live-balance and
  code-where (same philosophy as scripted NLU: understanding decisions
  pinned, wiring measured). Heuristics deliberately NOT broadened —
  "outstanding balance"/"where is X implemented" as substring hints
  would be the phrase list the redesign forbids; the live classifier
  handles them.
- Genuine product gap found and fixed: thin follow-ups ("why?") ignored
  the NLU topic at retrieval time. New `_anchor_thin_followup`: task +
  follows_topic + named topic + <=4 words retrieves as
  "<topic>: <question>". Self-contained questions untouched, so no
  contamination (covered by unit tests incl. greeting-after-topic).
- Live failure found and fixed: with the provider unreachable, NLU hung
  5+ min in litellm retries, making the degraded path unreachable in
  practice. `_complete` gained timeout/num_retries params (defaults
  unchanged for answer generation); NLU uses NLU_TIMEOUT_SECONDS=20 +
  num_retries=0 (the corrective re-ask is the retry). Worst-case
  provider-down is now ~40s to honest clarify, not silence.
- Added ok/okay/got it to the exact ack fast-path (same canonical-token
  class as existing entries, full-match only — not a phrase list).
- Verification: 133 Python green (was 128 + 5 failing) + 26 node green.
  Live on :8001 with Ollama DOWN: hey/hi/bye/thanks/ok instant
  smalltalk; hii/invoices/why honest clarify/degraded ~40s; blank input
  clean 422; session invoices->clarify then hey->smalltalk (no
  contamination); versions live (Frappe 16.31.0 / ERPNext 16.32.3).
  BLOCKED: full 16-message NLU verification (Ollama at .env address and
  current nameserver both unreachable; no generation calls possible).
  Next session with Ollama up: rerun the 16-message matrix live.

## Session 19 — condenser version-echo injection found and fixed

- Injection point (measured, not guessed): turn-1's assistant answer
  carries the version authority ("...in ERPNext 16.31.0 and 16.32.3").
  `condense_followup` fed that verbatim into the rewrite context, and
  the small model copied the phrase into the refined query despite
  CONDENSE_PROMPT rule 5 forbidding it. Proved with a mocked
  `_complete` capture: identical echo in context, identical echo in
  output. Nothing downstream re-adds it — the contamination happens
  inside the condenser call itself. So the fix is at the injection
  point, not more prompt wording: `_scrub_version_echoes` strips only
  the version-number tokens (bare "in ERPNext" stays — it is a useful
  retrieval keyword), applied to assistant history turns before the
  context is built AND to the rewritten output as a backstop.
- `_classify_with_llm` inspected line-by-line: single `messages` build,
  two `_complete` calls = first attempt + corrective retry (the
  documented pattern, same as NLU/extractor) — no duplication, no dead
  validation, no cleanup needed. The earlier claim described code that
  does not exist in the working tree.
- Tests: 6 new `VersionEchoScrubTest` cases (digits-only scrub, context
  hiding, output backstop, history scoping). Full run: 145 Python green
  + 26 node green.
- Live probe (fresh session, restarted service with scrub loaded): Q1
  Sales Invoice how-to -> high (Sales Invoice docs); Q2 "what about
  Purchase Invoices?" -> refined "How do I create a Purchase Invoice in
  ERPNext?" -> high, Purchase Invoice docs, correct PO/supplier steps.
  Telemetry confirms no digit tokens in the refined query.

## [2026-09-17] — documentation reconciliation, progress handoff (Tasks 4.1/4.2)

- Scope: only `progress/CURRENT.md`, `progress/BLOCKERS.md` and this journal
  under `reconcile-architecture-and-production-hld`. Read proposal, design
  and tasks, the reconciled `ARCHITECTURE.md`/`ROADMAP.md`/`EVALUATION.md`,
  existing progress records and uncommitted progress diffs. Evidence basis:
  HEAD a7676ec plus the working-tree documentation reconciliation; this is
  source/document reading, not runtime verification or independent review.
- CURRENT now records the change IN PROGRESS and historical Phase 1–8
  acceptance with exceptions (2026-08-24), not a current phase or production
  readiness claim. Corrected stale "not started" phases, universal fallback,
  BM25 "cannot drift", RAGAS causality and preview-as-Desk overclaims.
  BLOCKERS now distinguishes pending documentary review from future
  implementation decisions and verification gates.
- Historical interpretation annotations: session 10's "ANY failure" applies
  to the old task-router summary, not the later NLU layer (failed NLU uses
  strong task heuristics or clarification). Sessions 18–19's "troubleshoot
  route" wording denotes an NLU kind, not an eighth response route. The
  29-case evaluation used mocked NLU; reported 145 Python + 26 Node checks
  are unit/mock and stub-DOM evidence. Session 18's outage is historical,
  not a current connectivity measurement. Session 19's later successful
  follow-up does not complete the full live conversational/NLU matrix.
- Sessions 13–15's browser-testable/UI conclusions refer to the standalone
  preview and stub-DOM checks, not verified Bench packaging or real Desk.
  The updated blue visual specification supersedes historical amber UI
  direction. Bench installation/assets/Desk remain unverified; Docker is
  planned. Live staging API results are not Bench/Docker delivery evidence.
- Preserved the user's existing uncommitted RECOVERY 2026-09-09 addition
  exactly, including artifact names, row details, dates and environment
  observations. No earlier journal entry was rewritten. That recovery is
  historical evidence, not a new score run or present provider-health check.
  Post-hybrid means remain 0.734 faithfulness (8/15), 0.939 relevancy
  (11/15), 0.564 precision (9/15), versus pre-hybrid 0.992 (12/15),
  0.941 (15/15), 0.562 (15/15). Changed coverage and self-judging prevent
  causal attribution: neither harmless judge noise nor regression is
  established. Q3/Q7/Q11 lows require independent per-question review;
  stronger judging and held-out cases remain future evidence requirements.
- Historical counts, installed versions, service availability and staging
  test-record observations do not establish today's inventory or settings.
  Session 3's "holds no secrets"/localhost CORS rationale is not current
  authentication evidence: later ERPNext clients use configured credentials.
  No credential or live configuration inspection occurred in this pass.
- Approved production direction means authenticated Frappe control/state
  ownership and separate private inference. It selects no physical tenancy,
  executor, protocol or ACL mechanism and grants no production-write or
  private-data cloud consent. Future contracts and runtime gates remain
  pending; MCP, Workbench and shared multi-workspace routing stay deferred.
- Documentary evidence: inspected the scoped diffs and reconciled claims
  against the HLD evidence matrix and evaluation methods. No tests, lint,
  model calls/downloads, network probes, runtime/configuration changes,
  data operations, commits, release or archive. Independent read-only review
  and final validation/outcome are PENDING with the parent; task checkboxes
  and HLD publication are outside this file ownership. The parent will
  append the final review outcome later; no Tasks 5.x completion is claimed.

## [2026-09-17] — documentation reconciliation, final acceptance (Tasks 5.x)

- Documentary acceptance COMPLETE for `reconcile-architecture-and-production-hld`.
  Two independent read-only content reviews (architecture/HLD fidelity and a
  fresh review after one earlier reviewer disclosed a /tmp script write
  outside the repository) plus a security review found no blocking
  documentation findings. The sole finding (extra blank line at EOF in this
  journal) was fixed and re-checked.
- Verification run by the parent: strict OpenSpec change validation
  (`openspec validate reconcile-architecture-and-production-hld --type
  change --strict --no-interactive`) PASSES; `git diff --check` PASSES;
  removal commit `a576c7b` for the four restored ADRs re-verified from Git
  history. Review coverage included R01–R20 traceability, current-vs-target
  separation, unresolved-decision register, restored-ADR provenance and
  preservation of the pre-existing 2026-09-09 RAGAS recovery entry.
- ALL 24 change tasks are now complete. The change is NOT archived and NOT
  committed — awaiting explicit user instruction. No runtime, configuration,
  dependency, deployment, model, service or data operation was performed;
  historical Phase 1–8 acceptance is not re-run and no production gate is
  passed. Remaining future gates (live NLU matrix, Bench/Desk/Docker parity,
  independent RAGAS judging, production contracts U1–U10) stay open in
  progress/BLOCKERS.md.

## [2026-09-17] — authenticated boundary documentation/evidence handoff

- Scope: README.md, DEVELOPMENT.md, progress/CURRENT.md, this journal and
  `openspec/changes/authenticated-frappe-control-plane/tasks.md` only.
  Read all five before editing; inspected proposal/design/three delta specs,
  appended ADR provenance, current config/auth/service/orchestrator/gateway/
  boot/bundle source and synthetic tests. Source basis is HEAD `3e060c3`
  plus the uncommitted boundary implementation, not a released artifact.
- README and DEVELOPMENT now distinguish authenticated chat-only Desk from
  legacy credential-gated APIs and dual-opt-in preview. Documented all
  inference/site configuration names/defaults, 64-hex non-repetitive key
  strength shape versus randomness, exact fixed site binding, empty role
  mapping without implicit admin elevation, and numeric `(0,900]` read
  timeout (300-second default, 5-second connect timeout), not total duration,
  cancellation or retries. Blank example-key assignment must be replaced
  or removed, not confused with unset. No real configuration was inspected.
- Documented public minimal `/health` versus readiness, sanitized failures
  without fallback, unavailable Desk tools/cards, local-only start-fresh,
  ignored stale responses without server cancellation, and unchanged
  transitional JSON sessions without ownership or ACL proof. The successor
  `frappe-owned-conversation-state` remains separately approved future work,
  not implemented: persistent Frappe records, user ownership, site association,
  caller-controlled ownership/JSON replacement and migration/compatibility.
- Supplied 2026-09-17 evidence, not rerun here: project `.venv` offline
  unittest discovery 190 tests OK with dotenv disabled and integrations
  mocked; Node harness 64 checks (26 preview + 38 Desk); syntax checks pass.
  Preliminary system `python3` discovery had 13 import failures with the
  wrong interpreter, superseded by the successful `.venv` run. Test sources
  are `tests/test_service_auth.py`, `tests/test_chat_boundary.py`,
  `tests/test_frappe_gateway.py` and the bundle harness. These are unit/mock/
  local-fixture and stub-DOM results, not live model or real Bench evidence.
- Marked 17/21 tasks checked from source plus supplied evidence: 2.1–2.3,
  3.1–3.5, 4.1–4.2, 5.1–5.3, 6.2, 6.4 and 7.1–7.2. Route inventory remains
  present in the service diff and inventory fixture. Rollback review is
  source/test-based: retain the inference gate and chat-only guard or disable
  Desk; synthetic mismatch/sanitized failure evidence is not an executed
  deployment rotation or rollback. No production bypass is a recovery path.
- Open tasks: 1.1 needs parent confirmation of validation chronology before
  implementation; 6.1 lacks user-supplied lint/typecheck commands (none found
  in the runbook/build metadata); 6.3 lacks authorized real Bench/Desk
  integration, including authentication/CSRF and assets; 7.3 awaits actual
  post-verification successor handoff. Parent final security and OpenSpec
  implementation reviews are still pending. No all-complete, full G2/M2,
  phase, production, release/write, ownership/ACL or cloud-consent acceptance.
- Documentary checks in this pass: strict OpenSpec validation
  (`openspec validate authenticated-frappe-control-plane --type change
  --strict --no-interactive`) and `git diff --check` passed. These structural
  checks are distinct from the pending final reviews. No runtime-test rerun,
  model/network/live service/deployment call, actual `.env` access, data
  mutation, new file, staging, commit or archive was performed.
- Preserved pre-existing CURRENT reconciliation/evidence and all previous
  journal entries, including the exact September 9 RAGAS recovery. Historical
  reconciliation was archived in `10d6c8e` under
  `openspec/changes/archive/2026-09-17-reconcile-architecture-and-production-hld/`;
  earlier unarchived/uncommitted statements describe that earlier handoff,
  not the active authenticated-boundary change.

## [2026-09-17] — authenticated boundary final bounded-review update

- Continuation scope: only progress/CURRENT.md, this journal and
  `openspec/changes/authenticated-frappe-control-plane/tasks.md`; README/DEVELOPMENT
  were already updated in the earlier handoff. Read all three before editing,
  re-checked the wording-fix sources (`orchestrator.py:366/382/406`,
  `tests/test_chat_boundary.py:236`) and prior progress records.
- Parent-reported review outcomes, 2026-09-17: strict OpenSpec validation
  before runtime implementation independently confirmed (task 1.1 checked);
  final read-only security review found no blocking finding; OpenSpec
  verification mapped 18 requirements and 51 scenarios, retaining
  incomplete-acceptance warnings. Recorded as completed bounded reviews —
  documentation/security/verification coverage only, not overall change
  acceptance and no fresh full pass of future runtime gates.
- Wording-fix evidence recorded as parent-reported: the last
  clarification/out-of-scope wording warning was fixed with scope-aware
  guidance and the additional regression test; the full project `.venv`
  rerun exited OK afterwards and the Node harness passed. The exact latest
  executed count is not inferred from source in this pass; 190 Python /
  64 Node remains the dated historical first full pass. No runtime suite
  was rerun by this documentation continuation.
- Task status: 18/21 checked (1.1 added). 6.1 stays unchecked — no
  applicable lint/typecheck commands were found in the runbook or build
  metadata and the user has not supplied any. 6.3 stays unchecked — no
  authorized real Bench/Desk integration evidence exists. 7.3 stays
  pending: the actual successor handoff follows verification; no new change
  was created and `frappe-owned-conversation-state` remains unimplemented.
- This pass performed no code/config edits, runtime-test reruns,
  model/network/service/deployment calls, `.env` access, data mutation,
  staging, commit or archive. Historical entries, including the September 9
  RAGAS recovery, are preserved unchanged.

## [2026-09-17] — authenticated boundary acceptance completion and authorized handoff (Tasks 6.1/7.3)

- Scope: only DEVELOPMENT.md, progress/CURRENT.md, this journal and
  `openspec/changes/authenticated-frappe-control-plane/tasks.md`. All four
  read before editing; all prior entries preserved unchanged. No code,
  configuration, dependency, runtime-test, model, network, service,
  deployment or data action; the target repository's `.env` was not read.
- User-supplied acceptance-session evidence, rerun by nobody in this pass:
  offline `PYTHON_DOTENV_DISABLED=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
  LITELLM_LOCAL_MODEL_COST_MAP=True .venv/bin/python -m unittest discover
  -s tests` → **191 tests OK in 1.628s** with a Starlette/httpx deprecation
  warning and no dependency changes; Node harness 64/64 (26 preview + 38
  Desk); `node --check` clean for bundle and harness.
- Tooling inspection (user-supplied): root/nested pyproject/package
  metadata, Makefiles, tasks, CI, scripts and documentation show Python
  lint, Python typecheck, JavaScript lint and JavaScript typecheck each
  **not configured**. Nested `frappe_app/pyproject.toml` is packaging only;
  `.opencode` dependencies are agent tooling, not application tooling. Per
  explicit user acceptance, task 6.1 closes on this not-configured basis
  (not passed lint); no tooling stack is invented or installed.
- Bench-environment inspection (user-supplied): a Bench exists at
  `/home/passenger/projects/frappe_docker/development/frappe-bench` with
  apps `crm`/`erpnext`/`frappe`/`hrms` and `sites/development.localhost`,
  but no `erpnext_ai_copilot` app directory; `bench`, `chromium` and
  `google-chrome` absent from PATH; `ss` showed only DNS listeners, not app
  listeners; bounded no-proxy curl to `http://127.0.0.1:8081` exited 7
  (connection refused, HTTP 000); `docker ps`/`version`/`compose` could not
  execute `/usr/bin/docker` (Input/output error), so container status cannot
  be determined from that CLI — not evidence of no containers globally. No
  install/start/config/migration/login/browser/model/ERP-data actions.
- Credential note: the operator shell read the adjacent `frappe_docker`
  `.env` through name-filtered output (nonsecret values visible, not
  reproduced here); the target repository's actual `.env` was not read; no
  credential use or change occurred.
- Security/scope status: the prior read-only security review (no blocking
  finding) and the latest independent final scope review (no out-of-scope
  runtime/dependency work) are recorded, not rerun.
- Task 7.3 closed by explicit user authorization as handoff ONLY despite
  pending Bench verification: the next milestone requires the separately
  approved `frappe-owned-conversation-state` change — Frappe-owned
  persistent records, authenticated user ownership, site association,
  persistence across inference restarts, removal of caller-controlled
  session ownership, explicit migration/compatibility strategy and eventual
  removal of the JSON store. Nothing was scaffolded or implemented. Task
  status: **20/21 complete; only 6.3 remains open** (all real
  authentication/CSRF, Desk actions, assets, preview and minimal-health
  integration checks unverified; synthetic tests do not substitute).
  This acceptance/handoff is not full G2/M2, production readiness, owned
  state, ACL isolation, release/production-write approval or private-data
  cloud consent. No tests, lint/typecheck installs, network/runtime changes,
  staging, commit or archive were performed by this pass. Strict OpenSpec
  change validation and `git diff --check` re-run clean after these edits.

## 2026-09-18 — Task 6.3 live Bench/Desk acceptance (scoped env repair + install + 12 checks)

User rescoped all Docker/Bench work to `~/copilot/frappe_docker_copilot_test`
only (other checkouts off-limits), then approved read-only container
inspection, then Phase 2–4 with explicit operational decisions (live-
container install, `host.docker.internal:8000`, test key, roles
`["Administrator"]`, timeout 30, dev-strict). No successor work.

- Phase 1/2: Docker Desktop had self-recovered (4.86.0, client/server
  29.7.2); project `frappe_docker_copilot_test` fully Up on :8081, image
  v16.33.0 (local `pwd.yml` diff: 8× image bumps + frontend 8080→8081, no
  secrets). No repair needed. `host.docker.internal` resolves in-container;
  container→host :8000 verified 200 before wiring.
- Phase 3 findings (container-side shims ONLY, repo untouched): (1) bench
  re-execs frappe commands under `env/bin/python`, so `pip install -e` must
  target the bench env in every python container; (2) model-sync imports
  `<app>.<modules.txt-entry>`, so an empty Desk-module submodule was added
  in-container; (3) `get_versions()` crashes without an `app_description`
  hook — added in-container, which unblocked Desk boot; (4) esbuild only
  discovers `public/` under `<app>/<pkg>/public`, so it was relocated
  in-container, after which `copilot.bundle.7NJBDU3K.js` built;
  (5) `sites/assets` symlinks to container-local `bench/assets`, so built
  files were mirrored backend→frontend for nginx (bundle+css 200).
  `install-app` completed (DB global, Module Def, hooks); `apps.txt` entry
  added as `get-app` would. Also learned: `bench set-config` stores
  strings unless `--parse` is passed (roles list + timeout number), and
  gunicorn workers cache site config across `clear-cache` — restart
  backend after config changes; one stale-worker flap briefly mimicked
  browser-mode-honoring and was disproven 3/3 post-restart.
- Phase 4: all 12 checks passed with live evidence (session-cookie + CSRF
  as Administrator; forged fields refused; `[]` mapping denies elevation;
  site-mismatch sanitized; 401s strict; health minimal; chat-only denials;
  Customer count 0→0; leak scans clean). Limits: generation LLM
  unreachable here (LiteLLM errors → safe degraded clarify), so cited-RAG
  generation is untested live; start-fresh button not clicked live. FastAPI
  stopped after the run; Bench left running with the app installed.
- Recorded in CURRENT.md (new section above); archived change/specs
  untouched; no commit/push. Full test-by-test table in the Phase 5
  report message.

## [2026-09-18] M4 acl-aware-knowledge-retrieval — implementation session

- Implemented coarse-grained retrieval ACL end to end: `rag/acl.py`
  (scope model, Chroma `$contains` predicates — found `$in` does NOT match
  array elements, pinned by test; fail-closed unstamped exclusion),
  `rag/generations.py` (manifests, atomic pointer swap, revocation ledger,
  fingerprint gate), `rag/egress.py` (deny-by-default choke point, marker
  harness, secret scrub), envelope scope in gateway + Frappe derivation,
  ingestion stamping with `--site`/`--collection`, staged-collection
  support in both pipelines.
- Live migration on the serving corpus: backfilled 7,410 public + 325
  project chunks (no re-embed, backup kept), seeded + verified + published
  `gen-1-m4` (384-dim fingerprint; fixed a dims-0 probing bug first),
  full deletion→rollback→revocation-refusal cycle, role grant/revoke
  immediacy, 15/15 held-out sanity, G3 regression re-passed. Test data and
  scratch generations cleaned; revocations file removed after the test.
- Notable live finding: Frappe `get_roles("Administrator")` returns ALL
  Role rows by framework rule, and a deleted Role left a stale entry in
  Frappe's own `roles` Redis hash until explicit `hdel` — revocation
  immediacy inherits Frappe cache invalidation; recorded as caveat.
  Generation LLM unreachable here, so chat-path retrieval stays
  unit/operator-probe covered. FastAPI stopped after the run; Bench left
  running. Suites: 256 Python OK, 67 Node PASS. No commit/push.

## [2026-09-19] M5 durable-tool-execution-audit — closure

- Hardened (fail-closed, owner-only, hash pre/site, Frappe ORM business-write, app-local code root, 4A self-contained import) and fixed 4B-FIX naive UTC (expiry/executed_at replace(tzinfo=None)) — offline 330 tests OK (1 skipped), 67 Node PASS, 8 OpenSpec strict PASS, git diff --check 0.
- Synced hardened source into live test container (docker cp 4 files, hashes match) and migrated M5 DocTypes (bench --site frontend migrate exit 0, 4 tables, 0 rows, no business writes).
- Live Phase 4B re-verification: NMTP-00006 pending (naive DB, hash 0a58ac…), approved→executing→succeeded (mock), rejected→bad_status, expired past -1 min→ExpiredProposal, 5 proposals/9 audits then cleaned to 0,0 via direct DB DELETE (test-only).
- Archived M5 change (openspec archive --yes) syncing 5 specs (audit-ledger, debug-transparency, durable-tool-execution, endpoint-access-control, frappe-api-gateway) and closed ROADMAP M4→M5 to M5→M6.

## [2026-09-19] M6 m6-open-source-packaging — closure

- Investigation-first packaging change (13/13 tasks): Option A preserved the monorepo (no move, no root shim); `apps.json` added with `directory: frappe_app`. Plain root-level `bench get-app` proven undiscoverable on bench 5.31.0 (`FileNotFoundError: .../apps/m6-getapp-test/setup.py` negative test; temp clone removed both sides).
- Live verification on site `test-fresh-clone` only (bench 5.31.0, Frappe 16.31.0, app 0.1.0): replaced stale pre-M5 container copy (`docker cp frappe_app`, `chown`, dropped `__pycache__`), `./env/bin/pip install -e` OK, `bench --site test-fresh-clone migrate` exit 0 (`Updating DocTypes for erpnext_ai_copilot: 100%`). Verified 4 DocTypes, 4 `tabNexMate%` tables, counts 0, `get_versions` title/description OK, installed-path import OK, synthetic proposal fail-closed with no row and no inference call. Note: bare `execute 'import ...'` is invalid bench syntax; valid dotted/get_attr forms used.
- Offline: `330` Python tests OK (1 skipped), `67` Node PASS, `py_compile` OK, strict OpenSpec validation passed, `git diff --check` clean. Frontend/shared site read only (4 DocTypes, 0 rows) — never migrated; no production deployment.
- Archived as `2026-09-19-m6-open-source-packaging` (synced `frappe-app-packaging`, `fresh-installation` + gateway non-regression into `openspec/specs/`); ROADMAP/CURRENT record M6 CLOSED with no active pointer.

## [2026-09-20] M7 production-readiness-decision — closure

- Review executed (18/18 tasks) under explicit per-step checkpoints (staging-only, local-only): G1–G7/R01–R20 inventory, VL-judge full re-score of recorded 2026-08-24 samples (45/45 jobs, 26/45 valid, precision n=1 unusable, NOT held-out, shared-lineage caveat), authoritative live NLU matrix 25/29 (4 named mismatches, 0 errors; prior model-absent run kept separate), ERPNext populated-data retrieval unverified, U1–U10 kept unresolved where found, O1/O5 confirmed, O2/O3/O4 unagreed, exclusions preserved.
- Final decisions (separate, evidence-only): release NOT READY, production writes DENIED/PENDING, cloud consent NO GRANT. No approvals granted, no implementation, no env mutation.
- Archived as `2026-09-20-production-readiness-decision`; ROADMAP/CURRENT record M7 CLOSED with no active pointer.

## [2026-09-26] Post-M7 orchestrated populated ERPNext retrieval — evidence

- Single developer-mode request through `orchestrator.handle_question` at staging `http://localhost:8081` as `nexmate.integration@example.com`: "What is the customer name of the Customer named Test?" → NLU `task` 0.8 → `erpnext`/classifier (`document`/`Customer`) → `GET /api/resource/Customer/Test` 200 in 0.05s → local `ollama`/`qwen2.5-coder:7b` payload-grounded answer with `[1]` citation (`tools.erpnext://Customer/Test`). 5 local model calls (built-in retries), no cloud, no writes, no code/config/data changes. Raw artifact `/tmp/live29/orchestrated_populated_evidence.json`, run 2026-09-26T05:32:30Z.
- Recorded in `progress/CURRENT.md` as post-M7 evidence closing the M7-era populated-retrieval gap for this capability only. Unchanged: M7 decision, normal-user Customer schema access (still 403-gated), full Developer Mode, production readiness/writes, cloud consent.

## [2026-09-26] Post-M7 project-state documentation reconciliation (docs-only)

OpenSpec change `reconcile-post-m7-project-state` (`skip_specs: true`, mirroring
the archived `reconcile-architecture-and-production-hld` convention). No
runtime code, test, model call, network request, migration, service action or
configuration change; no ERPNext or Docker action; no out-of-scope repository
was accessed. No commit or push.

Diagnosis: `ARCHITECTURE.md` is the sole canonical HLD (`AGENTS.md`) but was
reconciled 2026-09-17, before M2–M7 landed. Three concrete defects, plus a
fourth discovered during this pass:

- `ARCHITECTURE.md:591` classified authenticated control, isolated knowledge,
  egress and complete audit as *"Planned; no target-boundary
  implementation/verification claimed."* All four are implemented and
  live-verified (M2/M4/M5).
- `ARCHITECTURE.md:582` cited `service/session_store.py:39` as a live source
  anchor. **That file was deleted by M3** — `service/` now contains only
  `__init__.py`, `auth.py`, `main.py`. Verified before editing.
- `ROADMAP.md:19` carried a live heading "Active pointer — 2026-09-19" pointing
  at M6, contradicted by the M6/M7 CLOSED sections below it.
- **New finding:** neither `ROADMAP.md`, `progress/CURRENT.md` nor
  `progress/BLOCKERS.md` mentioned the two post-M7 routing changes or their
  28/29 result. The pointer files would have left a reader believing M7's
  historical 25/29 was still the authoritative live figure. `BLOCKERS.md` was
  additionally dated 2026-09-17, predating M4–M7.

Corrections applied:

- `ARCHITECTURE.md`: header records the forward reconciliation and states
  exactly what did and did not change; status legend gains an explicit
  evidence-state table plus the M7 rule that live success changes evidence
  states and never decision states; the deleted JSON-store anchor replaced with
  M3 Frappe-owned conversation modules (historical row preserved); the single
  "Planned" row split into four milestone-accurate rows (M2 authenticated
  control, M3/M5 owned state + durable audit, M4 ACL/generations/egress, M6
  packaging), each retaining its own missing-evidence list; new rows for
  post-M7 routing stabilization (28/29, `bye` explicitly **not fixed**),
  orchestrated populated ERPNext retrieval, and a four-way **Developer Mode**
  distinction; stale `C`-descriptors in R04/R08/R09/R10/R12/R13/R17/R18/R19
  brought forward; U1–U10 annotated with what M2–M5 settled versus what remains
  undecided, with no item resolved.
- `ROADMAP.md`: the M5→M6 section retitled as superseded history (body
  preserved verbatim); new post-M7 stabilization section with all four routing
  commits and the 28/29 result, explicitly keeping M7's 25/29 authoritative;
  new post-M7 ERPNext evidence section; new "Current position" block recording
  M2–M7 closed, no active milestone, and **no M8**.
- `progress/CURRENT.md`: header updated; new dated routing-stabilization
  section; the 2026-09-26 boundary paragraph extended with the four-way
  Developer Mode distinction.
- `progress/BLOCKERS.md`: re-dated and restructured into Governance blockers —
  UNCHANGED / Closed evidence gaps / Still-open evidence, with the 2026-08-23
  resolved doc-source entry preserved.
- `progress/JOURNAL.md`: this entry.

Governance deliberately unchanged: M7 remains CLOSED and authoritative; release
NOT READY; production writes DENIED/PENDING; private-data cloud/provider
consent NO GRANT; staging-only and local-only postures; U1–U10 all unresolved;
O2–O4 unagreed. No U-item was marked resolved on the basis of implementation —
the M7 rule (live success changes evidence states, never decision states) was
applied as the governing rule, and M2–M5 mechanisms are recorded as evidence
bearing on U4/U2/U6/U7 rather than as resolutions. No permission change was
proposed: the normal integration user's `Customer` schema 403 is recorded as
an upstream Frappe permission outcome, still not demonstrated. Archived M7
artifacts, `evaluation/routing_cases.json`, `openspec/specs/`, `DECISIONS.md`
and all runtime/test/config files were left untouched.

## [2026-09-26] Post-M7 reconciliation — correction pass after pre-archive review

Read-only independent pre-archive review returned **Review 1 FAIL / Review 2
PASS** (one HIGH, three MEDIUM, four LOW documentation findings). All corrected
in the same documentation-only change `reconcile-post-m7-project-state`. No
governance decision, U-item, spec, runtime, test, evaluation or configuration
artifact touched; no archive, commit or push.

- **HIGH**: `ARCHITECTURE.md` §"Current runtime and request flows — C" still
  described the pre-M2/M3/M5 architecture and contradicted the file's own
  evidence matrix at four points (`direct fetch -> FastAPI (no incoming
  authenticated principal)`, `localStorage: session ID + caller-selected mode`,
  `JSON sessions on disk`, `proposals in process memory`). Rewritten as two
  labelled paths — **A supported Desk/Frappe** and **B standalone `/ui`
  preview (preview/legacy, not the production architecture)**. Verified the
  orchestrator's code/ERPNext/write branches still *exist and are gated*
  (`orchestrator.py:1038`) rather than removed, and kept them visible. The
  adjacent `POST /tools/session/reset` row was corrected to "retired by M3" —
  verified the route no longer exists in `service/main.py`.
- **MEDIUM**: U-register annotation listed U6 as "untouched" in the same
  paragraph stating M4 exercised a U6-shaped choke point; corrected to `U1, U3,
  U5, U8, U9 and U10`, matching `design.md`. The register table is byte-unchanged
  and U6 remains unresolved.
- **MEDIUM**: `progress/BLOCKERS.md` did not close the base evidence its own
  prior version listed as open. Closed-evidence section expanded with the
  already-demonstrated M2 (Desk acceptance 12/12 + packaged bundle/CSS), M3
  (Frappe-owned conversations), M4 (ACL/generations/egress), M5 (durable
  proposals/audit, bounded) and M6 (monorepo packaging + fresh-site install)
  evidence, each with an explicit `*Bounded:*` clause. No still-open item
  removed or weakened.
- **MEDIUM**: release-lifecycle sentence over-broadly listed package asset
  inclusion, `app_include_js`/css build/injection, boot behavior and migrations
  as unverified; narrowed to what remains unverified (root-repository install,
  root-repository update parity, Bench↔Docker parity).
- **LOW**: `service/auth.py:30` (a conversation-ID regex) and `api.py:116` (JSON
  parsing) did not point at authentication logic — replaced with verified
  `service/auth.py:119` (`ServiceAuthMiddleware`) and
  `frappe_app/erpnext_ai_copilot/api.py:67` (`_mode_for_user`). Developer Mode
  anchor moved from the `chat_only` parameter (`:892`) to the enforcement point
  (`orchestrator.py:1038`). `0 blocked` removed everywhere — the repository
  defines no such metric (`routing_cases.json` has no `blocked` field; archived
  evidence says "28/29, 0 harness errors"). Added the caveat that staging ERPNext
  was unreachable during the 2026-09-23 routing run, affecting the read
  branch/lookup availability and not the routing verdict.
- **Disclosed, not silently retained**: several pre-existing `service/main.py`
  line anchors in the "Legacy and direct endpoints" table have drifted since the
  2026-09-17 pass. Re-anchoring all of them was outside this pass, so an explicit
  anchor caveat was added to that table; the endpoint *names* were re-verified.
- Anchors introduced or repointed in this pass were each verified against source
  before use; all 15 resolve to the claimed code.

## 2026-09-29 — Retire `chat-only`, capability model, configurable metadata policy — implemented, migrated, live-verified (control plane)

OpenSpec change `retire-chat-only-developer-capability-model`, 161 tasks.
Offline: 568 Python tests OK (1 skipped), `openspec validate --strict` valid
for the change, all changes and all specs, `git diff --check` clean.

Migration (approved subject to the backup gate): backup at
`/tmp/opencode/nexmate-migrate-20260929T090136Z/` with SHA256SUMS (six DocType
JSONs, four `tabDocType` rows, full data dumps: 15 audit rows, 0/0/0
elsewhere). Preflight clean on both `sites/apps.txt` and
`frontend installed_apps` — the previously recorded inconsistency was already
resolved before this run. `bench --site frontend migrate` exit 0, no NexMate
orphan deletion; all six DocTypes resolve, action vocabulary 21+1
(`doctype_schema` appended last), outcomes unchanged at 11.

Live control-plane verification on `frontend`: absent policy denies for a
developer-capable Administrator; `all` serves Customer with exactly the five
projected attributes (87 fields); three employee users denied with identical
collapse; child-table, Single and nonexistent DocTypes denied indistinguishably;
allowlist permits only listed DocTypes; committed policy changes take effect on
the next request; exactly one `doctype_schema` event per resolution; policy
changes emit `security_event` audit events with exact previous/new mode plus
Frappe `Version` rows; no ERPNext credential on the Frappe-attributed paths;
U5 business-read matrix unchanged (allowed/denied per Frappe, identical
collapse).

Two defects found and fixed by live verification, both in new code only
(`erpnext_read.py` and `audit.py` untouched): (1) the child-table Link field
was first named `doctype`, which shadows `Document.doctype` — renamed to
`target_doctype` with a second migration on the empty table; (2) parent save
does not invoke child-row `validate()`, so the structural exclusions moved to
the parent's `validate()` as well. Settings-change audit previously read the
latest `Version` row (off by one); it now uses `get_doc_before_save()`.

Open product decision, recorded not changed: the 100-field projection bound
refuses Item (132), Sales Order (170) and Sales Invoice (233) live. The
implementation follows the spec; whether to raise the bound is a product call.

## 2026-09-29 — Metadata projection null-contract fix — CLOSED, committed and pushed

OpenSpec change `fix-metadata-projection-null-contract`. Committed
`458e601992a6e292503b46b506dc052a4dfe7272` (parent `54dc291`) and pushed to
`origin/main` as a normal non-force fast-forward; `main` and `origin/main` are
both at `458e601`. **CLOSED.**

Closed a producer/consumer representation-contract gap: the projection passed a
nullable `label` through unchanged and the strict inference consumer refused the
whole payload with HTTP 422, so 270 of 398 metadata-eligible DocTypes failed
closed at the consumer. Producer-side normalization only — nullable string
attributes to `""`, nullable boolean flags to `false`, integer `reqd`/`read_only`
to `bool`, same five keys, all other valid values preserved, and the
pre-existing blanket `str(value)` coercion removed as the arbitrary scalar
coercion the approved decision forbids. `service/auth.py` deliberately unchanged
and still strict; `audit.py` byte-identical to the prior baseline; audit
vocabulary, authorization, policy, ceilings and business-read behavior
unchanged.

Evidence: 657 Python tests OK (1 skipped, 0 failures; baseline 633, +24 additive
tests), 189 focused tests OK, OpenSpec strict valid, changes 2/0, specs 14/0,
`git diff --check` clean, sweep **270 failing / 128 clean → 0 failing / 398
clean** with no unrelated failures, live `Customer` and `DocShare` HTTP 200,
employee and child-table/Single/nonexistent/wildcard denials preserved, zero
`erpnext_read` calls on the metadata path, exactly one committed
`doctype_schema` audit event per successful resolution. Business-read 6/6
baseline preserved; the 4/4 rerun here is a strict subset that omitted the
`Administrator` row, and `erpnext_read.py` is byte-identical to `54dc291`.

Two open items carried forward, deliberately not closed here: **Task 16.3
remains unchecked** (browser-rendered Desk hop untested; no browser available
and none installed to work around it), and **audit durability under Frappe
request rollback remains a separate future hardening item** — a request failing
after its audit write leaves no trace, because the ordinary rollback destroys
the row; recorded only, with no compensating write, no `flags.commit()`, no new
vocabulary and no rollback handling. Also noted: the first post-change live
request returned 417 until the long-running Frappe web worker was restarted to
reload the edited module (module-lifetime behaviour of the dev deployment, not
a code defect). No production-readiness, write or cloud-consent implication.
The three pre-existing untracked exclusions (`.commandcode/commands/`,
`.commandcode/skills/`, `docs/OPEN_SOURCE_LAUNCH_SPEC.md`) were left untouched.

## 2026-11-28 — x-style-desk-chat-ui applied offline (owner-approved)

OpenSpec change `x-style-desk-chat-ui` applied under the owner's explicit
"Apply the change" instruction; two artifact-correction rounds preceded it
(navbar entry task, new-chat-always-ensures-a-conversation, escape-first
rendering requirement, canonical Midnight Signal home moved to the tracked
UI_VISUAL_SPEC_updated, stub-DOM-honest CSS checks, R10 scope honesty,
restore-bound recording, realtime room-behavior recording, and the
header-trigger streaming decision replacing a dedicated route to avoid a
merge-order hazard with the unarchived retire change).

Backend: `conversations.list_for_user` + `conversation_snippet` (no schema
change), `api.list_conversations` (whitelist 12), generator streaming (one
ContextVar sink, answer-leg first pass only, one `completion(stream=...)`
site — the egress NoSwitchingGuard still counts exactly one, test updated
to `generator.py:239`), `/orchestrate` NDJSON branch (worker thread +
queue, delta/replace/final + read_request/error control events, bounded),
gateway relay (server-set Accept header on conversation turns only;
buffered parse extracted byte-identically; deltas via
`frappe.publish_realtime` to the session user's room; final payload
validated against the unchanged allowlist and persisted once; `done` after
validation; contract violation after deltas → `error` event, nothing
persisted; buffered re-request + reconcile on any stream failure).

Frontend: bundle rebuilt as the full-height drawer with navbar entry
(recorded fallback when no Desk navbar container matches), history
surface (list/search/switch/confirmed delete), new-chat-never-deletes,
display-only delta rendering through the escape-first renderer, one
`replace`, reconcile, send↔stop, capability pill, copy/regenerate rows,
Midnight Signal CSS under `#cp-root`; preview stays the stateless buffered
fixture. Docs: UI_VISUAL_SPEC_updated rewritten (Midnight Signal
canonical), UI_SPEC updated, README/DEVELOPMENT updated, ADR appended.

Offline evidence: 761 Python tests OK (1 skipped, 0 failures; baseline
698, +63 additive), Node harness exit 0 (Desk + preview fixtures incl.
hostile snippet/delta/restore channels and static CSS-scoping asserts),
`node --check` clean. Two retired bundle assertions were consciously
rewritten (start-fresh reset → new-chat-preserves-history; mode select →
capability pill); none weakened silently.

Task 2.1 realtime room behavior was recorded from the Frappe source/docs
in the change's `verification-notes.md` (user= → `user:{user}` room,
per-site socket.io namespace; `after_commit` mid-request behavior on the
installed 16.31.0 remains a live-verification item). No Bench was started,
no browser used, no migration run, no commit made; the pre-existing
uncommitted `AGENTS.md`/`.agents/`/`skills-lock.json` worktree edits were
left untouched. No production-readiness, write or cloud-consent
implication; M7 remains closed and authoritative.

## 2026-11-28 — x-style-desk-chat-ui live verification on the test Bench (9.2 passed; 9.3/9.4 blocked)

The owner started the `frappe_docker_copilot_test` stack (all 8 containers,
db healthy) with `NEXMATE_APP_DIR=~/nexmate-chat-ui/frappe_app` mounted and
authorized the run. Recon: `/api/method/ping` 200, inference `/health` 200
on WSL :8000, `/socket.io` polling 200, gateway→inference 200 from inside
the container, **Ollama unreachable** (`http://172.30.224.1:11434`,
http=000) from WSL and inside the container.

The live session exposed the launcher bug the owner reported: the first
bundle placed a body-fallback launcher. The committed fix (`3c3ad8e`) waits
for `header.desktop-navbar` with bounded retries, places the launcher
inside the right-side cluster before the avatar/bell flex, and re-adds it
via a MutationObserver after Desk re-renders. The runbook was recorded
(DEVELOPMENT.md + verification notes): mounted app dir, node/yarn caveat
for `bench build` (raw-asset serving is a test workaround, not the product
build), inference env (`PROJECT_ROOT`, `NEXMATE_FRAPPE_SITE`, service key,
`copilot_api_base=http://host.docker.internal:8000`), socket.io Host/Origin
alignment on localhost:8081, and the `NexMate Developer Role Rule`
requirement (no role rows → Administrator derives employee).

The container served the demo's patched assets, so the committed bundle/CSS
were `docker cp`-deployed into `assets/erpnext_ai_copilot/` and
`sites/frontend/public/` (test workaround; the demo's container-only
patches were overwritten and are not committed). After a cache-forcing
reload, the live checks ran in a real browser as Administrator:

- 9.2 PASSED with screenshots: launcher inside `header.desktop-navbar`,
  next sibling `SPAN.avatar`, in-viewport, `elementFromPoint` resolves to
  the button itself; drawer opens with input focus; five header actions;
  dark↔light themes with zero Desk leakage (computed Desk surfaces
  identical before/after) and persistence; Frappe dialog above the drawer
  (z 2000 vs 1061, interactive); owner-only history with human-readable
  dates and keyboard focusability; switching restores the transcript; a
  live 12-turn thread restored exactly the 6-turn bounded window;
  new-chat-preserves-history (7→8, all prior listed); confirmed delete with
  decline blocking and delete-active ensuring a new owned thread.
- 9.3: realtime socket CONNECTED and `nexmate_chat_delta` subscribed, but
  streamed delivery is **blocked** by Ollama unreachability — recorded
  blocked per owner instruction, not checked. No probe user was created
  (owner required being asked first).
- 9.4: blocked (generation-dependent); offline suites cover those paths.

Offline re-run after the fix: 761 Python tests OK (1 skipped), Node harness
exit 0 (103 checks), `node --check` clean, strict openspec valid,
`git diff --check` clean. Commits this round: `3c3ad8e` (launcher fix +
runbook) and this evidence commit. The close-phase gate (9.2–9.5 passed) is
not met, so nothing was pushed or archived; the exact remaining steps
(Ollama reachability, second-user negatives with an owner-approved probe
user, buffered-fallback check, U5/metadata/employee live matrix) are in the
change's verification notes. No production-readiness, write or
cloud-consent implication; M7 remains closed and authoritative.

## 2026-11-28 — BYOK provider connection upgrade

Implemented the approved upgrade to `byok-model-configuration` in the UI
worktree. The flat `NexMate Model Config` record (one key per model, three
providers) was replaced before commit by `NexMate Provider Connection` +
child `NexMate Provider Model`: one encrypted credential, many models, one
active model per user/site. Added the 10-provider matrix (Ollama, LM Studio,
LiteLLM Proxy, OpenAI, Anthropic, Gemini, OpenRouter, DeepSeek, Groq,
Custom OpenAI-compatible), `rag/providers.py` as the single registry/adapter
(routes, URL normalization, discovery parsers, sanitized errors, one
`completion()` site), service-authenticated `/provider/test` and
`/provider/models`, gateway test/sync relays, discovery merge with manual
model fallback, provider cards/status, searchable model list, grouped
composer selector and partial+Retry on mid-stream failure. Groq uses
`groq/<model>`; Anthropic discovery sends `x-api-key` +
`anthropic-version`; Gemini strips `models/`. An idempotent patch removes the
superseded empty flat table. Offline: 789 Python tests OK (1 skipped), Node
harness 123 PASS, `node --check` clean, strict OpenSpec valid (one
archive-order info), `git diff --check` clean. Test Bench: DB+files backup,
migration exit 0, new DocTypes/tables present, old empty flat table removed,
assets and backend/inference redeployed (bundle/CSS/Desk HTTP 200,
`/health` 200), and a live Ollama sync through the gateway returned the
sanitized `unreachable`. The owner's real-key test is pending; no key was
entered. No commit/push/archive; no production, M7 or system cloud-consent
implication.

## 2026-11-28 — live LiteLLM/DeepSeek BYOK test

Owner-entered LiteLLM virtual key live-tested through Desk. Connection
`NMC-00517` (`http://localhost:49015`) tested `connected`, synced 31 models
and activated `deepseek-v4.1-flash`; LiteLLM `/model/info` maps that alias to
`opencode_go/deepseek-v4.1-flash`. FastAPI telemetry for `NM-00512` records
`model_provider=litellm_proxy`, `model_name=deepseek-v4.1-flash`,
`error_type=null`; the Selling question used route `rag`, retrieval,
confidence high, 16.3 s. The answer's Selling content matched
`data/raw_docs/erpnext/selling.md`; the key is encrypted in `__Auth` and no
key appeared in responses or logs. Local Ollama/LM Studio, other hosted
presets, manual fallback, second-user isolation and a rendered-browser
settings run remain unverified.

## 2026-11-28 — Desk asset-resolution fix

Desk loaded `/copilot.bundle.js` (404, HTML MIME) because the monorepo keeps
`public/` at the app root, so Frappe's manifest lookup could not map the bare
filename. Changed `app_include_js`/`app_include_css` to explicit
`/assets/erpnext_ai_copilot/...` URLs, synchronized the frontend
`assets.json`, cleared the site cache and shared `assets_json` key, and
restarted the backend. Rendered Desk HTML now requests both `/assets/...`
paths; JS/CSS return 200 with correct MIME types and the root path stays 404.
A packaging test pins the hook values. No production change.

## 2026-11-28 — desk-capability-header-dropdown implemented and live-verified (uncommitted)

OpenSpec change `desk-capability-header-dropdown` (proposal, design D1–D5,
spec deltas MODIFYING two `nexmate-chat-ui` requirements, tasks — all
checked). Triggered by the owner's report that the Developer/Employee
option "wasn't working": the live diagnosis found the indicator rendering a
stale client-stored "Developer" while the server derived `employee` (the
test site had no `NexMate Developer Role Rule` rows — no implicit
elevation for Administrators is the specced behavior), and the owner wanted
the capability surface at the top with a dropdown.

Implemented: `boot.boot_session` injects the derived capability (same
single `capability_for_user` derivation the gateway uses; payload pinned to
`{api_base, capability}` — no policy fields, verified by updated tests
incl. the policy-exposure source test now requiring the derivation while
still banning `metadata_access_mode`/`NexMate Settings`/`doctype_meta` in
boot.py). Bundle: the composer pill is gone; the header has a capability
dropdown (boot-derived label, response reconciliation, explainer with the
Employee/Developer difference and the assignment note, no Desk-side switch;
Escape/outside-click/aria-expanded handled; right-aligned menu). Preview
keeps its persona switch inside the same dropdown. Docs: README/UI_SPEC
updated, ADR recorded.

Offline: 774 Python tests OK (1 skipped — includes 2 new boot tests and
the updated exposure test; the BYOK work's tests share the tree), Node
harness exit 0 with 114 checks (boot-truth vs stale-store case pinned;
stale-pill checks retired deliberately). Live on the test Bench: the
`NexMate Developer Role Rule` (System Manager) was configured server-side
after the Desk grid path proved unreliable for injected child rows;
`bench clear-cache` cleared the bootinfo; boot then derived `developer`
for Administrator, and the live header dropdown + explainer were verified
with screenshots (menu right-aligned inside the drawer after a live fix).

NOT committed: the owner chose to leave both this change and the in-flight
`byok-model-configuration` implementation (which shares bundle/harness/CSS
and several test files) uncommitted in the worktree. Archive order recorded
in the change: `x-style-desk-chat-ui` must archive first. No
production-readiness, write or cloud-consent implication; M7 remains closed
and authoritative.

## 2026-11-28 — drawer-ui-upgrade implemented, deployed, live-verified (uncommitted)

Change A `drawer-ui-upgrade` applied after the owner's approval with five
rulings (validated-hint page_context deferred to Change B; escape-first +
tables, no DOMPurify; Alt+/; separate form-update-proposals change; BYOK +
capability archived at 0e02b17). Pre-work inspected e696f79 (BYOK +
resilient streaming, +690 bundle lines) and the current archived
nexmate-chat-ui spec.

Bundle: floating drawer (12px insets/14px radius/z 1040), resize 360–560
persisted via clampDrawerWidth, pin/unpin (unpinned DEFAULT, persisted on
toggle) + click-outside minimize, Alt+/ with dialog precedence, drawer
stays mounted + per-conversation scroll restore (LRU 20), Markdown pipe
tables in the escape-first renderer (bounded; malformed falls back to
text), header flex discipline (min-width 0, truncating 72px capability
label, 30px hit targets, compact mode below 400px), messages bottom
padding 22px, ghost action buttons, Frappe theme variables seed the
neutral --nx-* tokens read-only when theme modes match (re-seeded on Desk
theme flips). BYOK settings/composer/retry code untouched.

Offline: 789 Python tests OK (1 skipped; no Python touched), Node harness
exit 0 with 135 checks (new: geometry/z, clamp bounds, pin default +
persist + lock, outside-click minimize + restore, Alt+/, header
truncation, per-conversation scroll restore, inert tables incl. hostile
and malformed). Two harness-only fixes: document listener capture +
dispatchDocument, and stub Element contains/closest (the click-outside
handler threw on detached targets without them).

Deploy (task 11): node v24 present in the containers; `bench build --app
erpnext_ai_copilot` ran but its asset linker skipped the app (bind-mounted
monorepo: public/ at apps/<app>/public vs the conventional
apps/<app>/<app>/public) and the clean step removed the assets dir; a
container-side layout symlink + the runbook copy fallback restored
serving; assets.json retains the entries; bench clear-cache + Redis
assets-key clears done; bundle/CSS HTTP 200 with new-code markers. The
layout finding is recorded for packaging follow-ups, not worked around in
product code.

Live (real browser, Administrator): floating geometry, z 1040, pin
unpinned-default, outside-click minimize with state intact, Alt+/ toggle,
"Developer" label truncating at 72px (a live zero-width collapse was found
and fixed), bottom-line visibility, ghost actions, BYOK selector
("deepseek-v4.1-flash") intact — screenshots captured. Table rendering is
harness-verified; a live table-bearing answer needs a reachable generation
backend (recorded blocked, not claimed). NOTHING COMMITTED — the owner
does the visual check first; archive of this change can proceed after
commit. M7 remains closed and authoritative.

## 2026-11-29 — drawer-ui-upgrade second visual-check round, harness audit, committed

Owner's two pre-commit fixes: (1) bottom-anchored vertical resizing —
`#cp-panel` anchors `top: auto; right: 12px; bottom: 12px; height:
calc(100vh - 24px)` so resizing shorter keeps the drawer pinned to the
bottom-right corner (live drag 696→496px kept the bottom at the 12px
inset, `copilot.height` persisted); (2) capability indicator legible
again — the header drops the capability control entirely and the
composer footer carries a visible text pill (`Developer` / `Employee` +
chevron) opening the truthful explainer upward; pin glyph replaced with
a clean Lucide-style pin at the uniform 2px stroke; stale duplicate
header-cap CSS removed. Spec delta MODIFIES the archived "Capability
indicator is truthful" requirement (header → composer pill) restating
all five scenario names (merge-order safe). Live-verified on the test
Bench with screenshots (both fixes + upward explainer).

Pre-commit harness-count audit (owner-requested): the recorded drop was
NOT strictly obsolete header-capability assertions — the header rework
had also silently dropped 17 live checks (streaming display semantics,
stop semantics, mid-stream failure + Retry, gate-off, buffered fallback,
per-channel hostile-markup inertness). All 17 restored from the
committed baseline against the current fixtures and passing unchanged —
the drop was harness-only; the bundle honors every requirement. Final
harness: 138 checks, 0 failures, exit 0. Name diff vs HEAD now contains
only obsolete-assertion removals, renames (theme → ⋯ menu) and the
navbar → persistent-launcher replacements.

Offline: 789 Python OK (1 skipped), `node --check` clean, strict openspec
valid, `git diff --check` clean. Deploy: docker cp bundle/CSS into the
frontend assets dir `sites/assets/erpnext_ai_copilot/` (the URL
`app_include_css` serves) + `sites/frontend/public/copilot.css` + backend
monorepo path; caches cleared; HTTP 200 with new markers; browser assets
force-refreshed. Committed after the owner's confirmation.


## 2026-11-29 — phase-gated lead/judge agent workflow
Judge model configured as `opencode-go/deepseek-v4.1-flash` (DeepSeek V4.1 Flash, OpenCode Go).


Added OpenCode project configuration for a `lead` primary orchestrator and an independent `judge` subagent. The lead must invoke the judge after each approved phase and cannot advance on FAIL. Added `/phase` and `/judge` commands, updated `/next` and `/review`, migrated `opencode.json` to V2 permissions, and narrowed `.gitignore` so the new agent/command definitions are project-visible. Verified `opencode debug config` selects `lead` and `opencode debug agents` discovers `lead: primary` and `judge: subagent`. No packages, source, assets, containers, or commits were changed; Vue migration Phase 0 remains pending owner approval.

## 2026-11-29 — migrate-desk-ui-to-vue Phase 0 judge PASS

Independent judge session `ses_ddb6bf732ffeSr0eFOHxIfHMAw` returned PASS for Phase 0 after task 4.2 was corrected to distinguish the retired `frappe_docker-assets-init` Node 24.12 toolchain from the matching `frappe/erpnext:v16.33.0` Node 24.19 builder. Verified: 138/138 parity exact, strict OpenSpec valid (2/0 changes, 18/0 specs), all pre-existing scenarios preserved, documentation-only scope, and clean whitespace. Advisories: complete task 0.11 (separate workflow commit) and task 0.12 (owner approval for the shared-assets/`--hard-link` topology and Vue dependencies) before Phase 1. No Phase 1 work started; no commit, push, archive, package install, asset move, or container change.

## 2026-11-29 — migrate-desk-ui-to-vue Phase 0 judge PASS and Phase 1 start

Independent DeepSeek V4.1 Flash (OpenCode Go) judge re-reviewed Phase 0 and returned PASS. Evidence: Node harness 138 PASS / 0 FAIL; parity map 138/138 exact with no missing/extra/duplicate rows; `node --check` clean; strict OpenSpec valid; `openspec validate --changes` 2/0; `openspec validate --specs` 18/0; whitespace clean. The judge confirmed spec scenario preservation and documentation-only scope. Its P2 approval-provenance finding was corrected with a canonical `DECISIONS.md` ADR for the shared assets volume/`--hard-link` topology; design/tasks/progress were reconciled. Its P3 build-obligation finding was addressed by naming the app-root `package.json` build command and the `rollupOptions.output.assetFileNames` CSS-hash source of truth. The judge's P3 permission-clarity finding was scoped in progress notes rather than expanding migration scope. After PASS, the owner approved starting Phase 1. No Phase 1 code, dependency, asset, or container change has been made yet.

## 2026-11-29 — migrate-desk-ui-to-vue Phase 1 packaging

Implemented the standard Frappe package layout and shared-volume packaging path: moved `frappe_app/public` to `frappe_app/erpnext_ai_copilot/public`, renamed `copilot.css` to `copilot.bundle.css`, switched hooks to bare `copilot.bundle.js`/`copilot.bundle.css` manifest names, pointed the FastAPI `/ui` mount at the package public tree, and updated isolation tests/docs. Backed up the pre-topology backend/frontend asset trees to `/tmp/opencode/nexmate-phase1-assets-backup-20261129T031837`. Ran a one-off `frappe/erpnext:v16.33.0` builder with `--volumes-from` backend and `bench build --app erpnext_ai_copilot --hard-link`; build exited 0 and emitted `copilot.bundle.SJH7SAD2.js` / `copilot.bundle.2WAY3LEM.css`. Verified backend/frontend share `assets.json` at runtime inode `2096:1151936` with identical SHA-256, preserving Frappe/ERPNext keys. A fresh authenticated `/desk` returned 200 and used the final `SJH7SAD2` JS / `2WAY3LEM` CSS after `bench --site frontend clear-cache`; final assets returned 200. `/ui/preview.html` was verified only in a temporary development-exempt FastAPI on localhost:8010 (HTML/CSS/JS 200), not as an authenticated preview run; the normal service-auth `/ui` path remains protected. No per-build `docker cp`, frontend app mount, or manual `assets.json` edit. Offline: 789 Python OK / 1 skipped, Node harness 138/0, strict OpenSpec valid, changes 2/0, specs 18/0, whitespace clean. This is packaging only, not Vue migration or production-readiness evidence.

## 2026-11-29 — migrate-desk-ui-to-vue Phase 1 judge findings corrected

Independent Phase 1 judge FAIL findings corrected: removed the stale trailing blank line from `progress/JOURNAL.md`, consolidated duplicate Phase 1 evidence into one final accepted build record with runtime inode `2096:1151936` and CSS hash `2WAY3LEM`, marked the separate workflow commit task complete at `d5f199b`, and updated the shared-assets ADR to record Phase 1 implementation. Rechecked: Node harness 138/0, strict OpenSpec valid, changes 2/0, specs 18/0, `git diff --check` clean, and untracked-file whitespace clean.

## 2026-11-29 — migrate-desk-ui-to-vue Phase 1 judge PASS

Independent judge session `ses_ddb4b1a43ffesOZrMvYuWd8CKk` returned PASS for Phase 1 packaging. Verified runtime `assets.json` inode `2096:1151936` in both containers, the fresh authenticated Desk artifact `/tmp/opencode/nexmate-phase1-desk-final.html` (SHA-256 `45c80c36…a953`) with `SJH7SAD2.js`/`2WAY3LEM.css`/RTL `HIV2AMGB.css`, final assets 200 and superseded `6DNZQMFI.css` 404, no frontend app mount, byte-identical moved JS/renamed CSS, Node harness 138/0, Python 789 OK/1 skipped, strict OpenSpec 2/0 and 18/0, whitespace clean. Owner standing instruction after PASS: continue to Phase 2 without another approval prompt. Phase 2 is authorized; this PASS is packaging-only, not Vue migration or production readiness.

## 2026-11-29 — migrate-desk-ui-to-vue Phase 1 judge PASS

A second independent DeepSeek V4.1 Flash (OpenCode Go) re-review after the first judge's evidence corrections returned PASS for Phase 1. It verified the standard package layout, bare manifest hooks, live Desk/asset hashes, shared manifest preservation, frontend mount absence, Node harness 138/0, strict OpenSpec, whitespace, and focused packaging/gateway tests. It explicitly did not verify Phase 2 authorization/dependency decisions; those remain separate gates requiring provenance and an ADR before Phase 2.

## 2026-11-29 — migrate-desk-ui-to-vue Phase 2 implementation (historical intermediate; superseded by the Phase 2 PASS entry below)

Implemented the approved Vue 3.5 + TypeScript migration in
`frappe_app/frontend/`: Vite/Vitest/TypeScript configs, scoped component
shell, escape-first Markdown boundary, chat/gateway/realtime services, drawer
geometry/pin/theme/focus, conversation history and race protection, batched
streaming/stop/retry, capability pill, grouped selector, BYOK settings,
diff/write cards, and a text-only write preview. The authoritative CSS moved
to `frontend/src/styles/copilot.css`; the legacy IIFE and harness moved to
`public/legacy/` and remain reachable only through preview `?legacy=1`.
The Vite Frappe asset plugin emits hashed JS/CSS plus stable preview copies,
merges/preserves `assets.json`, skips symlink self-copy, copies real asset
directories, and best-effort clears the cached `assets_json` key.

Verification: `corepack yarn typecheck`, 9/9 Vitest tests, Vite build,
legacy harness 138/0, and targeted jsdom smoke checks all pass. The built
IIFE contains no `process.env` references and loads as a classic script.
Temporary-Bench-root simulations confirmed manifest merge/preserve for both
symlink and real-directory layouts. No backend/API, Docker/Compose, live
Bench, provider/model call, commit, push or release action was performed.
Python suites were not run because the host lacks `fastapi`, `pytest` and
`frappe`; the updated test modules pass `py_compile` and static assertions.

## 2026-11-29 — Phase 2 judge PASS and Phase 3 completion

The Phase 2 judge independently reproduced **151 Vitest tests**, 138/138
parity, a byte-identical single-IIFE build, `vue-tsc` clean, **789 Python OK /
1 skipped**, strict OpenSpec and a clean diff; verdict PASS with only
documentation-drift advisories.

Phase 3 then added `useId` for the composer hint relationship and an
enter-only, reduced-motion-aware `Transition` for the capability/more menus.
`effectScope` now registers the realtime disposer with `onScopeDispose`
(component watchers remain component-owned). `useTemplateRef`, `Teleport`,
`v-memo`, `onErrorCaptured` and strict TypeScript were confirmed rather than
duplicated; `shallowRef` was evaluated and deliberately rejected because no
large identity-stable object needs a shallow boundary, the stream buffer is a
plain string, and `v-memo` protects completed messages. The long-answer
fixture measured 120 `renderMarkdown` calls at 14.54 ms vs one call at 0.20 ms
in jsdom (10,720-char source, 21,040-char rendered HTML; the invocation count
is deterministic, the milliseconds indicative). Final offline evidence:
**154 Vitest tests**, `vue-tsc` exit 0, build `yHisTPcL.js`/`3BM6CHOk.css`,
789 Python OK, strict OpenSpec, clean diff. No live Desk/browser, commit,
push, archive or container action. Task 2.15 remained open.

## 2026-11-29 — Phase 3 PASS and Phase 4 completion

Phase 3 passed after the adoption-record corrections: `effectScope` now
registers the realtime disposer with `onScopeDispose`, `shallowRef` is recorded
as evaluated and rejected with no `v-memo` equivalence claim, and the menu
motion is enter-only. Phase 4 then automated the last two task-4.6 gaps. The
IIFE test runs a real Vite lib build to a temp directory, compiles and executes
the classic IIFE in jsdom, and proves the duplicate-mount guard. The asset
plugin test covers manifest merge/preserve, legacy-path rejection, atomic
`assets.json`, targeted cache flush, `clear-cache` fallback and the skip flag;
the helpers were extracted to `build/frappe-assets.ts` so build and tests share
one implementation. Evidence: **15 files / 161 Vitest tests**, `vue-tsc` exit
0, build `yHisTPcL.js`/`3BM6CHOk.css`, legacy 138/0, 789 Python OK, strict
OpenSpec, clean diff. Task 4.6 checked; task 2.15 remains open. No live
Desk/browser, commit, push, archive or container action.

## 2026-11-29 — Phase 5 live verification (partial)

Ran live on the test Bench/site `frontend` in real Chrome. Deployed the final
`FCFE4q5r.js`/`DbGZZ_yh.css` build into the shared assets volume; both
containers share manifest inode `2096:2667239` with 45 keys and SHA-256 `c833e4ec…f57bd`. Verified launcher on
`/desk` and `/desk/assets`, geometry/resize, z-index, pin/outside-click,
`Alt+/`, capability pill, BYOK key write-only state, 31 grouped models, theme
scoping, owner history restore/delete/new-chat preservation, stop control with
a stable `aria-labelledby` name, buffered answers, zero direct `:8000` traffic,
and no key in DOM/logs.

Blocked: socket.io returns `Invalid origin` for `http://localhost:8081`, so
realtime deltas/reconcile/replace/retry are not live-verified; second-user
negative has no owner-approved probe user. A concurrent agent changed
`App.vue`/`main.ts`/Markdown after Phase 4; Phase 5 froze edits, revalidated
the combined tree (167 Vitest tests, `vue-tsc` clean), and deployed that exact
build. No commit, push, archive, migration or production-write claim.

## 2026-11-29 — Phase 2/3 judge correction pass (pre-Phase-5 history)

Corrected the five frontend judge findings without commit/push: streamed
deltas are plain display-only text until `replace`/final Markdown, with a
100 ms wall-clock flush fallback if rAF is starved; drawer close restores the
launcher only after `nextTick` and a visible launcher; `onErrorCaptured` and
`app.config.errorHandler` both feed one bounded Retry/Reset UI; literal
`\u0000BLOCK<n>\u0000` input is neutralized without throwing; and stale
`ARCHITECTURE.md`/`README.md` anchors now point at current Vue files or the
retained legacy bundle. Added focused regressions for each behavior. Evidence:
**15 Vitest files / 167 tests passed**, `vue-tsc` exit 0, Vite build 43
modules / one IIFE (`DbGZZ_yh.css`, `FCFE4q5r.js`), legacy harness 138/0,
strict OpenSpec changes 2/0 and specs 18/0, `git diff --check` and untracked
whitespace clean. No Python rerun, live Desk/browser check, commit, push,
archive or production-readiness claim at that point; Phase 5 subsequently ran
and is recorded above (partial under task 5.10).

## 2026-11-29 — Phase 2/3 second judge findings corrected

Corrected the retained legacy-harness command/header to the `.cjs` path and updated `DEVELOPMENT.md`; replaced the synthetic Markdown benchmark with a store-path spy fixture measuring 120 deltas → 0 `renderMarkdown` calls and final response → 1. Evidence: 167 Vitest tests, build 43 modules / one IIFE, legacy harness 138/0, strict OpenSpec valid, whitespace clean.

## 2026-11-29 — Phase 5 overflow-menu correction

Corrected the overflow-menu hit-target defect found by the Phase 5 judge: `#cp-root #cp-header .cp-moreitem` now overrides the compact header-button rule so theme/settings rows are full-width clickable. Rebuilt and deployed with `bench build --app erpnext_ai_copilot --hard-link`; the site cache was cleared. Evidence: `copilot.bundle.DbGZZ_yh.css` HTTP 200, current `assets.json` SHA-256 `c833e4ec…f57bd` at inode `830:2667239`.

## 2026-11-29 — Phase 5 service-credential rotation and log scrub

Rotated the test site's `nexmate_service_key`, restarted backend and the host inference process from the rotated site credential, scrubbed the shared `bench.log`, and re-scanned backend/frontend logs. Evidence: backend/frontend scans have 0 `nexmate_service_key`/`x-nexmate-key` hits and 0 64-hex hits after scrub; the inference process env matches the rotated site credential.

## 2026-11-29 — desk-business-write-proposals Phase 1A implementation

Implemented Phase 1A offline: `write_policy.py` (staging-only, deny/ask, empty DocType and field allowlists, fail-closed, site-config production gate); `erpnext_write.py` (native ORM, `permlevel`, unconditional protected-field policy, flat fields only, stale target, update read-back / create manual-uncertain); normalized proposal schema/snapshot/idempotency/target lock/uncertainty/repair; POST-only session API; fail-closed archive-only audit and controllers; new DocTypes and patch. The session-reachable legacy Frappe M5 write path is closed as a Phase 1A prerequisite (create/approve/reject/execute refuse; executor branch deleted), with negative tests. The first judge round FAILED with 13 blocking findings; all were fixed and regression-covered, including the patch `target_doctype` column, Datetime `expected_modified` normalization, fail-closed row locks and stale-lock CAS, approved→superseded/conflicting transitions, read-only GET, fail-closed audit queries, clean Frappe rollback instead of a rolled-back `audit_pending` claim, audit decision/recheck metadata, exact staging and malformed-rule denial, idempotency-before-policy, post-mutation uncertainty, and stored owner-approval enforcement. The second judge round kept five open; fixed the audit Datetime query, the `count_entries` durable gate, strict write-bound validation (malformed/out-of-range now denies instead of widening), row-locked owner-checked lock release, and post-mutation hook/permission/submitted classification (updates reconcile, creates remain uncertain). A third round kept two open: unreadable write-bound attributes now propagate instead of widening to defaults, and a known non-draft postcondition now returns `rollback_required` and the API throws so the request rolls back (genuine unknown outcomes stay uncertain). A fourth round found submit-then-raise still classified uncertain; the post-mutation path now checks the in-memory/read-back `docstatus` first and returns `rollback_required` for a known non-draft state, keeping genuine unknown outcomes uncertain. Evidence: 955 Python tests OK / 1 skipped; focused write/durable run 180 OK; strict OpenSpec 2/0 changes and 18/0 specs; whitespace clean. No live Bench/migrate, no Phase 1B (`write_scope`, intent, inference route removal, preview cards), no commit/push. Owner ADR appended to `DECISIONS.md`.

## 2026-11-29 — Phase 1A PASS (judge round 5)

The independent judge returned PASS with no blocking findings after five rounds. The final round confirmed submit/cancel-then-raise maps to `rollback_required` for create and update (including read-back), genuine unknown outcomes remain `uncertain`, applied updates reconcile, the API throws/rolls back, and the fallback restores `approved` and releases the lock. Evidence: 955 Python tests OK / 1 skipped, focused 180 OK, strict OpenSpec, clean diff/whitespace/secret scans. Phase 1A is closed. Phase 1B is deliberately not started: tasks 6.1–6.5 and 7.1–7.7 require explicit owner authorization; live migration/UI remain separately gated. No commit, push, archive, migration or production write.

## 2026-11-29 — Phase 1B Gate B (legacy write retirement)

Retired the legacy inference business-write paths after Gate A (`b4519df`) made them redundant. Deleted `tools/erpnext_write.py` (RAM `_PROPOSALS`, `propose_write`, `execute_approved_write`, `apply_write`, `_send`, legacy credential/audit/payload code), both `/tools/erpnext_write/*` routes and their models/helpers, the five dead `config.py` write settings, and `tests/test_erpnext_write.py` plus `BusinessWriteRealPathTest`. Added `RETIRED_LEGACY_WRITE_ROUTES` and replacement negatives (404 with a valid key, 401 without, OpenAPI absence, module absence, no inference write transport, no UI reference). Removed the Vue `/newdoc`/`/editdoc` commands, `WriteCard.vue` and the write message kind; kept `EditCard`/`ApprovalBar`/`DiffViewer`. Retired the same commands/card from the legacy preview bundle and harness under Option B: six obsolete assertions removed, two replacement checks added (unknown command, zero fetch, no approval bar). Reconciled `proposal.md` scope, `SECURITY.md`, `ARCHITECTURE.md` and `README.md` so no doc claims the removed `ERPNEXT_WRITE_ENABLED` safeguard or RAM executor. Evidence: 318 focused OK, 989 full OK (1 skipped), harness 134/0, `node --check` clean, strict OpenSpec 3/0 changes and 18/0 specs, clean diff/secret scan. Vitest skipped (no `node_modules`); no live Frappe, migration, staging access or write. Production writes remain DENIED/PENDING.

## 2026-11-29 — Phase 1B-UI durable proposal visibility

Added the read-only durable proposal card. The card renders exactly the `ask()` `write_proposal` projection (status/tone, action, doctype/docname, reason, expiry, preview fields, update diff, validation warnings, decision and proposal id) with no buttons, forms or fetch, and escapes hostile values by text interpolation. A strict shape guard drops malformed projections; expiry is derived for undecided proposals. Message/type/store/CSS wiring is scoped under `#cp-root`; code-edit cards are unchanged. Evidence: Vitest 178/178, `vue-tsc` clean, Yarn 1.22.22 + Vite 8.4.0 production build warning-free with hashed JS/CSS and identical preview copies; retired write strings absent. Prepared `test_live_write_lifecycle.py` for real-Frappe owner/permission/rollback/concurrency/audit checks; skipped and not run because migration/restart are not authorized and no disposable migrated site is configured. Archived `fix-metadata-projection-null-contract`, annotated `migrate-desk-ui-to-vue` 0.13 as superseded, and closed the write-change verification/UI tasks with evidence (9.4–9.6 remain blocked). No backend behavior change; no migration, deployment, staging access or live write.

## 2026-11-29 — Live Frappe verification (disposable site 8099)

Provisioned `nexmate_live_verify` (site `nexmate-live.localhost`, Frappe 16.31.0 / ERPNext 16.33.0 / MariaDB 11.8, port 8099) with the current app. Found and fixed two real defects: Frappe forbids a child table inside a child table, so the write field rules are now a direct child of `NexMate Settings` (`business_write_field_rules`, `target_doctype`); and `frappe.has_permission(..., docname=...)` is not a valid keyword (`doc=`), so update prechecks always denied; Frappe 16 also checks `get_doc` read permission only when `check_permission` is supplied, so all update paths now use `check_permission="read"` with read-denied/write-allowed regressions. Updated policy, Settings validation, DocType JSON, executor, fakes, tests and the live fixture. Live: migrate exit 0; real-Frappe suite 11/11 (owner/site + wrong-site, role denial, read-denied/write-allowed, permlevel denial, audit rollback, post-write rollback, idempotent replay, two-thread one-winner with one execution_attempt, target lock, uncertain reconciliation, audit append-only); HTTP 22/22 (CSRF, GET, cross-user, approve/replay/reject); real Desk rendered pending/approved cards with zero controls and escaped hostile values. Also fixed the disposable site’s `desktop:home_page=setup-wizard` loop to `desk`. Inference was a deterministic stub (no model provider), so NLU is not claimed. Realtime on 8099 failed socket.io origin/auth and fell back to buffered; `/undefined` is a Desk cosmetic request. 8081 was not migrated. Offline: 992 OK (1 skipped), 455 focused, Vitest 178/178, typecheck/build clean, harness 134/0, strict OpenSpec 2/0 + 18/0.


## 2026-12-04 — Read-only engineering takeover audit

Built the `NEXMATE_EXPERTISE/` knowledge base from source inspection at `a2c7a0e`: repository map, source register, architecture assessment, routing/grounding, retrieval/index, Frappe control plane/write lifecycle/packaging, egress/security, frontend/a11y, test/evaluation, engineering standards/observability, decision review, plus the required takeover audit and engineering roadmap. Read `AGENT_OPERATING_MANUAL.md`, `AGENTS.md`, `PROJECT.md`, `ARCHITECTURE.md`, `ROADMAP.md`, `SECURITY.md`, `EVALUATION.md`, `DEVELOPMENT.md`, `DECISIONS.md`, the active changes and the code behind the major claims. No product code, runtime configuration, dependency, data, Docker resource or external account changed; nothing was committed.

Verified strengths: the Frappe control/inference split, frozen envelope, session-user read adapter, capability/policy metadata gate, normalized draft-write lifecycle with hashes/locks/idempotency/uncertainty/fail-closed audit, single frontend `v-html` sink and read-only proposal card. Verified gaps: legacy M5 code-edit API without a developer-role gate and a default app-repository root (high-severity potential; Administrator-only and owner-bound execution; no normal-user escalation demonstrated; GET-able); config-as-consent egress defaults (high); BYOK self-consent broader than policy (high/decision); confidence uses the legacy BM25 generation (high); Desk suppresses installed-version context and denies the code route (product invariants); prompt-only grounding; no held-out evaluation; gitignored RAGAS artifacts; CI billing-blocked and Docker/upgrade/backup unproven; two frontend data bugs.

Runtime evidence: local `.venv` Python 3.12.3 ran 992 tests OK / 4 skipped (3 offline embedding ACL tests, 1 dirty-tree legacy test), 27.362s; Vitest 178/178 in 16 files; `vue-tsc` clean; Vite build 44 modules (JS 145.53 kB/CSS 26.58 kB); legacy harness 134/0; strict OpenSpec 2/0 changes + 18/0 specs. The 883 static count is a lower bound; 992 is the dynamic total, so the earlier discrepancy is resolved. Still unverified: no Chroma index, no live Frappe Bench/MariaDB, no model/provider, no Docker build, no CI run (billing lock). Independent security and fact-check reviews returned PASS with corrections (adopted): the code-edit path is Administrator-only and owner-bound, not normal-user RCE; the default code root is the NexMate app repository; frontend direct call sites are 161. Next recommendation: roadmap P0-1, owner approval required.


## 2026-12-04 — Per-class cloud consent, code-edit retirement and P1 batch

Merged PRs #10 (`b2955bc`), #11 (`dcfb345`) and #12 (`a82dd93`). P0-2/P0-3 per-connection per-class cloud consent: master + prompt/history/company/live switches default off, key not consent, local unaffected, server-default cloud ungranted, provider-scoped next-call revocation, active-key secret scan, UI badge/label and migration all-off. P0-1 retired the Desk M5 code-edit methods/executor/root/Git helpers and `force_uncertain`; standalone `tools/edit.py` remains. P1: active-generation confidence, content-free telemetry + expanded audit redaction, Frappe-supplied Desk versions with no shared lookup, read-only Desk code for role-derived developers (employees denied), code excerpts require company-content consent, credential-path denylist, OpenSpec 9.4/code-route reconciliation. Final local main: 1054 Python OK/1 skipped, 184/184 frontend, typecheck/build clean, legacy 134/0, OpenSpec 5/0 + 18/0. Reviews PASS after fixes. GitHub Actions billing-blocked; no live Frappe/Docker migration. Next P2.

## 2026-12-05 — Permanent local live environment (127.0.0.1:8099)

Provisioned the owner-facing disposable live site `nexmate-live.localhost` (Frappe 16.31.0 / ERPNext 16.33.0, MariaDB 11.8, Redis 6.2-alpine) in the private Docker Engine inside the NexMate WSL distro, with stable volumes and `restart: unless-stopped`. The committed definition is `scripts/live/compose.yaml`; the first compose file published `8099:8080` on all interfaces, now `127.0.0.1:8099:8080` only, which the running `ss` confirms. The one-shot creator sources the untracked mode-600 live `.env` as a compose secret, installs the app, creates and migrates the site, then writes a marker so later starts skip setup. `scripts/deploy-live.sh` builds the Vue bundle on the host (the image has no Node), replaces the copied assets and stale hashed bundles, rewrites only the two `copilot.bundle.*` keys in `assets.json`, migrates, clears cache, restarts the three app services, and fails unless the page and both bundles return HTTP 200. Fixed during provisioning: missing `PYTHONPATH` in backend/websocket, missing bundle keys in `assets.json`, first-nginx 502, and the admin password mismatch. Added `tests/test_live_deploy.py` (9 static contracts). Evidence: 1063 Python tests OK / 1 skipped, two successful deploys with HTTP 200 page and assets, `docker compose config` and `bash -n` clean. Independent code and security reviews PASS after fixes; no high/critical security findings. Not verified: generated answers (no inference service/provider), realtime, restore/rollback. No production or external data touched. Next: P2-1 held-out evaluation.

## 2026-12-05 — Vue-only UI, header restyle and GitHub-driven live deploys

Merged the owner-directed header restyle onto `main`: expand now releases the inline width so the `.cp-expanded` rule applies (a width drag releases expansion), pin is an accent-filled chip with a slashed glyph and accurate `aria-pressed`/label, the gear is a standard settings icon, and the `⋯` menu is gone — theme and settings are direct header buttons while New chat moved to the composer. Removed the legacy vanilla IIFE and its 138-check harness; `preview.html` now loads only the Vue bundle, the packaging tests pin the absence of `public/legacy/`, and the deploy script purges stale bare and `legacy/` copies from the shared assets volume. Added `scripts/live/auto-deploy.sh`: a systemd watcher in the NexMate WSL distro polls `origin/main` every 60 seconds, fast-forwards the watcher-owned `/home/nexmate/nexmate-deploy` checkout, and runs `scripts/deploy-live.sh`, so 8099 follows GitHub without manual deploys. The compose app mount follows `NEXMATE_APP_DIR`, which the deploy script exports from its own checkout. Evidence: Vitest 186/186, `vue-tsc` clean, Vite build 44 modules (JS 147.97 kB/CSS 26.88 kB), 1066 Python OK (1 skipped), strict OpenSpec 23/23, `bash -n` and `git diff --check` clean. Live: Desk loads `copilot.bundle.CsNM1b8Q.js` / `vL-CbO1a.css`, the retired `legacy/` and bare bundle paths return 404, the served bundle contains the consent UI, `allow_user_model_configs` is enabled on the disposable site, `Administrator` login works, and the `nexmate-live-deploy` service is active and enabled. No production data, writes or cloud consent changed.

## 2026-12-07 — P2-5 write-decision UI (narrowed: UI + local tests)

Implemented the owner-narrowed P2-5 write-decision UI on branch
`p2-5-write-decision-ui` (worktree `/home/nexmate/NexMate-p2-5`, base `84ee77a`),
without touching `/home/nexmate/NexMate`, the P2-1 worktree, the live Docker
stack or the live Administrator password.

Added `list_write_proposals` as a POST-only Frappe method with the exact `{cmd}`
input allowlist: it uses `_write_identity()`, calls
`proposals.list_proposals(actor, site)`, keeps only that actor/site's
`pending`/`approved` records, projects each through the existing bounded
`write_proposal_projection`, sorts newest first (expiry = creation + TTL), caps
at 50 and returns exactly `{"proposals": [...]}`. It never decides, executes or
creates, logs and skips an unreadable row, and refuses a store failure with a
bounded message. `tests/test_write_api.py` gained 10 list tests (POST-only
declaration, cmd-only input, guest refusal, session actor/site, foreign/other-
site omission, exact projection keys and no raw fields, pending/approved
filter, empty shape, newest-first + 50 cap, unreadable-row skip, no decide/
execute, bounded store failure); `tests/test_frappe_gateway.py` moved to 20
whitelisted methods / 5 POST-only.

Frontend: `src/services/proposals.ts` (Desk-only `frappeCall` transport with
exact-shape response validation and exactly `{proposal_id}` /
`{proposal_id, decision, reason}` bodies), store state/actions in
`chatStore.ts`, `ProposalInbox.vue` (opened from `#cp-proposals-btn`, hidden in
preview), `@proposals` in `HeaderActions.vue`, Escape handling and mounting in
`App.vue`, scoped CSS, and `_server_messages` plain-text humanization in
`gateway.ts`. The card is untouched and still read-only. Tests:
`frontend/tests/proposal-inbox.spec.ts` (10 tests: POST list, exact restore and
zero buttons/forms in the card, approve body with no reason and no execute,
request-changes reason required and supersede message, reject reason required,
expired hides controls, execute only after a second confirmation and only for
approved/`can_execute`, stale collapse to "Proposal not found.", extra-key
entries dropped, preview absence).

Evidence: focused `/home/nexmate/NexMate/.venv/bin/python -m unittest
tests.test_write_api` 26 OK; full `python -m unittest discover -s tests` 1077
OK / 1 skipped; Vitest 196/196 in 17 files; `vue-tsc` clean; Vite build 47
modules (JS 162.20 kB / CSS 30.44 kB); strict OpenSpec 5/0 changes and 18/0
specs; `git diff --check` clean. OpenSpec tasks 10.5, the frappe-api-gateway
list/POST/inbox scenarios and the erpnext-write-authorization POST requirement
were updated; the change is not archived.

Deliberately not done (owner scope): live suite in CI, multi-process/restart
tests, migration/rollback, RAG changes, push/merge/deploy. No live Desk,
8099 or real Frappe decision/execution was run, so P2-5 is locally verified
only; independent code and security review of the committed branch is the next
step.

## 2026-12-07 — P2-5 review follow-ups

Both independent reviews of `59607e5` returned PASS with non-blocking
findings; the requested fixes were applied on `p2-5-write-decision-ui` without
changing scope. `list_write_proposals` now skips legacy M5 rows by requiring
`operation == "business_write"` and `proposal_schema_version == 1` (mirroring
`_require_write_schema`) before projecting. `proposals.list_proposals` gained
optional `statuses`/`limit`, applied in the Frappe query
(`filters["status"] = ["in", ...]`, `order_by="expiry desc"`,
`limit_page_length`) and as a status filter plus newest-first slice in the
fallback; a Frappe query failure is logged as `proposal_list_query_failed` and
re-raised, so the API's bounded "Proposals are unavailable right now." error is
reachable instead of a silent empty inbox. The API passes
`statuses=WRITE_PROPOSAL_LIST_STATUSES, limit=WRITE_PROPOSAL_LIST_LIMIT`.
`chatStore.selectProposal` now reports the compensating list re-read's own
failure text. Optional F4 was applied in the inbox only: the row label trusts
the server's `can_decide` over a skewed client clock (the shared read-only card
helper is unchanged).

New tests: legacy-row omission, the bounded store query/limit call shape, a
Frappe-path failure surfacing the bounded API error, fallback status/limit
slicing, the double-failure message, and the skewed-clock label. Evidence:
`tests.test_write_api` 28 OK; full Python 1082 OK (1 skipped); Vitest 198/198
in 17 files; `vue-tsc` clean; Vite build 47 modules (JS 162.20 kB / CSS 30.44
kB); strict OpenSpec 5/0 changes and 18/0 specs; `git diff --check` and secret
scan clean. No push, merge, deploy or live run; the temporary
`frappe_app/node_modules` symlink was removed before commit.

## 2026-12-07 — P2-5 live deployment

Pushed `p2-5-write-decision-ui` to `main` (`b951794`) after independent code and
security reviews returned PASS and the targeted fixes were verified. The
systemd watcher deployed the head (`deploy ok b9517943de422b382c1d7fb26fd49203cf88fa43`);
`http://localhost:8099` returned HTTP 200. Desk loads the new bundle; the served
JS contains the proposal inbox (`cp-proposals-btn`, `list_write_proposals`, the
empty/not-found messages) and the CSS contains the inbox classes. With the
existing Administrator session, the owner-bound `list_write_proposals` POST
returned 200 with an empty list; a session GET was 403 (POST-only) and a guest
POST was 403. No proposal was decided or executed, no business write occurred,
and the Administrator password was not changed. Still deferred: live
decision/execution, live suite/CI, multi-process/restart, migration/rollback.

## 2026-12-08 — P3-1 local-only quality (FE-01/FE-02 + local checks)

Isolated worktree `/home/nexmate/NexMate-p3-1`, branch `p3-1-local-quality`,
base `main` `10d3cc3`. No CI (GitHub Actions retired), no push/merge/deploy, no
live stack, no production writes, no proposal-inbox/card change, no RAG code.

- **FE-01** (`chatStore.ts` `appendError`): reuse the id only when replacing
  the trailing assistant turn; otherwise allocate `nextMessageId++`. Added
  `Desk consecutive failed loads allocate unique message ids (FE-01)` — two
  in-flight failing `selectConversation` loads so the second error lands while
  the first error is the trailing non-assistant message; asserts unique
  `state.messages` ids and two rendered `.cp-msg`. Confirmed failing on the
  pre-fix store.
- **FE-02** (`deleteConversation`): added `if (state.busy || state.streaming)
  return;` before confirmation/reset. Added `Desk refuses to delete the active
  thread while streaming (FE-02)` — pending `ask`, delete is refused, no
  `confirm`, no `reset_conversation`, thread/messages kept; stream then
  resolved. Confirmed failing on the pre-fix store.
- Installed `ruff==0.17.6` and `coverage==7.18.0` into
  `/home/nexmate/NexMate/.venv`; pinned them in new `requirements-dev.txt`.
  `requirements.txt` untouched.
- New `ruff.toml`: minimal `E9,F63,F7,F82`, excludes for venvs/node_modules/
  dist/build/caches plus `evaluation/` (parked P2-1 RAGAS eval; two pre-existing
  `F821` left per the RAG boundary).
- New `.coveragerc`: sources `capabilities,config,orchestrator,ingestion,rag,
  service,tools,frappe_app`; `fail_under = 75`. Measured total **75.71%**
  (6030/7965); a clean run was 75.73% (6032/7965). Floor = 75 (round down).
- New `scripts/local-checks.sh` runs ruff, coverage+unittest, frontend
  typecheck/test/build, and OpenSpec strict (uses `openspec` if present, else
  pinned `npx @fission-ai/openspec@1.13.0`).

**Correction (same branch).** `.gitignore` is a likely shared file with the RAG
branch, so the commit's `.gitignore` addition was reverted; the file is back to
its base content. Tool output now stays outside the checkout: the script
creates a private cache root `${XDG_CACHE_HOME:-$HOME/.cache}/nexmate` (mode
700) and exports `RUFF_CACHE_DIR`/`COVERAGE_FILE` under it; `ruff.toml` and
`.coveragerc` carry no absolute paths. The script fails if `.coverage`,
`.ruff_cache` or `htmlcov` appears in the worktree. `.gitignore` untouched.

No-network mode: `SKIP_OPENSPEC=1` skips only OpenSpec with
`SKIP: SKIP_OPENSPEC=1 (no network fetch)`. The default fallback
`npx --yes @fission-ai/openspec@1.13.0` fetches and executes that exactly
pinned third-party CLI from the npm registry as the local user; it is
manual-only and not a project/runtime dependency.

Evidence (both runs exit 0, worktree clean): default run → ruff
`All checks passed!`, Python `Ran 1082 tests in 37.863s` `OK (skipped=1)`,
coverage `TOTAL 7965 1933 76%` floor 75, Vitest 17/200, `vue-tsc` clean, Vite
47 modules, OpenSpec 5/0 changes and 18/0 specs; `SKIP_OPENSPEC=1` run → same
checks minus OpenSpec, with a shim `npx` on `PATH` proven **not** invoked.
FE-01/FE-02 code and tests unchanged. The retired 2026-12-05 legacy IIFE
harness was not reintroduced. No live verification claimed; committed on the
branch only, awaiting independent review.

## 2026-12-08 — P3-1 merged and live

Merged `p3-1-local-quality` into `main` (`3eaa1ac`) after independent code
review PASS and security review PASS. FE-01 (duplicate message ids) and FE-02
(delete-while-streaming) are fixed with regression tests that fail on the
pre-fix store and pass at the tip. Local-only quality tooling is in place:
`ruff.toml`, `.coveragerc`, `requirements-dev.txt`, and
`scripts/local-checks.sh`; the security hardening uses a private
`~/.cache/nexmate` cache root (mode 700) and a `SKIP_OPENSPEC=1` no-network
path. Local evidence: ruff all passed; Python 1082 OK (1 skipped on a dirty
tree); coverage 75.71% with a measured floor of 75; frontend 200/200 in 17
files; typecheck clean; build 47 modules; strict OpenSpec 5/0 changes and
18/0 specs. No GitHub Actions/CI was used or edited; the legacy IIFE harness
was not reintroduced. The watcher reported
`deploy ok 3eaa1ac8286314f11cdbe8a81de5d2c9b8332e58`; `http://localhost:8099`
returned HTTP 200 and Desk loaded `copilot.bundle.B6sglrHQ.js` /
`copilot.bundle.DegyEauP.css`. No backend/API change, proposal
decision/execution, business write or Administrator password change occurred.
Carried notes: the script is the cache gate; FE-02 refuses all deletes while
busy/streaming (conservative); the npx OpenSpec fallback is manual-only,
version-pinned, and has no tarball integrity hash.

## 2026-12-08 — P3-3 owner decisions recorded

The product owner approved U1/U2/U4/U7/U8 (see DECISIONS.md): v1 single-site/future shared inference with strict isolation; AI-owned rebuildable index with Frappe authorization; HTTP+JSON/M2 auth/versioned /api/v1/signed user context/tools via Frappe/Frappe realtime/provider adapters; at-least-once idempotent execution with reconcile-before-retry, append-only audit/RBAC/redaction, 1-year default retention, RPO 15m/RTO 24h; v16-only/Python 3.12/SemVer 0.x/Bench+Docker/bench migrate/backup/restore/rollback. U-table updated; implementation/test evidence pending; no production/cloud/release approval; RAG branch untouched.

## 2026-12-08 — P3-3 decision evidence (partial)

Implemented bounded decision evidence in worktree `/home/nexmate/NexMate-p3-3`
on branch `p3-3-decision-evidence` (base `main` `642ce02`). No push, merge,
deploy, live-stack action, RAG-branch edit or RAG/LanceDB/knowledge-code
change. No U-item is marked fully verified.

- Added `tests/test_p3_3_decisions.py` (13 tests). U1: public metadata is
  global for any site, company/code/resolved-issue records are private per site
  including two sites of one company, restricted chunks still need role
  overlap, unstamped/invalid metadata fails closed, and the gateway form
  surface excludes `site`/`user`/`scope` (behavioral anchors:
  `tests/test_frappe_gateway.py::test_scope_field_cannot_be_supplied_by_browser`,
  `::test_current_site_is_canonical_not_public_hostname`). U7: a persistent
  idempotency key replays the stored proposal without a second execution, an
  uncertain outcome refuses blind retry and requires confirmed read-back before
  reconciliation, and audit entries are append-only/redacted/actor+site
  bounded. U8: `requires-python = ">=3.12"`, `frappe = ">=16,<17"`, SemVer 0.x,
  `apps.json` `directory: frappe_app`, pinned `frappe/erpnext:v16.33.0`, and
  the deploy script's normal `bench migrate`.
- Added
  `tests/test_write_proposals.py::test_uncertain_write_blocks_replay_until_reconciled`
  for the normalized business-write path: an uncertain write cannot be replayed
  into a new proposal, and after read-back reconciliation the replay returns the
  same row without invoking the executor.
- Narrow fix found by the new audit test: fallback
  `audit.query_by_correlation` required only a matching actor, so a same-actor
  query for another site returned entries. It now requires actor **and** site
  (explicit `NEXMATE_TEST_IS_MANAGER=1` override unchanged). No Frappe-side
  visibility behavior changed.
- `frappe_app/pyproject.toml` now declares Python `>=3.12` and Frappe
  `>=16,<17`; `__version__` remains `0.1.0`. The live v16.33.0 image is not
  capped below Python 3.13; exact Python-3.12 Docker parity is P3-2.
- Added `NEXMATE_EXPERTISE/ARCHITECTURE/P3-3_DECISION_EVIDENCE.md` mapping
  U1/U2/U4/U7/U8 to decisions, anchors, existing/new tests, status and gaps.
  U2/U4 RAG-branch anchors are listed by path only and were not verified or
  touched. `ARCHITECTURE.md`/`DECISIONS.md` were not edited.

Verification (local only; GitHub Actions/CI retired):
- First `scripts/local-checks.sh` failed at frontend typecheck with
  `vue-tsc: not found` because the fresh worktree had no
  `frappe_app/node_modules`. Installed with
  `cd frappe_app && corepack yarn install --frozen-lockfile` ("Done in
  2.18s"); no tracked file changed.
- Rerun `scripts/local-checks.sh` → exit `0`: ruff "All checks passed!";
  `Ran 1096 tests in 44.809s`; coverage `TOTAL 7965 1933 76%` (floor 75);
  frontend typecheck passed; vitest `17 passed (17)` files / `200 passed
  (200)` tests; vite build `copilot.bundle.B6sglrHQ.js` /
  `copilot.bundle.DegyEauP.css`; OpenSpec strict `18 passed, 0 failed
  (18 items)`.
- `git diff --check` → exit `0`.

Reported gaps, not claimed: U1 Knowledge Sources repository registry and
repository→site mapping (RAG branch), v16 public-index filtering, shared
multi-site inference/caches/jobs; U2 generation/publish/rollback/deletion
evidence; U4 `/api/v1/`/`contract_version`, signed user context, deadlines/
cancellation, provider conformance, realtime; U7 one-year retention, RPO 15m/
RTO 24h (P3-2), the legacy `code_edit` fallback's `succeeded`/`reconciled`-
only dedup (same-key `pending`/`approved`/`uncertain` retries can create a new
proposal; the Frappe branch has no creation-time dedup; dormant today with no
non-test callers or product-API path, not fixed); U8 Python-3.12
Docker parity, Docker matrix, backup/restore/rollback.

## 2026-12-08 — P3-3 evidence merged and deployed

P3-3 decision evidence merged to `main` (`48bb9c7`) after independent code and
security reviews PASS. Added decision-level tests for U1 (public docs global,
private sources per site, restricted-role overlap, fail-closed metadata,
browser cannot supply site/user/scope), U7 (persistent idempotency replay,
uncertain-outcome read-back before retry, append-only/redacted/actor+site
audit), and U8 (Python `>=3.12`, Frappe `>=16,<17`, SemVer 0.x, `apps.json`,
pinned v16 live image, normal `bench migrate`). Found and fixed a fallback
`audit.query_by_correlation` cross-site leak: it now requires actor and site.
Evidence report: `NEXMATE_EXPERTISE/ARCHITECTURE/P3-3_DECISION_EVIDENCE.md`;
no U-item is marked fully verified. U2/U4 remain RAG-branch evidence and were
not touched; U1 repository registry/shared inference, U7 retention/RPO/RTO and
the dormant legacy `code_edit` dedup gap, and U8 Docker/backup/restore/rollback
remain gaps. Local evidence: 1096 tests OK, coverage 76% (floor 75), ruff,
frontend 200/200, typecheck/build, OpenSpec 5/0 + 18/0. Watcher deployed
`48bb9c7`; 8099 returned HTTP 200. No production write, RAG change or
Administrator password change.

## [2026-12-08] GLM-5.3 replaces GLM-5.3-Flash

Owner directive applied across both bots: the Architect small model and its
reviewer/researcher/security agents, the RAG bot's RAGAS judge, and the RAG
rebuild spec/config/allowlist/tests now use `opencode-go/glm-5.3` (variant
max where selectable; proxy `glm-5.3`). `glm-5.3-flash` remains only in
historical evidence and archive entries. The Orca catalog confirms the model
and max effort. No generation call was made by this change.

## [2026-12-09] RAG code/gate judge -> Muse Ember 1.1 Free

Owner directive: the independent `rag-judge` reviewer now uses
`opencode-go/muse-ember-1.1-free#max`. The bot orchestrator remains SubQ, RAG
generation remains DeepSeek V4.1 Flash, and the RAGAS judge remains GLM-5.3.
Applied to the agent file, model policy, soul, memory, owner decisions, the
binding RAG spec/design and the active ACP snapshot. No model call was made.

## [2026-12-09] RAG generation -> Muse Ember 1.1 Free

Owner directive: RAG generation now uses `muse-ember-1.1-free` through the
LiteLLM proxy (OpenCode Go ID `opencode-go/muse-ember-1.1-free`). The code/gate
judge is also Muse Ember; the RAGAS judge remains GLM-5.3. The proxy config
gained the model and was restarted; its authenticated model list includes it.
Existing DeepSeek-era dev metrics require re-baselining. A minimal completion through the proxy returned OK (cost 0).
