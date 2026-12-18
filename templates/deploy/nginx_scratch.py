"""Prepare a separate nginx configuration graph and run only its syntax check."""

from __future__ import annotations

import argparse
import glob
import hashlib
import re
import shutil
import subprocess
from pathlib import Path

TOKEN = re.compile(r'#[^\n]*|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|[{};]|[^\s{};]+')


def scratch(source: Path, candidate: Path, destination: Path, nginx: str) -> None:
    source = source.resolve()
    destination = destination.resolve()
    if (
        destination.exists()
        or destination.is_relative_to(source)
        or not (source / "nginx.conf").is_file()
    ):
        raise ValueError("scratch must be new and outside the source")
    candidate_text = candidate.read_text()
    if "@" in candidate_text:
        raise ValueError("unrendered deployment parameter")
    destination.mkdir(parents=True, mode=0o700)
    # Snapshot the complete tree, dereferencing config symlinks into the private copy.
    # Included paths are rewritten below; writing the copy cannot follow a live symlink.
    shutil.copytree(source, destination, symlinks=False, dirs_exist_ok=True)
    (destination / "logs").mkdir(exist_ok=True)
    copied: dict[Path, Path] = {}
    active: set[Path] = set()
    candidate_included = False

    def map_path(path: Path) -> Path:
        resolved = path.resolve()
        if resolved.is_relative_to(source):
            return destination / resolved.relative_to(source)
        # Only referenced public configuration files are copied, never certificate keys.
        return (
            destination
            / "included-external"
            / hashlib.sha256(str(resolved).encode()).hexdigest()
            / resolved.name
        )

    def rewrite(path: Path, text: str, target: Path, main: bool = False) -> str:
        tokens = [token for token in TOKEN.finditer(text) if not token.group().startswith("#")]
        edits: list[tuple[int, int, str]] = []
        statement: list[re.Match[str]] = []
        http_closes: list[int] = []
        contexts: list[str] = []
        for token in tokens:
            value = token.group()
            if value == "{":
                contexts.append(statement[0].group() if statement else "")
                statement = []
            elif value == "}":
                if not contexts:
                    raise ValueError("unbalanced configuration")
                if contexts.pop() == "http":
                    http_closes.append(token.start())
                statement = []
            elif value == ";":
                if statement:
                    directive = statement[0].group()
                    if directive == "include":
                        if len(statement) != 2:
                            raise ValueError("invalid include")
                        name = statement[1].group().strip("\"'")
                        if "$" in name or "\\" in name:
                            raise ValueError("dynamic include")
                        original = Path(name) if Path(name).is_absolute() else source / name
                        matches = sorted(Path(p) for p in glob.glob(str(original)))
                        if not matches and not glob.has_magic(name):
                            raise ValueError("missing include")
                        includes = []
                        for match in matches:
                            mapped = copy_config(match)
                            includes.append(f'include "{mapped}";')
                        edits.append((statement[0].start(), token.end(), "\n".join(includes)))
                    elif directive in {
                        "pid",
                        "error_log",
                        "access_log",
                        "client_body_temp_path",
                        "proxy_temp_path",
                        "fastcgi_temp_path",
                        "uwsgi_temp_path",
                        "scgi_temp_path",
                    }:
                        if len(statement) >= 2 and statement[1].group() not in {"off", "stderr"}:
                            location = (
                                destination
                                / "logs"
                                / (
                                    directive
                                    + "-"
                                    + hashlib.sha256(str(target).encode()).hexdigest()[:12]
                                )
                            )
                            edits.append(
                                (statement[1].start(), statement[1].end(), f'"{location}"')
                            )
                statement = []
            else:
                statement.append(token)
        if main:
            if len(http_closes) != 1:
                raise ValueError("expected one http block")
            if not candidate_included:
                edits.append(
                    (
                        http_closes[0],
                        http_closes[0],
                        f'\ninclude "{destination / "field-candidate.conf"}";\n',
                    )
                )
        for start, end, replacement in sorted(edits, reverse=True):
            text = text[:start] + replacement + text[end:]
        return text

    def copy_config(path: Path) -> Path:
        nonlocal candidate_included
        # Replace the existing field vhost at its current include position.
        replacing = (
            path.parent.resolve() / path.name
            == (source / "conf.d").resolve() / "field.drbee.me.conf"
        )
        path = path.resolve()
        if path in active:
            raise ValueError("include cycle")
        if path in copied:
            return copied[path]
        active.add(path)
        target = map_path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        if replacing:
            candidate_included = True
        updated = rewrite(
            path,
            candidate_text if replacing else path.read_text(),
            target,
            path == source / "nginx.conf",
        )
        target.write_text(updated)
        copied[path] = target
        active.remove(path)
        return target

    # Rewrite the effective included graph in the full snapshot.
    config = copy_config(source / "nginx.conf")
    candidate_target = destination / "field-candidate.conf"
    candidate_target.write_text(rewrite(candidate, candidate_text, candidate_target))
    help_result = subprocess.run([nginx, "-h"], capture_output=True, text=True)
    if help_result.returncode:
        raise ValueError("nginx help failed")
    options = [nginx, "-t"]
    if re.search(r"(?:^|\s)-e\s", help_result.stdout + help_result.stderr):
        options += ["-e", str(destination / "logs/bootstrap-error.log")]
    result = subprocess.run([*options, "-c", str(config)], capture_output=True)
    if result.returncode:
        raise ValueError("scratch syntax check failed")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=Path("/etc/nginx"))
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--scratch", type=Path, required=True)
    parser.add_argument("--nginx", default="nginx")
    args = parser.parse_args()
    try:
        scratch(args.source, args.candidate, args.scratch, args.nginx)
        print("PASS")
        return 0
    except (OSError, ValueError, subprocess.SubprocessError):
        print("FAIL")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
