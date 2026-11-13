# AIFriends 🤖💬

> A full-stack, multimodal conversational AI platform powered by **Google Gemini**, featuring customizable AI personas, real-time SSE streaming, voice synthesis (TTS), speech recognition (ASR), in-chat photos and **LanceDB-powered RAG** memory. Every user brings their own Gemini API key.

[![Vue 3](https://img.shields.io/badge/Frontend-Vue%203%20%7C%20Vite-42b883?logo=vuedotjs&logoColor=white)](https://vuejs.org/)
[![Tailwind CSS](https://img.shields.io/badge/Styling-Tailwind%20v4%20%7C%20DaisyUI%205-06B6D4?logo=tailwindcss&logoColor=white)](https://tailwindcss.com/)
[![Django](https://img.shields.io/badge/Backend-Django%206%20%7C%20DRF-092E20?logo=django&logoColor=white)](https://www.djangoproject.com/)
[![SQLite](https://img.shields.io/badge/Database-SQLite%203%20(WAL)-003B57?logo=sqlite&logoColor=white)](https://www.sqlite.org/)
[![LangChain](https://img.shields.io/badge/AI-LangChain%20%7C%20LangGraph-1C3C3C?logo=langchain&logoColor=white)](https://www.langchain.com/)
[![LanceDB](https://img.shields.io/badge/Vector%20DB-LanceDB-blue)](https://lancedb.com/)
[![Docker](https://img.shields.io/badge/Deploy-Docker%20%7C%20Caddy-2496ED?logo=docker&logoColor=white)](https://www.docker.com/)

---

## ✨ Implemented Features

### 🔑 Bring Your Own Gemini Key
- **Per-user keys**: Each user adds their own Gemini API key on the Profile page; all AI features (chat, voice, photos, backgrounds) run on that key. The server holds no shared Gemini key.
- **Encrypted at rest**: Keys are encrypted with Fernet (`GEMINI_KEY_ENCRYPTION_KEY`) and never sent back to the browser.
- **Clear errors**: A missing, invalid or rate-limited key shows a banner that links straight to the key settings.

### 🎭 AI Characters & Creation
- **Customizable Personas**: Create and customize AI characters with custom avatars, profile descriptions, background prompts, greeting messages, and tags.
- **Character Lore (RAG)**: Long background stories are chunked, embedded and indexed in LanceDB, so characters can look up their own lore mid-conversation.
- **Visual Image Preview**: AI-assisted character image generation and preview based on visual appearance prompts.
- **Voice Presets**: 30 Gemini voices grouped by gender, with English and Chinese descriptions, plus speaking style, pace and accent.

### 💬 Interactive Chat & Agent System (LangGraph + Gemini)
- **Real-Time SSE Streaming**: Low-latency token streaming using Server-Sent Events (`FriendChatView`) for an interactive typewriter chat experience.
- **LangGraph Agentic Tools**:
  - `query_character_lore`: Retrieves character background knowledge via LanceDB vector similarity search.
  - `generate_selfie`: Generates a photo in the background while the reply streams; the chat shows a placeholder until it arrives.
  - `get_current_time`: Dynamic local date and time awareness.
- **Contextual Memory**: Automatic long-term memory updates based on ongoing user conversations.

### 🎙️ Multimodal Audio (Gemini Powered)
- **Speech-to-Text (ASR)**: Voice recording transcription powered by Gemini multimodal audio with contextual vocabulary biasing to accurately recognize character names and proper nouns.
- **Text-to-Speech (TTS)**: Streaming voice synthesis via Gemini TTS with emotional tags (`[whispers]`, `[laughs]`, `[sighs]`, etc.) and director notes (pace, accent, style). A stalled stream gives up after 10 s instead of hanging.

### 🎨 Frontend & User Experience
- **Modern UI**: Built with **Vue 3 (`<script setup>`), Tailwind CSS v4, and DaisyUI 5**, with Lucide icons.
- **Themes**: Eight DaisyUI themes (light, fantasy, garden, nord, forest, sunset, dim, dracula) sharing one set of shapes.
- **Page Backgrounds**: Four painted presets, your own upload, or an AI-generated picture (Fast or HD), under an adjustable veil (0–90%) that keeps text readable. Saved per account; guests keep theirs in the browser.
- **Photo Cropping**: Built-in avatar crop tool powered by Croppie.
- **Markdown Rendering**: Markdown formatting with Marked, sanitized with DOMPurify.

### 🔒 Security & User Management
- **Authentication**: JWT authentication (`SimpleJWT`); each refresh token works once, and logout blacklists it.
- **User Profile**: Profile editing, avatar upload, password change and account deletion.
- **Registration Switch**: New sign-ups can be turned off with `ALLOW_REGISTRATION`.
- **Rate Limiting**: Throttling per user/IP (Anon: 20/min, User: 60/min, Login: 5/min, Gemini key changes: 10/min, background generation: 10/min).
- **Upload Checks**: Uploaded images are decoded, resized and re-encoded server-side, which also strips EXIF metadata such as GPS location; files that can't be opened are refused.
- **Storage**: Pluggable storage support for local disk or Google Cloud Storage (GCS).

---

## 🛠️ Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **Frontend** | Vue 3, Vite 8, Pinia, Vue Router, Tailwind CSS v4, DaisyUI 5, Lucide, Croppie, Marked, DOMPurify |
| **Backend** | Python 3.14 / Django 6, Django REST Framework, SimpleJWT, Gunicorn, Google Cloud Storage (GCS) |
| **Database** | **SQLite 3 (WAL Mode)**, LanceDB (Vector Database) |
| **AI & RAG** | Google Gemini (`google-genai`, `langchain-google-genai`), LangChain, LangGraph |
| **Testing** | Django test runner (backend), Vitest + Vue Test Utils + jsdom (frontend) |
| **DevOps & Infra** | Docker Multi-Stage Build, Docker Compose, Caddy (TLS + Zstandard/Gzip compression), Google Cloud Platform (GCP) |

### Gemini models

| Use | Model |
| :--- | :--- |
| Chat, agent tools, memory | `gemini-3.6-flash` |
| Voice input (ASR) | `gemini-3.5-flash-lite` |
| Voice replies (TTS) | `gemini-3.8-flash-lite-tts` |
| Photos, previews, Fast backgrounds | `gemini-3.1-flash-lite-image` |
| HD backgrounds | `gemini-nano-banana-2.1` |
| Lore embeddings | `gemini-embedding-2` |

---

## 🚀 Getting Started

### Prerequisites
- **Node.js**: `^20.19.0` or `>= 22.12.0`
- **Python**: `>= 3.12` (production runs 3.14)
- **Database**: SQLite 3 (Built-in, WAL mode), LanceDB
- **A Google Gemini API key** for your own account, entered in the app after signing up

---

### 1. Backend Setup

```bash
# Navigate to backend directory
cd backend

# Create and activate virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install Python dependencies
pip install -r requirements.txt

# Configure environment variables
cp .env.example .env
# Required: SECRET_KEY and GEMINI_KEY_ENCRYPTION_KEY (.env.example shows how to generate both)
# Set ALLOW_REGISTRATION=True to be able to sign up

# Run database migrations
python manage.py migrate

# Start Django development server
python manage.py runserver 8000
```

---

### 2. Frontend Setup

```bash
# Navigate to frontend directory
cd frontend

# Install dependencies
npm install

# Start Vite development server (proxies /media to backend)
npm run dev
```

Visit `http://localhost:5173`, sign up, then add your Gemini API key on the Profile page.

---

## 🧪 Testing

```bash
# Backend (Django)
cd backend && python -m tests.run_all

# Frontend (Vitest)
cd frontend && npm test
```

### GitHub Actions CI/CD

`.github/workflows/ci-cd.yml` runs frontend tests and a production build, plus backend migrations and tests, on pushes and pull requests. The backend job uses a fresh local SQLite database, local storage and mocked Gemini calls; it does not need a real API key.

Production deployment is disabled until configured. Once enabled, a push to `main` deploys only after both CI jobs pass, using the existing `deploy.sh` checks and backup process. To enable it:

1. Configure a Google Cloud Workload Identity Federation provider restricted to this repository and `main`, and a deployment service account with Artifact Registry write access and Compute Engine permissions to read and update metadata on the production VM and read zonal operations. Restrict VM metadata permissions to the production instance with an IAM condition. Metadata access can modify other VM metadata as well as SSH keys. Allow the GitHub identity to impersonate that account. The VM must be reachable from GitHub-hosted runners and its existing registry access, credentials file and Docker Compose installation must work. See [Google's authentication action](https://github.com/google-github-actions/auth#workload-identity-federation-through-a-service-account).
2. Create a GitHub Actions environment named `production`. Add repository variables `GCP_WORKLOAD_IDENTITY_PROVIDER` (full provider resource name) and `GCP_DEPLOY_SERVICE_ACCOUNT` (service-account email).
3. Add environment secrets `PRODUCTION_ENV` (the complete production `backend/.env`, including the existing VM and project settings) and `SSH_KNOWN_HOSTS` (the VM's verified SSH host key in known_hosts format, for the public IP and configured port). Verify the host fingerprint through a trusted channel; do not blindly trust `ssh-keyscan` output. Never commit these values.
4. Set the repository variable `ENABLE_PRODUCTION_DEPLOY` to `true` only when the configuration is ready. A new push to `main` will then run CI and deploy. Use GitHub environment protection rules if a deployment review is desired.

The workflow adds an expiring SSH key to the VM metadata and removes it after deployment. It preserves other metadata and uses the metadata fingerprint to prevent overwriting concurrent changes. The existing deploy script copies `PRODUCTION_ENV` and the repository's Caddy and Compose configuration to the VM. Keep the secret synchronized when production settings change. Its pre-deployment backup warns but does not stop deployment if backup fails; review the deployment logs and backup policy. The workflow has not configured cloud permissions or secrets by itself.

### Staging

`./staging/start.sh` builds the same image as production and runs it at `http://localhost:8080` with its own data (`--reset` starts from an empty database; `./staging/stop.sh` stops it). `staging/CHECKLIST.md` lists what to check by hand before a release.

---

## 🐳 Production Deployment

The project includes an automated deployment pipeline for Google Cloud Platform (GCP) using **Docker**, **Docker Compose**, and **Caddy**.

```bash
# One-click deployment script
./deploy.sh
```

- **Multi-stage Dockerfile**: Compiles the Vue 3 frontend and bundles static assets into a minimal `python:3.14-slim` container.
- **Pre-flight checks**: Refuses to deploy with `DEBUG=True`, runs `manage.py check --deploy`, and makes sure no `.env`, credentials or database files ended up in the image.
- **Database safety**: Backs up the database before each deploy; migrations run when the container starts. A daily backup goes to a private GCS bucket (see [docs/BACKUP.md](docs/BACKUP.md)).
- **Gunicorn**: One worker with eight threads, sized for a small (1 GB) VM.
- **Caddy Reverse Proxy**: Cloudflare Origin TLS termination, static asset compression (`encode gzip zstd`), and reverse proxying to Gunicorn.
- **Docker Compose**: Container orchestration with log rotation and local loopback (`127.0.0.1:8000`) port binding.
- **Verification**: After the restart, the script checks that the server runs exactly the image it just pushed.
