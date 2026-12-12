"""Remove ONLY unmodified fine-tuning files from the previous Stage 10 patch.

Run from the LocalCodingAI project root. Dry run by default. --apply removes files whose
SHA256 matches the old published Stage 10 archive. Customized files are preserved.
Never removes outputs, trained weights, user datasets, or older project stages.
"""
from __future__ import annotations
import argparse
import hashlib
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
OLD_FILES = {'stage10/train_qlora.py': 'a517841f42f3fc04e944b3079e1463b2d12b6870d4a0396aba2f26383e7001cd', 'stage10/merge_adapter.py': '005b861ecbc94199a164a36a088e1e61fbad619547e05a055b6a439febfccc72', 'stage10/evaluate_adapter.py': '3524eac92569ecb6a50f886ef528becda4f60f7004b536237aa3fa77ac4aec0a', 'stage10/validate_dataset.py': '755682328b1a99b8699bc1c3aa8522554c62b7f2159f38e2cc99435066c43b0d', 'stage10/requirements-training.txt': '37529b23f503558c9873384753173d65f5736d0dcac6784992f1b4fdbbb7b90d', 'stage10/datasets/train.example.jsonl': '41ac740ee531a70fa14416a6cefc0a9771135afa15115e43694d559d47487f0b', 'stage10/datasets/validation.example.jsonl': 'e5690e49dfe5f91da74abf53a0763e59902c83a13522354e1850dc528bfcc0ce'}


def inspect(root: Path, *, apply: bool = False) -> list[tuple[str, str]]:
    result = []
    for relative, expected_hash in OLD_FILES.items():
        path = root / relative
        if not path.exists():
            result.append((relative, "already absent"))
        elif not path.is_file() or path.is_symlink():
            result.append((relative, "SKIPPED: not a regular file"))
        elif hashlib.sha256(path.read_bytes()).hexdigest() != expected_hash:
            result.append((relative, "SKIPPED: modified by user"))
        elif apply:
            path.unlink()
            result.append((relative, "removed"))
        else:
            result.append((relative, "safe to remove (--apply)"))
    return result


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--apply", action="store_true", help="Remove only byte-for-byte unmodified old training files")
    args = p.parse_args()
    for file, status in inspect(PROJECT, apply=args.apply):
        print(f"{status:35} {file}")
    print("Stage 1-9 files, existing results, datasets and model weights are never deleted.")

if __name__ == "__main__":
    main()
