# The Tester

A minimal web app that accepts a ZIP archive, safely extracts its contents on the server, and reports the result. It does not execute, install, inspect, or modify extracted files.

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
python app.py
```

Open `http://localhost:5000`.

## Deploy on Render

Create a new **Blueprint** from this repository and let Render read `render.yaml`. The persistent disk stores extracted archives between restarts. Without persistent storage, extracted files may be lost when an instance restarts.

## Limits and safeguards

- The app sets no limits on upload size, extracted size, or number of entries. Only the host's own resources (disk, memory, request timeouts) apply.
- Rejects path traversal, symbolic links, encrypted archives, duplicate paths, and files that expand beyond their declared size.
- Extracted files are stored under a generated, private server-side directory and are not exposed as public downloads.
- Uploaded content is never executed.

## Endpoints

- `GET /` — upload page
- `POST /api/upload` — upload and extract one ZIP
- `GET /health` — health check
