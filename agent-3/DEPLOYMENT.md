# Local Deployment and Operations Guide

**Status:** single-operator local prototype guidance. This is not a production or multi-user deployment recipe.

## 1. Scope and prerequisites

Agent 3.0 currently runs as a local MCP server with SQLite state. It includes Google OAuth connection and a guarded YouTube private/unlisted upload workflow with exact-scope human approval and resumable transfer. Scheduling and public publishing are not implemented. Production authentication and distributed workers are not implemented. PostgreSQL job storage and row-level security are implemented for the jobs table only; other tenant-scoped stores remain SQLite-backed, and the configured tenant is not an authenticated user identity. The upload workflow has passed a single live private-upload smoke test; full non-production failure/recovery validation remains outstanding (see [upload validation](YOUTUBE_UPLOAD_VALIDATION.md)).

Required:
- Python 3.11 or newer.
- A supported MCP client.
- Local FFmpeg and FFprobe for media rendering and QA.

Optional local tools:
- Ollama with a model already installed for script drafting.
- ComfyUI Desktop on loopback for local still-image generation.
- The operating system's offline speech engine or eSpeak NG.
- whisper.cpp and an already-installed local Whisper model for transcription.

Install only the providers needed for the steps you intend to run. Review each model and tool's licence independently.

## 2. Install

From a clean checkout:

```bash
cd agent-3/mcp-server
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
python -m compileall -q youtube_agent server.py
pytest -q
```

On Windows PowerShell, create the environment with `py -3.11 -m venv .venv` and activate it with `.\.venv\Scripts\Activate.ps1`.

## 3. Database configuration

The server uses `./data/agent3.sqlite3` by default. SQLite is the supported local default. An optional PostgreSQL backend exists for the job store only; claims, experiments and audit/approval remain SQLite-backed. Override the path with `YOUTUBE_AGENT_DB` before starting the server:

macOS/Linux:

```bash
export YOUTUBE_AGENT_DB="$HOME/.local/share/youtube-agent-3/agent3.sqlite3"
python server.py
```

Windows PowerShell:

```powershell
$env:YOUTUBE_AGENT_DB = "$env:LOCALAPPDATA\YouTubeAgent3\agent3.sqlite3"
python server.py
```

A non-secret example is provided in `.env.example`. The current server does not automatically load dotenv files; copy the setting into your shell or MCP client environment. Ensure the database parent directory exists and is writable by the operator account. `YOUTUBE_AGENT_TENANT_ID` optionally sets a static tenant scope (default `default`); it is configuration, not authenticated caller identity.

### Optional PostgreSQL job store

Install the optional driver extra:

```bash
python -m pip install -e ".[dev,postgres]"
```

Provision a PostgreSQL database separately, then configure `YOUTUBE_AGENT_JOB_STORE=postgres` and `YOUTUBE_AGENT_DATABASE_URL` in the MCP server process environment. The database URL is a secret; do not commit it or place it in issue reports. Apply `agent-3/mcp-server/migrations/0001_jobs.sql` using a migration-capable database role before starting the server. The application does not automatically migrate PostgreSQL. The PostgreSQL implementation and row-level security cover the `jobs` table only; this does not convert the other SQLite stores or make tenant IDs authenticated identities. Use a dedicated least-privilege runtime role after provisioning and migration. PostgreSQL provisioning, backup, monitoring and operations are outside this local guide.

## 4. Local provider boundaries

- Ollama is configured by the adapter for `127.0.0.1:11434`; do not expose it to an untrusted network.
- ComfyUI is configured for local loopback access; do not bind its API to a public interface.
- Keep local model downloads and provider setup manual. Agent 3.0 does not download models automatically.
- Do not enable ComfyUI cloud features, Partner Nodes or any paid provider for this zero-spend workflow.
- Treat model output and imported media as untrusted. Review scripts, images, subtitles, licences and source evidence.

## 5. Filesystem and host hardening

- Run under a dedicated, non-administrator operating-system account where practical.
- Keep the repository, project directories and database writable only by the operator.
- Do not run the MCP server from a directory containing unrelated sensitive files.
- Keep project media and generated outputs in dedicated project roots; avoid broad shared directories.
- Use patched Python, FFmpeg, FFprobe, ComfyUI, Ollama and OS packages.
- Do not expose the MCP server or local provider ports to the public internet.
- Back up project files and SQLite state only to storage controlled by the operator; protect backups with OS or storage encryption.
- Keep credentials and private media out of source control, issue reports, logs and demo assets.

## 6. MCP client setup

Configure the MCP client to launch the virtual environment's Python interpreter with `server.py` as the script, using `agent-3/mcp-server` as the working directory. Pass `YOUTUBE_AGENT_DB` through the client's environment configuration if using a non-default path.

The exact configuration format depends on the MCP client. Do not copy a configuration example from another client without checking its current documentation. Start with read-only status and diagnostics tools before invoking any local generation or filesystem-writing tools.

## 7. Operational checks

After installation:

```bash
youtube-agent3 status
youtube-agent3 doctor
pytest -q
```

The diagnostics command is read-only and does not create, migrate, repair or delete the database. A missing database is reported as a problem rather than silently created by diagnostics. The server itself initialises its local stores when started. The local worker prints one JSON status line per handled job attempt, including `audit_recorded`; check this field when reviewing operational output. Worker audit events intentionally omit job payloads and generated content. If an audit write fails, the job result remains persisted and the worker reports `audit_recorded: false` so the missing audit entry is visible.

Before a production render, inspect the project manifest and asset paths, run technical asset/video QA, review captions and factual claims, record human visual and rights decisions, and check the approval-readiness report. Technical checks do not establish factual accuracy, creative quality or legal rights.

## 8. Updates and rollback

1. Stop the MCP server and any local worker process.
2. Back up the database and project directories if required.
3. Update the source checkout to a reviewed commit or release.
4. Recreate or update the virtual environment and install dependencies.
5. Run compile and test commands before restarting.
6. Run read-only diagnostics against the intended database.
7. If a migration or schema change is ever introduced, follow its specific migration and rollback instructions; do not assume that restoring only the Python code is sufficient.

Avoid running unreviewed code against valuable project data. Keep a known-good source revision and a tested backup.

## 9. Local worker supervision

The worker can be run manually with \`youtube-agent3 worker\`, or supervised by the current user's operating-system session. These installers do not run as root or administrator, do not expose a network service, and do not grant publishing permissions. The worker uses the same local SQLite database as the MCP server; configure \`YOUTUBE_AGENT_DB\` in the MCP client to the exact database path supplied to the installer.

### Windows 10/11 (Task Scheduler)

Install the project into the local virtual environment first. From the repository's \`agent-3\` directory, run PowerShell:

\`\`\`powershell
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\install-worker-task.ps1
\`\`\`

The installer validates the virtual-environment interpreter, registers a limited-privilege task for the current interactive user, and starts it. It defaults to:
- Python: \`scripts\\..\\mcp-server\\.venv\\Scripts\\python.exe\`
- Database: \`%LOCALAPPDATA%\\YouTubeAgent3\\agent3.sqlite3\`
- Logs: \`%LOCALAPPDATA%\\YouTubeAgent3\\logs\`

Override paths when needed:

\`\`\`powershell
.\scripts\install-worker-task.ps1 -PythonPath "C:\\path with spaces\\python.exe" -DatabasePath "C:\\Users\\you\\AppData\\Local\\YouTubeAgent3\\agent3.sqlite3"
\`\`\`

The supervisor invokes the worker in one-shot mode and polls between idle runs. Unexpected non-zero exits use a 2-to-60-second restart backoff. Daily stdout/stderr logs are capped at approximately 10 MiB each (5 MiB active plus one rollover), and worker log files older than 30 days are pruned while the supervisor runs. Console summaries contain job IDs and status only; generated scripts and media paths are not printed. Check task state with \`Get-ScheduledTask -TaskName YouTubeAgent3Worker\`. Remove the task with \`.\scripts\\uninstall-worker-task.ps1\`; this leaves database, project and log files untouched. The task starts at user logon and is not configured to run as a background service before interactive logon.

### Linux (systemd user service)

From the repository's \`agent-3\` directory, install the local virtual environment and run:

\`\`\`bash
bash scripts/install-worker-user-service.sh
\`\`\`

Optional path overrides:

\`\`\`bash
bash scripts/install-worker-user-service.sh --python "$PWD/mcp-server/.venv/bin/python" --database "$HOME/.local/share/youtube-agent-3/agent3.sqlite3" --project-dir "$PWD/mcp-server"
\`\`\`

The installer creates a user-level unit, enables it at login and starts it immediately. It runs as the current user, uses a restrictive umask, and restarts the worker after exits. Inspect it with:

\`\`\`bash
systemctl --user status youtube-agent-worker.service
journalctl --user -u youtube-agent-worker.service -f
\`\`\`

Remove the service with \`bash scripts/uninstall-worker-user-service.sh\`; database and project files are left untouched. The service follows the user systemd session. Enabling lingering is an optional host-level decision and is deliberately not changed by the installer.

### Operational boundaries

These are local session supervisors, not production process orchestration. They do not validate model/provider readiness, repair SQLite corruption, perform backups, or prove that a previous handler stopped before an operator performs orphan recovery. CI checks the Linux shell scripts' syntax and help path; actual Task Scheduler registration on Windows and activation under a live systemd user manager still need host-level smoke testing. Keep the database and project directories backed up, review \`audit_recorded\` in worker output, and inspect queue diagnostics after an unexpected restart. Public upload, scheduling and publication remain outside the worker's handler allow-list.

## 10. Not production deployment

This guide does not supply network ingress, TLS termination, authenticated user identity or tenant authorisation, production secret management, PostgreSQL provisioning/operations, distributed queues, monitoring, high availability or disaster recovery. Limited tenant scoping exists in local stores, and PostgreSQL row-level security exists for jobs only; neither is a substitute for trusted caller identity or a complete multi-tenant security boundary. Do not expose this prototype as a shared hosted service. See the [security threat model](SECURITY_THREAT_MODEL.md), [data retention and deletion policy](DATA_RETENTION_AND_DELETION.md), and [roadmap](ROADMAP.md) for outstanding work.