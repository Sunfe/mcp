import os
import stat
from pathlib import Path

from app.config import resolve_project_path


class EmptySourceListError(ValueError):
    def __init__(self, path: Path) -> None:
        self.path = path
        super().__init__(f"No directories listed in RAW_DIRS_FILE: {path}")


def scan_sources(raw_dir: Path, dirs_file: str) -> list[tuple[Path, Path]]:
    roots = [raw_dir]
    if dirs_file:
        manifest = Path(resolve_project_path(dirs_file))
        roots = []
        for line in manifest.read_text(encoding="utf-8-sig").splitlines():
            value = line.strip()
            if not value or value.startswith("#"):
                continue
            directory = Path(value).expanduser()
            if not directory.is_absolute():
                directory = raw_dir / directory
            roots.append(directory.resolve())
        if not roots:
            raise EmptySourceListError(manifest)

    for root in roots:
        if not stat.S_ISDIR(root.stat().st_mode):
            raise NotADirectoryError(f"Document source is not a directory: {root}")

    files: dict[Path, Path] = {}
    visited: set[Path] = set()
    for root in roots:
        category_root = raw_dir if root.is_relative_to(raw_dir) else root
        pending = [root]
        while pending:
            directory = pending.pop()
            if directory in visited:
                continue
            visited.add(directory)
            with os.scandir(directory) as entries:
                for entry in entries:
                    path = Path(entry.path)
                    if entry.is_dir(follow_symlinks=False):
                        pending.append(path)
                    elif path.suffix.lower() in (".txt", ".pdf", ".docx", ".doc"):
                        if stat.S_ISREG(entry.stat().st_mode):
                            files.setdefault(path, category_root)
    return sorted(files.items())
