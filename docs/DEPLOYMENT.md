# Deploying the private MeetingMind beta

MeetingMind runs React 19 and Vite in the browser and serves a FastAPI API under `/api/v1`. A single Python process runs the persisted SQLite job queue and the recording worker. The upload returns a job ID, and the browser polls it for progress. FFmpeg and FFprobe prepare the audio. Faster-Whisper, optional Urdu fine-tuned ASR, multilingual MiniLM/FAISS, local Urdu–English translation, and ReportLab continue to run on the backend. The recording files, reports, model cache and SQLite database belong on a persistent private volume.

## Deployment layout

Use the supplied Docker image on an always-on Linux machine and mount persistent storage at `/data`. Keep exactly one server process and one replica per volume. Use HTTPS at the reverse proxy. The image also serves the built frontend, so a single HTTPS origin supports uploads, audio range requests, reports and SPA navigation. The provided Compose file uses Caddy for TLS. With a platform that already terminates HTTPS, deploy the Docker image directly and mount its persistent disk.

Vercel serves the static frontend from the `frontend` root. For direct browser-to-backend access, use two hostnames on the same registrable domain and set `VITE_API_ORIGIN` to the backend origin. The existing submitted deployment instead uses same-origin Vercel project rewrites for `/access` and `/api/v1/*`. With that layout, set `VITE_API_ORIGIN` and `MM_FRONTEND_ORIGIN` to the Vercel production origin, set `MM_PUBLIC_ORIGIN` to the durable backend HTTPS origin, and publish both rewrites to that host after its readiness probe passes. Test a real authorized upload on the resulting path. Vercel Functions are outside the recording path. [Vercel Function limits](https://vercel.com/docs/functions/limitations)

This beta is one private owner workspace. Public routes serve only the app shell, health status, and the sign-in challenge. The API, audio, exports and upload require an authenticated session. At `/access`, enter username `meetingmind` and the configured workspace password. The backend issues an expiring Secure, HttpOnly cookie. Rotating the password invalidates sessions. Keep the password private and use a new empty production volume. Individual accounts, workspace isolation and migration of existing private records require a separate decision.

### Server settings

| Variable | Value |
| --- | --- |
| `MM_APP_ENV` | `production` on the server. Docker sets it. |
| `MM_WORKSPACE_PASSWORD` | Generate a random ASCII password of at least 32 characters, for example with `python -c "import secrets; print(secrets.token_urlsafe(32))"` in your own terminal. Store it in the hosting secret manager or the ignored `.env.production` on your host. |
| `MM_PUBLIC_ORIGIN` | Actual backend HTTPS origin, without a path. |
| `MM_FRONTEND_ORIGIN` | Actual Vercel custom HTTPS origin when split. Leave empty for the backend-served frontend. |
| `MM_BACKEND_HOST` | DNS hostname used by the included Caddy/Compose configuration. |
| `MM_ALLOWED_HOSTS` | Optional comma-separated exact backend hostnames for the platform ingress or health probes. |
| `MM_STORAGE`, `MM_MODEL_DIR`, `HF_HOME` | Docker defaults are `/data`, `/data/models`, `/data/huggingface`. Mount `/data` persistently. For a bind mount give UID 10001 write access. |
| `PORT`, `MM_CPU_THREADS`, `MM_MAX_UPLOAD_MB` | Server port (Docker default 8000), CPU allocation, and upload cap (default 250 MiB). Set the proxy's upload cap and timeout to accommodate legitimate requests. |
| `VITE_API_ORIGIN` | Vercel build setting only. This URL is public. The image uses its own origin. |

Use `GET /api/v1/ready` or `/health` with an allowed Host. The probe returns 503 if SQLite cannot be queried or the enabled worker is unavailable. The signed-in `/api/v1/services` endpoint reports dependency presence and provider configuration independently of inference. Back up the complete volume with the service stopped or use a SQLite-aware backup with coordinated copies of its recording directories. Test restoration on a separate volume. Keep the existing local `scripts/start.ps1` workflow and configuration.

In the current workstation cache, Whisper Base occupies about 141 MiB, the Urdu-tuned Small model 240 MiB, MiniLM 476 MiB, and QuickMT 199 MiB. The optional Qwen 1.5B and Llama 3B four-bit files occupy about 1,066 and 1,926 MiB respectively. These are disk measurements. Prefetch the app's public models under the persistent volume with `python -m scripts.download_models --whisper base --urdu --search --english`, or add `--assistant` for FLAN-T5. Preserve a backup of the validated model cache for repeatable deploys. For a separate GGUF runner, use a validated model file and record its source revision and checksum. The repository and container source exclude cached weights.

### AI integrations and credentials

| Service | Server variables and setup |
| --- | --- |
| OpenAI | Create a key in [OpenAI Platform](https://platform.openai.com/api-keys). Set `OPENAI_API_KEY` and optionally `MM_OPENAI_MODEL`. |
| Groq | Create a key in [GroqCloud Console](https://console.groq.com/keys). Set `GROQ_API_KEY` and optionally `MM_GROQ_MODEL`. |
| Gemini | Create a key in [Google AI Studio](https://aistudio.google.com/apikey). Set `GEMINI_API_KEY` and optionally `MM_GEMINI_MODEL`. |
| Local OpenAI-compatible runtime | Set `MM_LOCAL_LLM_URL` and `MM_LOCAL_LLM_MODEL`. Set `MM_LOCAL_LLM_API_KEY` when the runner requires one. Run the model server on loopback from the backend's network namespace, for example as an explicitly configured sidecar sharing that namespace. Keep the runner port private. |
| Ollama | Install the model locally and set `MM_OLLAMA_URL` and optionally `MM_OLLAMA_MODEL`. Start the local daemon with `OLLAMA_NO_CLOUD=1`. The locally installed models require no key. The application checks metadata to block remote Ollama aliases. |
| Hugging Face model downloads | The public assets used by the current ASR, translation and search pipeline require no key. If you deliberately select gated assets, obtain authorization and set server-side `HF_TOKEN`. Downloads retrieve weights. ASR and embedding inference run locally. [Hugging Face access tokens](https://huggingface.co/docs/hub/security-tokens) |

Set keys as backend service secrets and restart the backend. Keep them out of Vercel build variables, the Git repository, container build arguments and chat. Test model discovery with **Test connection and list models** in the app. Before trying real hosted inference, approve any billing and use synthetic text. Each external generation requires its own consent in the UI. The external APIs receive transcript text or excerpts when authorized. Recording upload and speech recognition stay on the designated backend.

## Hosting fit and costs

For the existing 40-minute workflow, use a persistent CPU backend with roughly the tested workstation's resources, preferably 8 GB RAM for local 3B generation plus OS headroom. Local 3B tests measured about 2.5–2.7 GiB for the generation runner alone. Size the disk for the models, original recordings, WAV intermediates, database and backups. Background transcription depends on the machine staying awake. Capacity and production throughput remain to be measured on the selected host.

- **Existing host or VPS:** The Docker/Caddy layout is the closest fit. An existing user-approved host avoids a new compute subscription. Internet ingress, DNS, TLS, disk space and backups still need configuration. Hosted generation can be enabled separately.
- **Render:** Free compute is 512 MB, idles, and has ephemeral storage. A durable Render option needs a paid compute plan and persistent disk, sized for model memory. [Render free limits](https://render.com/docs/free) · [Render pricing](https://render.com/pricing)
- **Railway:** Free compute is 0.5 GB RAM and the included volume is 0.5 GB. The trial has 1 GB RAM. Neither is a realistic fit for these recordings and local models. A larger deployment uses metered resources in addition to the applicable plan fee. [Railway plans and costs](https://docs.railway.com/pricing/plans)
- **Hugging Face Spaces:** CPU Basic lists 16 GB RAM and 2 vCPUs with ephemeral disk. Its current compute Space creation rules require a paid plan. Persistent private storage remains a separate requirement. [Spaces hardware and visibility](https://huggingface.co/docs/hub/spaces-overview)
- **Vercel:** Use its static deployment for the UI. Verify Hobby eligibility for the intended use and review limits before selecting a plan. [Vercel Hobby](https://vercel.com/docs/plans/hobby)

## Deploy and maintain

1. On a suitable authorized host, configure DNS and firewall access for HTTPS. Store server settings in its secret manager or copy the needed variable names from `.env.example` to ignored `.env.production`. Keep the initial volume empty.
2. For an existing Linux host, run `docker compose --env-file .env.production up -d --build` from a checked-out release. On a managed platform, use the root Dockerfile, a persistent mount and a single replica.
3. For Vercel, [sign in](https://vercel.com/login), import the private GitHub repository, grant repository access, set Root Directory to `frontend`, use the Vite settings and set `VITE_API_ORIGIN` for production. Assign the same-site domain before inviting use.
4. After deployment, verify unauthenticated requests to recordings, uploads, media and reports receive 401. Sign in and run the dashboard, upload, speech recognition, language, report, assistant, quiz, PDF, playback and persistence checks on non-sensitive test audio. Keep an actual deployed long-audio test separate from local benchmarks.
5. Develop locally, run `python scripts/audit_release.py`, backend pytest, and frontend tests/build. Stage only intended files. Run `python scripts/audit_release.py --staged` before committing. Push to GitHub. GitHub Actions checks the repository. Vercel and a managed backend can deploy from the connected production branch. On your own host, update the checked-out release and run the Compose command again.
6. Roll back Vercel to the previous production deployment or check out the last known Docker release on the backend. Preserve the data volume. Review SQLite migrations and restore a verified backup if compatibility requires it.

If GitHub CLI authorization is still pending, complete `gh auth login --hostname github.com --web --git-protocol https` and then `gh auth setup-git`. Confirm the intended account and check whether `meetingmind-ai` already exists before creating it. For a new repository, run `gh repo create meetingmind-ai --private --source . --remote origin --push`. Push the beta tag only after the final checks. Never use a force push for this setup. [GitHub CLI authorization and repository setup](https://docs.github.com/en/github-cli/github-cli/quickstart)

## Free Windows test preview

The submitted beta at `https://meetingmind-ai-tau.vercel.app` can temporarily use this preview backend. When restarting the preview with a new URL, pass both `-FrontendOrigin https://meetingmind-ai-tau.vercel.app` and `-VercelCli <path-to-vercel.cmd>` to `start-preview.ps1`. For an already running backend, run the following from the linked project. It checks public readiness, workspace protection, and staging before publishing the two existing rewrites. A preview tunnel still goes offline when the laptop or launcher stops.

```powershell
powershell -ExecutionPolicy Bypass -File scripts/publish-backend-routes.ps1 -BackendOrigin https://backend.example.com -VercelCli path/to/vercel.cmd
```

Build the frontend with a same-origin API and run `powershell -ExecutionPolicy Bypass -File scripts/start-preview.ps1 -Cloudflared path/to/cloudflared.exe` from the workspace. You can also pass `-SshKnownHosts path/to/known-hosts` in place of Cloudflared to use localhost.run. That file must contain its published ED25519 host key. Capture the key with SSH keyscan and compare the result against the provider's current fingerprint before trusting it. [localhost.run host-key verification](https://localhost.run/docs/security)

The script uses a separate database in `.tooling/preview-deployment`, disables hosted AI, keeps the development app intact, and prints the sign-in URL and password-file location. Add `-LocalModelUrl`, `-LocalModelName`, and `-LocalModelKeyFile` to use an existing loopback runner. Keep the terminal and Windows host running. The URL may rotate and the free service can throttle uploads. The tunnel provider terminates HTTPS, so use public test recordings. Cloudflare lists 100 MB for Free proxy uploads. The local application retains its configured upload limit. [Cloudflare Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/) · [Cloudflare upload limits](https://developers.cloudflare.com/support/troubleshooting/http-status-codes/4xx-client-error/error-413/) · [localhost.run free tier](https://localhost.run/docs/free-tier)
