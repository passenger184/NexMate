"""Central configuration for the ERPNext AI Copilot.

All tunables (paths, models, chunking, retrieval k, doc source) live here
or in `.env` — never as magic numbers elsewhere in the codebase.
"""

from pathlib import Path
import os

from dotenv import load_dotenv

# Load .env once, here, so every module reading env vars sees the same
# provider configuration.
load_dotenv()

NEXMATE_SERVICE_KEY = os.environ.get("NEXMATE_SERVICE_KEY")
NEXMATE_ENV = os.environ.get("NEXMATE_ENV", "production")
NEXMATE_DEV_UNAUTHENTICATED = os.environ.get("NEXMATE_DEV_UNAUTHENTICATED", "0")
NEXMATE_FRAPPE_SITE = os.environ.get("NEXMATE_FRAPPE_SITE")

# --- Paths ---------------------------------------------------------------
ROOT_DIR = Path(__file__).resolve().parent
DATA_DIR = ROOT_DIR / "data"
RAW_DOCS_DIR = DATA_DIR / "raw_docs"       # crawled markdown, cached locally
CHROMA_DIR = DATA_DIR / "chroma_db"        # persisted vector store (gitignored)

# Phase 2 code tools: the single directory tree every file operation is
# scoped to (SECURITY.md "Project-root scoping"). Configurable so the tool
# can be pointed at a real project checkout; defaults to this repo. One
# project, one root — no per-request roots, no workspace registry
# (ARCHITECTURE.md "Scope: single project for now").
_env_root = os.environ.get("PROJECT_ROOT")
PROJECT_ROOT = Path(_env_root).resolve() if _env_root else ROOT_DIR

# Upper bound for a single read_file response: protects the context window
# and the service from accidentally reading multi-MB artifacts. Reading
# something bigger should be a conscious decision (raise the config), not
# an accident.
MAX_READ_FILE_BYTES = int(os.environ.get("MAX_READ_FILE_BYTES", "1_000_000"))

# --- Tier-1 code search (Phase 2) ------------------------------------------
MAX_SEARCH_RESULTS = int(os.environ.get("MAX_SEARCH_RESULTS", "50"))
MATCH_LINE_MAX_CHARS = 240        # long lines are clipped, never wrapped
SEARCH_HARD_MATCH_CAP = 5000      # stop scanning beyond this many hits

# --- Tier-1 explain (Phase 2) ------------------------------------------------
EXPLAIN_MAX_SEARCH_TERMS = 5      # derived from the problem description
EXPLAIN_MAX_FILES = 4             # files whose excerpts reach the generator
EXPLAIN_MAX_EXCERPT_CHARS = 1600  # per-file excerpt ceiling
EXPLAIN_WINDOW_LINES = 14         # context lines around a hit when excerpting

# --- Tier-2 edit flow (Phase 2) ----------------------------------------------
# Proposals expire: a stale diff applied days later is how mistakes happen.
EDIT_PROPOSAL_TTL_MINUTES = int(os.environ.get("EDIT_PROPOSAL_TTL_MINUTES", "15"))

# --- Conversation budgets -----------------------------------------------------
# History arrives inline from Frappe-owned records
# (frappe-owned-conversation-state); inference keeps no sessions.
# SESSION_MAX_TURNS/CHARS bound what enters the prompt; the wire budget in
# service/auth.py mirrors them with headroom for in-flight threads.
SESSION_MAX_TURNS = 6        # exchanges (user+assistant) included in prompt
SESSION_MAX_CHARS = 6000     # hard char ceiling on serialized history

# --- ERPNext live API (Phase 5, read-only) -------------------------------------
ERPNEXT_TIMEOUT_SECONDS = 20
ERPNEXT_MAX_RESPONSE_BYTES = 2_000_000   # schema/doc payloads can be chunky
ERPNEXT_DEFAULT_LIST_LIMIT = 20
ERPNEXT_MAX_LIST_LIMIT = 100

# --- Orchestrator (Phase 6) ------------------------------------------------------
# How long the live instance's version info is trusted before re-fetching.
ORCHESTRATOR_VERSION_TTL_SECONDS = 600

# --- Conversational routing ------------------------------------------------------
# Minimum NLU self-reported confidence to execute a task directly; below
# this, a task-classified request gets a targeted clarification instead.
# This is routing confidence only — retrieval and answer confidence keep
# their own separate gates and values.
NLU_MIN_CONFIDENCE = float(os.environ.get("NLU_MIN_CONFIDENCE", "0.5"))

# How long the NLU classifier waits per attempt before giving up to the
# degraded path (heuristic-only routing or safe clarification). Small on
# purpose: classification is a tiny JSON decision, and a hung provider
# must surface as a fast honest fallback, not a multi-minute silence.
# Answer generation keeps its own longer budget inside rag/generator.
NLU_TIMEOUT_SECONDS = float(os.environ.get("NLU_TIMEOUT_SECONDS", "20"))

# --- Doc corpus ----------------------------------------------------------
SITEMAP_URL = "https://docs.frappe.io/sitemap.xml"

# Only ingest these spaces (URL path prefixes after the domain).
DOC_SPACE_PREFIXES = (
    "/erpnext/",
    "/framework/",
    "/hr/",
)

# Versioned subtrees are skipped: the baseline corpus is v16 only
# (RAG_REBUILD_SPEC.md §3B), and mixing v13/v14/v15 answers into one corpus
# would blur citations. See DECISIONS.md [2026-08-23]; older versions are
# admitted only when an administrator explicitly ingests them.
EXCLUDED_PATH_PATTERNS = (
    "/erpnext/v",
    "/framework/v",
    "/hr/v",
)


def is_excluded_doc_path(path: str) -> bool:
    """True if a URL/doc path is inside a versioned doc subtree.

    Matches '/erpnext/v13/...' but NOT '/erpnext/valuation-...' — plain
    substring matching would wrongly exclude every current-version page
    whose slug starts with 'v' (found 2026-08-24 when the loader filter
    deleted chunks for valuation/vat/volunteer pages).
    """
    for pattern in EXCLUDED_PATH_PATTERNS:
        if path.startswith(pattern):
            rest = path[len(pattern):len(pattern) + 1]
            if not rest or not rest.isalpha():
                return True
    return False

CRAWL_WORKERS = 4          # concurrent fetch threads (polite)
CRAWL_DELAY_SECONDS = 0.5  # per-thread pause between requests
CRAWL_TIMEOUT_SECONDS = 30
CRAWL_MAX_RETRIES = 3

# --- Embedding / chunking ------------------------------------------------
EMBEDDING_MODEL_NAME = "BAAI/bge-small-en-v1.5"

CHUNK_SIZE_TOKENS = 400        # target ceiling for oversized sections
CHUNK_OVERLAP_TOKENS = 50      # overlap when re-splitting oversized sections
# A node longer than this many characters (~600 tokens at ~4 chars/token)
# gets re-split. Char-based because it only decides *which* nodes to re-split;
# exact sizing is SentenceSplitter's job (token-based).
RESPLIT_THRESHOLD_CHARS = 2400

# Chunks shorter than this are heading fragments / markdown debris with no
# standalone meaning; indexing them pollutes citations (2.1% of corpus).
MIN_CHUNK_CHARS = 50

COLLECTION_NAME = "erpnext_docs"
SOURCE_TYPE_PUBLIC_DOC = "public_doc"

# --- RAG rebuild embeddings (rag-rebuild-v2) --------------------------------
# Qwen3 GPU embedding for the LanceDB serving store. The legacy
# EMBEDDING_MODEL_NAME above still serves the read-only Chroma rollback and is
# deliberately unchanged.
QWEN_EMBEDDING_MODEL = "Qwen/Qwen3-Embedding-0.6B"
# The model's configured 'query' prompt (config_sentence_transformers.json,
# verified 2026-12-07); documents embed with the empty 'document' prompt.
QUERY_INSTRUCTION = (
    "Instruct: Given a web search query, retrieve relevant passages "
    "that answer the query\nQuery:"
)
EMBED_DIM = 1024        # native 1024; 512 truncates via SentenceTransformer
EMBED_BATCH_SIZE = 8   # small batches: the reranker shares the 6 GB GPU
EMBED_DEVICE = "cuda"   # GPU only: the rebuild never falls back to CPU

# --- RAG rebuild reranker (rag-rebuild-v2 Phase 3) --------------------------
# Cross-encoder that rescoring the fused candidate pool. Same 6 GB GPU as the
# embedder: fp16, tiny batches, and a bounded pair length so long chunks
# cannot blow up attention memory.
QWEN_RERANKER_MODEL = "Qwen/Qwen3-Reranker-0.6B"
RERANK_DEVICE = "cuda"    # GPU only: the rebuild never falls back to CPU
RERANK_BATCH_SIZE = 4
RERANK_MAX_LENGTH = 1024  # tokens per (query, passage) pair, truncation cap

# --- RAG rebuild query tracing (rag-rebuild-v2 Phase 3) --------------------
# One bounded JSONL record per query (top-30 candidates, scores, confidence,
# latency). Under data/ so it is gitignored; tests point settings.trace_dir
# at a temporary directory or disable tracing entirely.
TRACE_DIR = DATA_DIR / "traces"
TRACE_MAX_CANDIDATES = 30
TRACE_TEXT_PREVIEW_CHARS = 200

# --- Retrieval -----------------------------------------------------------
# Manual testing against EVALUATION.md questions (2026-08-23, v3 index):
# k=5 missed relevant pages that sat at ranks 6-7 ("create a custom app",
# "child tables"); k=8 surfaces them. Per-document dedupe below keeps the
# effective context diverse rather than one page's sections filling top-k.
RETRIEVAL_K = 8
CANDIDATE_MULTIPLIER = 2   # fetch K*M raw hits per signal, then fuse + dedupe

# --- Hybrid keyword+vector retrieval ---------------------------------------
# Added 2026-08-24 after the verification run showed pure-vector retrieval
# (a) burying exact-term pages (bench commands for Q12) and (b) gating on a
# noisy chunk's top cosine, refusing questions whose correct page sat in the
# candidate pool at mediocre similarity (Q5/Q6/Q15). Both signals are fused
# with Reciprocal Rank Fusion before best-per-document dedupe.
# See DECISIONS.md [2026-08-24].
RRF_K = 60                 # standard RRF dampener; rank weight = 1/(RRF_K + rank)
BM25_K1 = 1.5              # Okapi term-frequency saturation
BM25_B = 0.75              # Okapi document-length normalization
# Lexical evidence outweighs pure vector rank in fusion: without this,
# vector-similar filler chunks (bm25=0, cos~0.75) crowd exact-term pages out
# of top-k (found 2026-08-24 tuning Q3: hooks.md's override_doctype_class
# section lost its slot to unrelated pages the embedding model merely finds
# topic-adjacent).
FUSION_VECTOR_WEIGHT = 1.0
FUSION_KEYWORD_WEIGHT = 1.5
# Phase 3: project material (our_code/company_doc) gets a modest rank
# boost in fusion — but ONLY for project-scoped questions. A generic
# how-to ("how do I create a custom DocType?") must rank public docs on
# merit; boosting company chunks that merely MENTION the topic hijacks
# the answer (found live 2026-08-24, Phase 6 routing checks).
FUSION_COMPANY_BOOST = 1.25
# Substrings whose presence marks a question as about THIS repository.
PROJECT_SCOPE_HINTS = (
    "in this repo", "in this project", "this codebase", "this project",
    "our code", "our repo", "our project", "the copilot",
    "this assistant", "tools/", "rag/", "service/", "ingestion/",
    "frappe_app",
)
# A document may take a SECOND top-k slot when another of its chunks carries
# near-equal lexical evidence (bm25 >= this fraction of the page's best).
# Huge multi-section pages (hooks.md: 94 chunks) otherwise lose the exact
# section that answers the question to a sibling that ties lexically but
# ranks better semantically (found 2026-08-24 tuning Q3).
DOC_SECOND_CHUNK_MIN_RELATIVE_BM25 = 0.9

# --- Confidence thresholds ------------------------------------------------
# Calibrated against measured distributions on the v3/v4 index / eval probes
# (2026-08-23): dev-question top similarities spanned 0.766-0.848,
# off-domain negatives 0.623-0.719. Recalibrated 2026-08-24 for hybrid
# retrieval (see progress/CURRENT.md): the keyword term-coverage signal now
# participates in the gate, because cosine alone could not separate
# keyword-overlap negatives (0.74-0.76) from hard positives (0.75-0.80).
# Gating policy (service/main.py + retriever.classify_confidence):
#   no_match - distinctive query terms appear nowhere in the retrieved
#              chunks (coverage veto) OR top similarity < LOW: refuse,
#              empty sources, no LLM call.
#   low      - topically close but below the confident bar: deterministic
#              refusal, nearest sources shown, no LLM call.
#   high     - strong vector similarity, or solid similarity corroborated
#              by exact keyword evidence: generate an answer.
CONFIDENCE_HIGH_MIN_SIMILARITY = 0.80
# Below this even "high" needs keyword corroboration to answer; above the
# old refusal line so mediocre-but-real matches can still be rescued.
CONFIDENCE_RESCUE_MIN_SIMILARITY = 0.74
# Just above the highest measured off-domain negative (0.719): anything
# below this is treated as not-about-the-corpus -> no_match, no LLM call.
CONFIDENCE_LOW_MIN_SIMILARITY = 0.72
# Keyword corroboration required to rescue a sub-HIGH similarity into "high".
CONFIDENCE_RESCUE_MIN_COVERAGE = 0.45
# Coverage veto: if even the best retrieved chunk contains almost none of
# the query's distinctive terms, the match is keyword-overlap noise ->
# no_match regardless of cosine (fixes negatives scoring 0.74+ via generic
# words like "frappe"/"configure").
CONFIDENCE_NO_MATCH_MAX_COVERAGE = 0.05
# A query term appearing in <= this many corpus documents is too rare to
# justify the coverage RESCUE into "high": when the only distinctive
# evidence is near-absent AND cosine is merely mediocre, decline instead.
# Needed once Phase 3 indexed our own journals — they mention past negative
# probes verbatim (e.g. auto_sync_with_jupiter, df=4 across progress files),
# which defeats the df=0 veto for exactly those fabricated-feature
# questions (found 2026-08-24). Legit rescues use common vocabulary; the
# primary cos>=0.80 path is unaffected.
CONFIDENCE_RARE_TERM_DF_MAX = 4

# --- M4 ACL-aware retrieval ------------------------------------------------
# Coarse-grained knowledge access (NOT ERPNext permission parity). Chunk
# metadata: site (empty = global public), visibility in ACL_VISIBILITY_TIERS,
# allowed_roles (required iff restricted). See rag/acl.py.
ACL_VISIBILITY_TIERS = ("public", "site", "restricted")
ACL_DERIVED_BY_MARKER = "frappe-gateway"
ACL_LEGACY_DERIVED_BY_MARKER = "legacy-direct"
ACL_CORPUS_VISIBILITY_DEFAULTS = {
    "public_doc": "public",
    "company_doc": "site",
    "our_code": "site",
    "resolved_issue": "site",
}
ACL_SCHEMA_VERSION = 1

# --- M4 index generations --------------------------------------------------
# Generations live beside the vector store; the active pointer names the
# collection suffix serving traffic ("" = legacy pre-generation store).
GENERATIONS_DIR = DATA_DIR / "generations"
GENERATION_ACTIVE_POINTER = "active.json"
GENERATION_STAGED_PREFIX = "staged-"
GENERATION_KEEP_PRIOR = 1  # prior generations retained for rollback

# --- RAG rebuild (rag-rebuild-v2): LanceDB generation store -----------------
# New serving store; the Chroma store and its generations/active.json stay
# read-only rollback. LanceDB manifests and pointer live in their own
# subdirectory so the two generation ledgers can never collide.
LANCEDB_DIR = DATA_DIR / "lancedb_db"
LANCEDB_GENERATIONS_DIR = GENERATIONS_DIR / "lancedb"
LANCEDB_ACTIVE_POINTER = "active.json"
LANCEDB_TABLE_PREFIX = "chunks__"

# --- RAG rebuild personal scope (rag-rebuild-v2 Phase 4) -------------------
# Personal Conversation Knowledge lives in its own ephemeral table per chat
# inside the same LanceDB database as the company generations - never in a
# company generation table. The table name is a hash of the session id, so a
# raw session id (which may identify a person) never becomes a path or table
# name. TTL deletion is driven by a sidecar timestamp under the LanceDB
# generation ledger; purge runs (bounded) on every personal write and read.
PERSONAL_TABLE_PREFIX = "personal__"
PERSONAL_SIDECAR_DIR = LANCEDB_GENERATIONS_DIR / "personal"
PERSONAL_TTL_HOURS = float(os.environ.get("PERSONAL_TTL_HOURS", "24"))
PERSONAL_MAX_SESSION_ID_CHARS = int(
    os.environ.get("PERSONAL_MAX_SESSION_ID_CHARS", "200"))
PERSONAL_PURGE_MAX_TABLES = int(
    os.environ.get("PERSONAL_PURGE_MAX_TABLES", "64"))
PERSONAL_MAX_ROWS_PER_WRITE = int(
    os.environ.get("PERSONAL_MAX_ROWS_PER_WRITE", "1000"))
# The personal vector pool is fused into the company RRF as its own weighted
# list (Phase 4); both are sweep variables in Phase 5.
PERSONAL_TOP_K = 10
PERSONAL_FUSION_WEIGHT = 1.0

# --- M4 egress policy ------------------------------------------------------
# Deny-by-default: a provider call transmits only under an explicit
# (data_class, provider, purpose) grant. The configured generation provider
# is granted its standard purposes; local embeddings are granted; anything
# else (including any cloud path not explicitly granted) is refused.
# Production grants remain a user approval recorded in DECISIONS.md.
EGRESS_DATA_CLASSES = ("prompt", "history", "company_content", "live_result",
                       "embedding", "telemetry", "debug", "eval")
EGRESS_PURPOSES = ("answer", "retry", "nlu", "condense", "embed",
                   "evaluate", "health", "write_intent")
EGRESS_LOCAL_PROVIDER = "local"
EGRESS_MARKER_PREFIX = "NXM4MARK"

# --- RAG rebuild generation (rag-rebuild-v2 Phase 3) -----------------------
# The rebuilt flow generates through the owner-approved LiteLLM proxy
# (RAG_REBUILD_SPEC.md §2); Ollama survives only as the legacy rollback path
# (`GENERATION_PROVIDER=ollama`). The proxy serves DeepSeek V4.1 Flash for
# generation and GLM-5.3-Flash for the independent RAGAS judge. The proxy key
# is LITELLM_MASTER_KEY in the environment at call time: never a config value,
# never logged, never placed in a prompt.
GENERATION_PROVIDER = os.environ.get("GENERATION_PROVIDER", "litellm_proxy")
GENERATION_MODEL = os.environ.get("GENERATION_MODEL", "deepseek-v4.1-flash")
GENERATION_BASE_URL = os.environ.get(
    "GENERATION_BASE_URL", "http://127.0.0.1:49015")
# Output budget per call. The generation model is a reasoning model: it
# spends tokens on reasoning before emitting the answer, so the budget must
# cover both. 2048 keeps one answer bounded without truncating instructions.
GENERATION_MAX_TOKENS = int(os.environ.get("GENERATION_MAX_TOKENS", "2048"))
# The RAGAS judge MUST remain a different model from the generator
# (RAG_REBUILD_SPEC.md §2: never self-judge).
RAGAS_JUDGE_MODEL = os.environ.get("RAGAS_JUDGE_MODEL", "glm-5.3-flash")

# Explicit owner-approved cloud grant for the rebuilt flow (RAG_REBUILD_SPEC
# §2 approves cloud access for this rebuild). Only the named proxy is granted:
# prompt/history for answer, retry, condense and nlu, company_content for
# answer, retry and nlu (condensation never carries company content; the
# eval/evaluate grant returns in Phase 5 when the GLM judge is wired). It
# deliberately does NOT cover live ERP results or write-intent payloads -
# SECURITY.md requires recorded owner approval for those and none is recorded
# - so those calls are refused, never silently downgraded. Every other
# provider stays deny-by-default. Set EGRESS_REBUILD_CLOUD_APPROVED=0 to
# revoke the grant.
EGRESS_REBUILD_CLOUD_APPROVED = os.environ.get(
    "EGRESS_REBUILD_CLOUD_APPROVED", "1").strip().lower() not in (
        "0", "false", "no", "off", "")
EGRESS_REBUILD_CLOUD_PROVIDER = "litellm_proxy"
