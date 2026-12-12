"""Stage 7 sandbox limits. Only execution inside Docker; no host code execution."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
RUNS = ROOT / "data" / "sandbox_runs"
STAGING = ROOT / "data" / "sandbox_staging"
PREVIEW_TTL = 300
MAX_PREVIEWS = 32
MAX_SOURCE_FILES = 250
MAX_SOURCE_BYTES = 8 * 1024 * 1024
MAX_SINGLE_FILE = 512 * 1024
MAX_OUTPUT_CHARS = 65_536
MAX_SECONDS = 60

# Fixed images: never accept arbitrary image names from a frontend request.
PYTHON_IMAGE = "localcodingai-python:stage7"
NODE_IMAGE = "node:22-alpine"
JAVA_IMAGE = "eclipse-temurin:21-jdk"

PRESETS = {
    "python_syntax": ("Python syntax check", "Parse a .py file inside Docker (does not run its program).", PYTHON_IMAGE),
    "python_run": ("Python file", "Run one Python source file inside Docker.", PYTHON_IMAGE),
    "pytest": ("Python tests", "Run pytest offline against the project snapshot.", PYTHON_IMAGE),
    "node_check": ("JavaScript syntax check", "Check .js, .mjs or .cjs syntax.", NODE_IMAGE),
    "node_run": ("Node.js file", "Run one JavaScript file with Node.js.", NODE_IMAGE),
    "npm_test": ("npm test", "Run package.json test script offline; node_modules are excluded.", NODE_IMAGE),
    "npm_build": ("npm build", "Run package.json build script offline; dependencies may be unavailable.", NODE_IMAGE),
    "java_compile": ("Compile Java", "Compile .java to temporary container-only storage.", JAVA_IMAGE),
    "java_run": ("Run Java source", "Run a single Java .java source file (Java source launcher).", JAVA_IMAGE),
}

class SandboxError(Exception):
    def __init__(self, detail: str, status: int = 400):
        super().__init__(detail)
        self.status = status
