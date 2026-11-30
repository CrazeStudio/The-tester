import os
import shutil
import stat
import uuid
import zipfile
from pathlib import Path, PurePosixPath

from flask import Flask, jsonify, render_template, request
from werkzeug.exceptions import RequestEntityTooLarge

BASE_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = Path(os.environ.get("EXTRACT_DIR", BASE_DIR / "extracted")).resolve()
MAX_UPLOAD_BYTES = 25 * 1024 * 1024
MAX_EXTRACTED_BYTES = 100 * 1024 * 1024
MAX_FILES = 2000
MAX_COMPRESSION_RATIO = 200

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


def safe_member_path(name: str) -> Path:
    # ZIP paths use forward slashes. Reject Windows separators and absolute paths too.
    if not name or "\\\\" in name or name.startswith(("/", "\\\\")):
        raise ValueError("Archive contains an unsafe file path.")

    path = PurePosixPath(name)
    if path.is_absolute() or any(part in ("..", "") for part in path.parts):
        raise ValueError("Archive contains an unsafe file path.")

    # Reject drive-letter paths such as C:/Windows/file.
    if path.parts and ":" in path.parts[0]:
        raise ValueError("Archive contains an unsafe file path.")

    return Path(*path.parts)


def extract_archive(zip_file, destination: Path):
    with zipfile.ZipFile(zip_file) as archive:
        entries = archive.infolist()
        if not entries:
            raise ValueError("The ZIP archive is empty.")
        if len(entries) > MAX_FILES:
            raise ValueError(f"Archive contains too many entries (maximum {MAX_FILES}).")

        total_size = 0
        seen = set()
        validated = []

        for info in entries:
            relative = safe_member_path(info.filename)
            key = relative.as_posix().casefold()
            if key in seen:
                raise ValueError("Archive contains duplicate file paths.")
            seen.add(key)

            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                raise ValueError("Symbolic links are not allowed in ZIP archives.")

            if info.flag_bits & 0x1:
                raise ValueError("Encrypted ZIP archives are not supported.")

            if info.file_size < 0 or info.compress_size < 0:
                raise ValueError("Archive contains invalid file metadata.")

            total_size += info.file_size
            if total_size > MAX_EXTRACTED_BYTES:
                raise ValueError("Extracted data exceeds the 100 MB limit.")

            if info.file_size and info.compress_size == 0:
                raise ValueError("Archive has an invalid compression ratio.")
            if info.compress_size and info.file_size / info.compress_size > MAX_COMPRESSION_RATIO:
                raise ValueError("Archive compression ratio is too high.")

            validated.append((info, relative))

        extracted_files = 0
        actual_total = 0

        for info, relative in validated:
            target = (destination / relative).resolve()
            if not target.is_relative_to(destination.resolve()):
                raise ValueError("Archive contains an unsafe file path.")

            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue

            target.parent.mkdir(parents=True, exist_ok=True)
            written = 0
            with archive.open(info, "r") as source, target.open("xb") as output:
                while True:
                    chunk = source.read(64 * 1024)
                    if not chunk:
                        break
                    written += len(chunk)
                    actual_total += len(chunk)
                    if written > info.file_size or actual_total > MAX_EXTRACTED_BYTES:
                        raise ValueError("Archive expanded beyond its declared size.")
                    output.write(chunk)

            if written != info.file_size:
                raise ValueError("A file in the ZIP archive is incomplete.")
            extracted_files += 1

        return extracted_files, actual_total


@app.get("/")
def index():
    return render_template("index.html")


@app.post("/api/upload")
def upload():
    uploaded = request.files.get("file")
    if uploaded is None or not uploaded.filename:
        return jsonify(error="Choose a ZIP file first."), 400

    if not uploaded.filename.lower().endswith(".zip"):
        return jsonify(error="Only .zip files are accepted."), 400

    upload_id = uuid.uuid4().hex
    destination = UPLOAD_DIR / upload_id
    destination.mkdir(mode=0o700)

    try:
        # Validate the archive before extraction; uploaded bytes are never executed.
        uploaded.stream.seek(0)
        if not zipfile.is_zipfile(uploaded.stream):
            raise ValueError("The uploaded file is not a valid ZIP archive.")
        uploaded.stream.seek(0)

        file_count, extracted_bytes = extract_archive(uploaded.stream, destination)
        return jsonify(
            success=True,
            message="ZIP extracted successfully. No files were executed or modified.",
            files_extracted=file_count,
            extracted_bytes=extracted_bytes,
        )
    except (zipfile.BadZipFile, RuntimeError, OSError, ValueError) as exc:
        shutil.rmtree(destination, ignore_errors=True)
        return jsonify(error=str(exc) or "Could not extract this ZIP archive."), 400


@app.errorhandler(RequestEntityTooLarge)
def too_large(_error):
    return jsonify(error="ZIP file exceeds the 25 MB upload limit."), 413


@app.get("/health")
def health():
    return jsonify(status="ok")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")))
