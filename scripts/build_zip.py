"""Build dist/rag_assistant_submission.zip from an explicit list of project files.

The build stops if any file to be packaged looks like it contains an API key."""
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOP_LEVEL = ["app.py", "README.md", "requirements.txt", "requirements-dev.txt",
             "banned_words.txt", ".gitignore", ".env.example"]
FOLDERS = {"assistant": {".py"}, "scripts": {".py"}, "tests": {".py"},
           "ui": {".py"}, "ui/assets": {".css", ".js"},
           "sample_docs": {".pdf", ".docx", ".md", ".txt", ".csv"}}

_KEY_SHAPES = re.compile(
    rb"AIza[0-9A-Za-z_-]{30,}|AQ\.[0-9A-Za-z_-]{30,}|hf_[A-Za-z0-9]{30,}|sk-[A-Za-z0-9_-]{30,}")
# A filled-in setting, as in .env or .env.example.
_FILLED_SETTING = re.compile(rb"(?m)^[ \t]*(?:export[ \t]+)?(?:GEMINI|GOOGLE)_API_KEY[ \t]*=[ \t]*[^\s#]")


def find_secrets(files, env_file=ROOT / ".env"):
    """Files that hold a key-shaped value, a filled-in key setting or a value
    from the local .env. Only file names are reported, never the values."""
    private = []
    if env_file.exists():
        for line in env_file.read_bytes().splitlines():
            name, _, value = line.partition(b"=")
            value = value.strip().strip(b"\"'")
            if name.strip().endswith((b"_KEY", b"_TOKEN", b"_SECRET")) and len(value) >= 8:
                private.append(value)
    found = []
    for path in files:
        data = path.read_bytes()
        if (_KEY_SHAPES.search(data) or any(v in data for v in private)
                or (path.name.startswith(".env") and _FILLED_SETTING.search(data))):
            found.append(path)
    return found


def main():
    files = [ROOT / name for name in TOP_LEVEL]
    for folder, suffixes in FOLDERS.items():
        files += sorted(p for p in (ROOT / folder).iterdir()
                        if p.is_file() and p.suffix in suffixes)
    leaks = find_secrets(files)
    if leaks:
        sys.exit("Build stopped: a possible API key is in " +
                 ", ".join(p.relative_to(ROOT).as_posix() for p in leaks) +
                 ". Remove it (keys belong only in .env), then build again.")
    target = ROOT / "dist" / "rag_assistant_submission.zip"
    target.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, "rag_assistant/" + path.relative_to(ROOT).as_posix())
    print(f"{target} ({len(files)} files)")


if __name__ == "__main__":
    main()
