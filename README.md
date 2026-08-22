# AIFriends 🤖💬

> A full-stack, multimodal conversational AI platform powered by **Google Gemini**, featuring customizable AI personas, real-time SSE streaming, voice synthesis (TTS), speech recognition (ASR), and **LanceDB-powered RAG** memory.

[![Vue 3](https://img.shields.io/badge/Frontend-Vue%203%20%7C%20Vite-42b883?logo=vuedotjs&logoColor=white)](https://vuejs.org/)
[![Tailwind CSS](https://img.shields.io/badge/Styling-Tailwind%20v4%20%7C%20DaisyUI%205-06B6D4?logo=tailwindcss&logoColor=white)](https://tailwindcss.com/)
[![Django](https://img.shields.io/badge/Backend-Django%206%20%7C%20DRF-092E20?logo=django&logoColor=white)](https://www.djangoproject.com/)
[![Supabase](https://img.shields.io/badge/Database-Supabase%20%7C%20PostgreSQL-3ECF8E?logo=supabase&logoColor=white)](https://supabase.com/)
[![LangChain](https://img.shields.io/badge/AI-LangChain%20%7C%20LangGraph-1C3C3C?logo=langchain&logoColor=white)](https://www.langchain.com/)
[![LanceDB](https://img.shields.io/badge/Vector%20DB-LanceDB-blue)](https://lancedb.com/)
[![Docker](https://img.shields.io/badge/Deploy-Docker%20%7C%20Caddy-2496ED?logo=docker&logoColor=white)](https://www.docker.com/)

---

## ✨ Implemented Features

### 🎭 AI Characters & Creation
- **Customizable Personas**: Create and customize AI characters with custom avatars, profile descriptions, background prompts, greeting messages, and tags.
- **Visual Image Preview**: AI-assisted character image generation and preview based on visual appearance prompts.
- **Voice Presets**: Configure unique voice attributes for each character (Gemini voice selection, speaking style, pace, and accent).

### 💬 Interactive Chat & Agent System (LangGraph + Gemini)
- **Real-Time SSE Streaming**: Low-latency token streaming using Server-Sent Events (`FriendChatView`) for an interactive typewriter chat experience.
- **LangGraph Agentic Tools**:
  - `query_character_lore`: Retrieves character background knowledge via LanceDB vector similarity search.
  - `generate_selfie`: Asynchronous background photo/selfie generation during chat conversation.
  - `get_current_time`: Dynamic local date and time awareness.
- **Contextual Memory**: Automatic long-term memory updates based on ongoing user conversations.

### 🎙️ Multimodal Audio (Gemini Powered)
- **Speech-to-Text (ASR)**: Voice recording transcription powered by Gemini multimodal audio with contextual vocabulary biasing to accurately recognize character names and proper nouns.
- **Text-to-Speech (TTS)**: Realistic voice synthesis via Gemini TTS API with emotional tags (`[whispers]`, `[laughs]`, `[sighs]`, etc.) and director notes (pace, accent, style).

### 🎨 Frontend & User Experience
- **Modern UI**: Built with **Vue 3 (`<script setup>`), Tailwind CSS v4, and DaisyUI 5**.
- **Photo Cropping**: Built-in avatar crop tool powered by Croppie.
- **Markdown & Code Rendering**: Markdown formatting with Marked.

### 🔒 Security & User Management
- **Authentication**: JWT authentication (`SimpleJWT`) with token rotation, refresh, and secure blacklist.
- **User Profile**: Profile editing, avatar upload, and password change.
- **Rate Limiting**: Granular throttling per user/IP (Anon: 20/min, User: 60/min, Login: 5/min).
- **Storage**: Pluggable storage support for local disk or Google Cloud Storage (GCS).

---

## 🛠️ Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **Frontend** | Vue 3, Vite 8, Pinia, Vue Router, Tailwind CSS v4, DaisyUI 5, Croppie, Marked |
| **Backend** | Python 3.14 / Django 6, Django REST Framework, SimpleJWT, Gunicorn, Google Cloud Storage (GCS) |
| **Database** | **Supabase (PostgreSQL)**, LanceDB (Vector Database) |
| **AI & RAG** | Google Gemini (`google-genai`, `langchain-google-genai`), LangChain, LangGraph |
| **DevOps & Infra** | Docker Multi-Stage Build, Docker Compose, Caddy (TLS + Zstandard/Gzip compression), Google Cloud Platform (GCP) |

---

## 🚀 Getting Started

### Prerequisites
- **Node.js**: `>= 20.19.0`
- **Python**: `>= 3.12`
- **Database**: Supabase (PostgreSQL) or local PostgreSQL / SQLite
- **Google Gemini API Key**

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

# Configure environment variables (.env)
# Required keys: GEMINI_API_KEY, SECRET_KEY, DB_*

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

Visit `http://localhost:5173` in your browser.

---

## 🐳 Production Deployment

The project includes an automated deployment pipeline for Google Cloud Platform (GCP) using **Docker**, **Docker Compose**, and **Caddy**.

```bash
# One-click deployment script
./deploy.sh
```

- **Multi-stage Dockerfile**: Compiles the Vue 3 frontend and bundles static assets into a minimal `python:3.14-slim` container.
- **Caddy Reverse Proxy**: Cloudflare Origin TLS termination, static asset compression (`encode gzip zstd`), and reverse proxying to Gunicorn.
- **Docker Compose**: Container orchestration with log rotation and local loopback (`127.0.0.1:8000`) port binding.


