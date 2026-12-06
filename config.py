"""Settings for UniMate: plain constants. Only API keys come from .env."""
import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

TIMEZONE = ZoneInfo("Asia/Dhaka")

# --- models ---
# Tried in this order; a model with no API key in .env is skipped.
MODELS = [
    "openai:gpt-4o-mini",
    "google_genai:gemini-3.5-flash-lite",
    "google_genai:gemini-3.1-flash-lite",   # a second Gemini: a 503 "high demand" is per model, not per key
    "groq:openai/gpt-oss-20b",
]
MAX_OUTPUT_TOKENS = 4096    # a cap, not a cost
REQUEST_TIMEOUT_S = 45
MAX_RETRIES = 0
RETRY_ATTEMPTS = 3
GROQ_MAX_OUTPUT_TOKENS = 2000
GROQ_SDK_RETRIES = 3     # Groq waits as long as its 429 says
GEMINI_RPS = 0.2         # Gemini free tier: 15 requests a minute; one shared limiter for all calls
GEMINI_BURST = 3
KEY_NAMES = {"openai": "OPENAI_API_KEY", "google_genai": "GEMINI_API_KEY", "groq": "GROQ_API_KEY"}

# --- embeddings: OpenAI if its key exists, otherwise Gemini (768 dims) ---
OPENAI_EMBED = "text-embedding-3-small"
GEMINI_EMBED = "gemini-embedding-2"
GEMINI_EMBED_DIM = 768

# --- knowledge base ---
STATE = ROOT / ".state"
QDRANT_PATH = STATE / "qdrant"
COLLECTION = "iiuc_handbook"
SOURCES = ROOT / "sources"
CATALOG = SOURCES / "catalog" / "cse_courses.json"
CHUNK_SIZE = 1800        # characters, about 450 tokens
CHUNK_OVERLAP = 200
RETRIEVE_K = 5

# --- memory ---
CHECKPOINT_DB = STATE / "checkpoints.sqlite"
PROFILE_DB = STATE / "profiles.sqlite"
# Class tests, exams, assignments. The deadline MCP server is a child process, so the path can come from the
# environment (the evaluation points it at its own file).
DEADLINES_DB = Path(os.environ.get("UNIMATE_DEADLINES_DB") or STATE / "deadlines.sqlite")
KEEP_MESSAGES = 12

# --- the agent ---
RECURSION_LIMIT = 60
MAX_AGENT_STEPS = 6      # model turns in one ReAct loop (each may call several tools)
MAX_REVISIONS = 2        # times verify can send a plan back to the agent
USE_MCP = True           # catalog tools through the MCP server (False: call catalog.py in-process)

# --- academic rules (IIUC Rules and Regulations on Registration and Examination) ---
# Table 3.3, Faculty of Science and Engineering column: (lowest GPA of the band, maximum credit hours).
WORKLOAD_FSE = [(3.75, 28), (3.50, 26), (2.75, 24), (2.25, 22), (2.00, 20), (1.70, 15), (0.0, 12)]
OUTGOING_EXTRA_CH = 6           # 13.1: an outgoing student may register 6 CH over the limit
MIN_LOAD_CH = 12                # 3.7: the load may not fall below 12 CH after withdrawal
MAX_IMPROVEMENTS = 2            # 5.3.5
IMPROVABLE = {"B-", "C+", "C", "D"}   # 5.3.1: "B-" or below, up to a pass grade
MAX_SEMESTERS = 12              # 8.1.5: honours programs, maximum duration

GRADE_POINTS = {"A+": 4.0, "A": 3.75, "A-": 3.5, "B+": 3.25, "B": 3.0, "B-": 2.75,
                "C+": 2.5, "C": 2.25, "D": 2.0, "F": 0.0, "X": 0.0, "Y": 0.0}
FAILED = {"F", "X", "Y"}        # X: absent in the final, Y: barred; both count as F


def now() -> datetime:
    return datetime.now(TIMEZONE)
