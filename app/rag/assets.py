from __future__ import annotations

import hashlib
import stat
from pathlib import Path
from pydantic import BaseModel, ConfigDict, StrictInt

from app.rag.models import ModelFile, ModelSpec, RagError


class TokenConfig(BaseModel):
    model_config = ConfigDict(extra="ignore", protected_namespaces=())
    model_max_length: StrictInt | None = None
    max_length: StrictInt | None = None
    truncation_side: str = "right"


def inventory(directory: Path) -> tuple[ModelFile, ...]:
    if not directory.is_absolute() or not directory.is_dir():
        raise RagError("model_directory_missing")
    result: list[ModelFile] = []
    pending = [directory]
    while pending:
        path = pending.pop()
        state = path.lstat()
        if path.is_symlink() or getattr(state, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise RagError("model_link_forbidden")
        if path.is_dir():
            pending.extend(path.iterdir())
        elif path.is_file():
            with path.open("rb") as stream:
                checksum = hashlib.file_digest(stream, "sha256").hexdigest()
            result.append(ModelFile(path=path.relative_to(directory).as_posix(), sha256=checksum, bytes=state.st_size))
    return tuple(sorted(result, key=lambda item: item.path))


def verify_assets(spec: ModelSpec) -> None:
    if not spec.files or inventory(Path(spec.directory)) != spec.files:
        raise RagError("model_files_mismatch")
    config = TokenConfig.model_validate_json((Path(spec.directory) / "tokenizer_config.json").read_bytes())
    limits = [value for value in (config.model_max_length, config.max_length) if value is not None and 0 < value < 2**63]
    if not limits or min(limits) != spec.max_tokens or config.truncation_side != "right":
        raise RagError("model_token_policy_mismatch")
