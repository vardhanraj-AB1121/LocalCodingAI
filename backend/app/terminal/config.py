"""Local-only, approval-gated commands. NOT a code execution sandbox."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
LOG_ROOT = ROOT / "data" / "terminal_runs"
PREVIEW_TTL = 300
MAX_PENDING = 64
MAX_OUTPUT_CHARS = 96_000
MAX_RUN_SECONDS = 120
ALLOWED_PRESETS = {
    "python_syntax": ("Python syntax check", "Compile a chosen .py file; does not run its main program."),
    "python_run": ("Run Python file", "Run a chosen trusted .py program. It can access your computer."),
    "pytest": ("Python tests (pytest)", "Run project tests. Test code can access your computer."),
    "npm_test": ("Node test script", "Run the package.json test script. It can execute arbitrary code."),
    "npm_lint": ("Node lint script", "Run the package.json lint script."),
    "npm_typecheck": ("Node typecheck script", "Run the package.json typecheck script."),
    "npm_build": ("Node build script", "Run the package.json build script; it can execute arbitrary code."),
    "java_compile": ("Java compile", "Compile a chosen trusted .java file; creates .class files."),
}

class TerminalError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status
