# Agent 3.0 MCP Server (scaffold)

This folder contains the first MCP server skeleton for YouTube Agent 3.0.

It currently exposes only an informational tool. It does **not** connect to YouTube or external providers and cannot upload, publish, spend money or schedule work.

## Requirements

- Python 3.11+
- A virtual environment

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
python server.py
```

On Windows PowerShell activate with `.venv\\Scripts\\Activate.ps1`.

## Next implementation steps

1. Add typed domain models for Channel, Project, Job, Source, Claim, Asset and Approval.
2. Add a persistent store and audit log.
3. Add the policy engine before registering write-capable tools.
4. Add YouTube OAuth and read-only tools first.
5. Add upload as private/unlisted only, then explicit publish approval.

For hosted ChatGPT use, deploy a secured MCP endpoint with authentication and follow the current client requirements. Do not expose a local development server publicly.
