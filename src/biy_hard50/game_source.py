"""Resolve a user-supplied Baba Is You installation (directory or .tar.gz archive).

This benchmark was developed and verified against **Baba Is You Linux x86-64
Version 481d**. Other Linux builds or installations (Steam, itch.io, GOG) are
accepted on a best-effort basis; pass ``strict_481d=True`` to fail closed on
version or prompt-digest mismatches.

Only the 50 Baba Bench Hard levels under ``Data/Worlds/baba/`` are checked — custom
worlds, workshop packs, or editor drafts elsewhere in ``Data/Worlds/`` are
ignored.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from importlib import resources
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import tarfile
import tempfile
from typing import Any

from .config import HARD50_WORLD, REFERENCE_ARCHIVE_SHA256, REFERENCE_GAME_VERSION


class GameSourceError(RuntimeError):
    """Raised when a supplied Baba Is You directory or archive cannot be used."""


@dataclass(frozen=True)
class Hard50LevelSpec:
    index: int
    world: str
    level_id: str
    episode_id: str
    task_id: str
    name: str
    reference_481d_initial_state_hash: str
    reference_481d_prompt_sha256: str
    reference_481d_prompt_chars: int


@dataclass(frozen=True)
class ResolvedGame:
    game_root: Path
    source_path: Path
    source_kind: str  # "directory" | "archive"
    archive_sha256: str | None
    executable: Path
    warnings: tuple[str, ...] = ()


def load_hard50_roster() -> dict[str, Any]:
    """Load the packaged copyright-free Baba Bench Hard v1 roster manifest."""

    data_file = resources.files("biy_hard50.data").joinpath("hard50_v1.json")
    return json.loads(data_file.read_text(encoding="utf-8"))


def hard50_levels() -> tuple[Hard50LevelSpec, ...]:
    """Return the 50 Baba Bench Hard v1 levels in canonical roster order."""

    manifest = load_hard50_roster()
    return tuple(
        Hard50LevelSpec(
            index=int(item["index"]),
            world=str(item["world"]),
            level_id=str(item["level_id"]),
            episode_id=str(item["episode_id"]),
            task_id=str(item["task_id"]),
            name=str(item["name"]),
            reference_481d_initial_state_hash=str(
                item["reference_481d"]["initial_state_hash"]
            ),
            reference_481d_prompt_sha256=str(
                item["reference_481d"]["prompt_v5_sha256"]
            ),
            reference_481d_prompt_chars=int(
                item["reference_481d"]["prompt_v5_chars"]
            ),
        )
        for item in manifest["levels"]
    )


def default_cache_dir() -> Path:
    env = os.environ.get("BIY_HARD50_CACHE_DIR")
    if env:
        return Path(env).expanduser()
    xdg = os.environ.get("XDG_CACHE_HOME")
    base = Path(xdg).expanduser() if xdg else Path.home() / ".cache"
    return base / "biy-hard50" / "game"


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def _find_game_root_in_dir(root: Path) -> Path:
    """Locate the directory containing Data/Worlds and a Linux game binary."""

    candidates: list[Path] = []
    if (root / "Data" / "Worlds").is_dir():
        candidates.append(root)
    else:
        for child in sorted(root.iterdir()):
            if child.is_dir() and (child / "Data" / "Worlds").is_dir():
                candidates.append(child)
    if not candidates:
        raise GameSourceError(
            f"Could not find 'Data/Worlds' inside {root}. "
            "Pass your extracted Baba Is You directory (e.g. '.../Baba Is You') "
            "or a Linux .tar.gz archive."
        )
    if len(candidates) > 1:
        raise GameSourceError(
            f"Found multiple candidate Baba Is You roots in {root}: "
            + ", ".join(str(c) for c in candidates)
        )
    return candidates[0].resolve()


def _find_linux_executable(game_root: Path) -> Path:
    for rel in ("bin64/Chowdren", "Chowdren", "run.sh"):
        candidate = game_root / rel
        if candidate.is_file():
            return candidate
    raise GameSourceError(
        f"No Linux Baba Is You executable found under {game_root} "
        "(expected 'bin64/Chowdren', 'Chowdren', or 'run.sh'). "
        f"Native extraction and replay require a {REFERENCE_GAME_VERSION}-compatible "
        "Linux x86-64 build of Baba Is You."
    )


def _safe_extract_tar_gz(archive: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    dest_resolved = destination.resolve()
    with tarfile.open(archive, mode="r:gz") as tf:
        for member in tf.getmembers():
            posix = PurePosixPath(member.name)
            if posix.is_absolute() or ".." in posix.parts:
                raise GameSourceError(f"Unsafe path in archive: {member.name!r}")
            if not (member.isdir() or member.isfile() or member.issym()):
                continue
            target = (dest_resolved / Path(*posix.parts)).resolve()
            if target != dest_resolved and dest_resolved not in target.parents:
                raise GameSourceError(f"Archive path escapes target: {member.name!r}")
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
            elif member.isfile():
                target.parent.mkdir(parents=True, exist_ok=True)
                src = tf.extractfile(member)
                if src is None:
                    continue
                with src, target.open("wb") as out:
                    shutil.copyfileobj(src, out)
                os.chmod(target, member.mode & 0o777 or 0o644)


def verify_hard50_files_present(
    game_root: Path,
    levels: tuple[Hard50LevelSpec, ...] | None = None,
) -> list[str]:
    """Check that all requested Baba Bench Hard .l/.ld files exist under Data/Worlds/baba.

    Deliberately ignores every other world or custom level in Data/Worlds/.
    Returns a list of missing relative paths (empty when valid).
    """

    selected = levels if levels is not None else hard50_levels()
    world_dir = game_root / "Data" / "Worlds" / HARD50_WORLD
    missing: list[str] = []
    if not (world_dir / "world_data.txt").is_file():
        missing.append(f"Data/Worlds/{HARD50_WORLD}/world_data.txt")
    for spec in selected:
        for ext in (".l", ".ld"):
            p = world_dir / f"{spec.level_id}{ext}"
            if not p.is_file():
                missing.append(f"Data/Worlds/{spec.world}/{spec.level_id}{ext}")
    return missing


def resolve_game_source(
    game_path: str | Path,
    *,
    cache_dir: str | Path | None = None,
    strict_481d: bool = False,
    levels: tuple[Hard50LevelSpec, ...] | None = None,
) -> ResolvedGame:
    """Resolve an extracted Baba Is You directory or .tar.gz archive.

    - Directories (Steam, itch.io, GOG, or previously extracted archives) are used
      directly without copying.
    - ``.tar.gz`` archives are extracted into ``cache_dir/<sha256>/`` once and
      reused on subsequent calls.
    - Non-481d archives emit a warning and proceed best-effort unless
      ``strict_481d=True``.
    """

    source = Path(game_path).expanduser().resolve()
    if not source.exists():
        raise GameSourceError(f"Game path does not exist: {source}")

    warnings: list[str] = []
    archive_sha256: str | None = None

    if source.is_dir():
        game_root = _find_game_root_in_dir(source)
        source_kind = "directory"
    elif source.is_file():
        archive_sha256 = _sha256_file(source)
        if archive_sha256 != REFERENCE_ARCHIVE_SHA256:
            msg = (
                f"Archive SHA-256 ({archive_sha256[:12]}...) does not match the "
                f"reference Linux {REFERENCE_GAME_VERSION} archive "
                f"({REFERENCE_ARCHIVE_SHA256[:12]}...). Proceeding on a best-effort basis."
            )
            if strict_481d:
                raise GameSourceError(msg)
            warnings.append(msg)
        cache_base = (
            Path(cache_dir).expanduser().resolve()
            if cache_dir is not None
            else default_cache_dir().resolve()
        )
        target_dir = cache_base / archive_sha256
        marker = target_dir / ".extracted-ok"
        if not marker.is_file():
            cache_base.mkdir(parents=True, exist_ok=True)
            staging = Path(tempfile.mkdtemp(prefix=".extract-", dir=cache_base))
            try:
                _safe_extract_tar_gz(source, staging)
                _find_game_root_in_dir(staging)
                (staging / ".extracted-ok").write_text(archive_sha256 + "\n", encoding="utf-8")
                if target_dir.exists():
                    shutil.rmtree(target_dir)
                staging.replace(target_dir)
            except BaseException:
                shutil.rmtree(staging, ignore_errors=True)
                raise
        game_root = _find_game_root_in_dir(target_dir)
        source_kind = "archive"
    else:
        raise GameSourceError(f"Unsupported game path (expected directory or .tar.gz): {source}")

    executable = _find_linux_executable(game_root)
    missing = verify_hard50_files_present(game_root, levels=levels)
    if missing:
        preview = ", ".join(missing[:5])
        suffix = f" (and {len(missing) - 5} more)" if len(missing) > 5 else ""
        raise GameSourceError(
            f"Missing required Baba Bench Hard level files under {game_root}: {preview}{suffix}"
        )

    return ResolvedGame(
        game_root=game_root,
        source_path=source,
        source_kind=source_kind,
        archive_sha256=archive_sha256,
        executable=executable,
        warnings=tuple(warnings),
    )
