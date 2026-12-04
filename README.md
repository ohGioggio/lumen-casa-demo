<p align="center">
  <img src="docs/assets/banner.svg" alt="Lumen Casa · Customer Care AI" width="100%">
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white">
  <img alt="LangGraph" src="https://img.shields.io/badge/LangGraph-Deep%20Agents-1C3C3C?logo=langchain&logoColor=white">
  <img alt="PostgreSQL" src="https://img.shields.io/badge/Postgres-pgvector-4169E1?logo=postgresql&logoColor=white">
  <img alt="React" src="https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black">
  <img alt="TanStack" src="https://img.shields.io/badge/TanStack-Router%20%C2%B7%20Query%20%C2%B7%20Table-FF4154">
  <img alt="Voce" src="https://img.shields.io/badge/Voce-Pipecat%20%C2%B7%20GPT--Live%20%C2%B7%20ElevenLabs-F6A821">
  <img alt="Test" src="https://img.shields.io/badge/test-15%20passati-2EA043">
</p>

<p align="center">
  <b>Un assistente clienti AI che risponde solo dalla knowledge base aziendale,<br>in chat, al telefono e da terminale, con una dashboard per capire cosa chiedono i clienti.</b>
</p>

<p align="center">
  <a href="#-cosa-fa">Cosa fa</a> ·
  <a href="#-architettura">Architettura</a> ·
  <a href="#-avvio-rapido">Avvio rapido</a> ·
  <a href="#%EF%B8%8F-voce">Voce</a> ·
  <a href="#-dashboard-e-agente-analytics">Dashboard</a> ·
  <a href="#%EF%B8%8F-sicurezza-e-privacy">Sicurezza</a> ·
  <a href="#-estendere">Estendere</a>
</p>

<p align="center">
  <img src="docs/screenshots/dashboard.png" alt="Dashboard admin" width="92%">
</p>

> [!NOTE]
> **Lumen Casa** è un'azienda inventata (luci smart) con una knowledge base finta di 10 documenti. La demo gira tutta in locale: in Docker ci sono solo i due Postgres. Senza un LLM configurato usa un modello **mock** deterministico, così puoi provare tutto il flusso a costo zero.

---

## ✨ Cosa fa

<table>
<tr>
<td width="50%" valign="top">

**🔎 Knowledge base dietro un adapter**<br>
Ricerca full-text in italiano, vettoriale con pgvector oppure ibrida con fusione RRF. Cambiare motore vuol dire scrivere una classe e cambiare una riga di `.env`.

</td>
<td width="50%" valign="top">

**🧠 Agenti LangGraph**<br>
Un sottoagente `kb_researcher` condiviso con output strutturato (Pydantic) e agenti di canale con prompt diversi: chat (deep agent con memoria a lungo termine), voce (snello, risposte brevi), analytics (solo lettura).

</td>
</tr>
<tr>
<td valign="top">

**📞 Voce con due motori**<br>
Pipeline Pipecat (Whisper o ElevenLabs, Kokoro o ElevenLabs) oppure **OpenAI GPT-Live** full-duplex con delega al nostro agente. Frasi di attesa, interruzioni e pause a metà frase sono gestite.

</td>
<td valign="top">

**📊 Dashboard e agente analytics**<br>
KPI, volumi, heatmap giorno per ora, temi, latenze, trace di ogni turno. Chiedi all'agente "com'è andata l'ultima chiamata?" o "recap degli ultimi 4 giorni".

</td>
</tr>
<tr>
<td valign="top">

**🛡️ Guardrail e ruoli**<br>
Filtro di ambito prima dell'agente (niente "quanto fa 2+2" a spese tue), ruoli applicati dal backend, PII redatte, numeri di telefono salvati solo come impronta.

</td>
<td valign="top">

**🔭 Osservabilità custom**<br>
Uno span per ogni step (LLM, tool, retrieval, guardrail, classificatore) su Postgres, con forma compatibile OpenTelemetry. Nessun servizio esterno.

</td>
</tr>
</table>

<table>
<tr>
<td width="50%"><img src="docs/screenshots/chat.png" alt="Chat con fonti e guardrail"><p align="center"><sub>Chat con fonti, e il guardrail che blocca una domanda fuori tema</sub></p></td>
<td width="50%"><img src="docs/screenshots/conversation-trace.png" alt="Dettaglio conversazione con trace"><p align="center"><sub>Conversazione redatta e trace di ogni turno</sub></p></td>
</tr>
<tr>
<td><img src="docs/screenshots/voice-settings.png" alt="Impostazioni voce"><p align="center"><sub>Motore voce: Pipecat o GPT-Live, key cifrate</sub></p></td>
<td><img src="docs/screenshots/knowledge-base.png" alt="Knowledge base"><p align="center"><sub>Knowledge base in sola lettura e playground di ricerca</sub></p></td>
</tr>
<tr>
<td><img src="docs/screenshots/dashboard-dark.png" alt="Dashboard in tema scuro"><p align="center"><sub>Tema scuro</sub></p></td>
<td><img src="docs/screenshots/terminal.svg" alt="Client da terminale Textual"><p align="center"><sub>Lo stesso assistente da terminale (Textual)</sub></p></td>
</tr>
</table>

---

## 🧭 Architettura

Architettura esagonale: ogni cosa intercambiabile è una **porta** (`Protocol` Python) con più **adapter** registrati per nome.

```mermaid
flowchart LR
    subgraph Canali
        W[Chat web<br/>React + SSE]
        T[Terminale<br/>Textual]
        V[Voce Pipecat<br/>WebRTC p2p]
        G[Voce GPT-Live<br/>OpenAI]
        WA[WhatsApp / SIP<br/>stub]
    end

    subgraph Backend[Backend FastAPI]
        AUTH[Ruoli<br/>JWT + require_role]
        GR[Guardrail<br/>di ambito]
        CS[ConversationService]
        subgraph Agenti
            TA[Agente chat<br/>deep agent]
            VA[Agente voce]
            KR[kb_researcher<br/>output strutturato]
            AA[Agente analytics]
        end
        OBS[Osservabilità<br/>span + PII redatte]
    end

    LLM[(Provider LLM<br/>OpenAI-compatible)]
    KB[(Knowledge base<br/>Postgres + pgvector)]
    APP[(DB applicativo<br/>conversazioni, eventi,<br/>memoria LangGraph)]

    W & T & V --> AUTH --> CS
    G -. delega .-> CS
    WA -.-> CS
    CS --> GR --> TA & VA
    TA --> KR --> KB
    VA --> KB
    TA & VA & KR & AA --> LLM
    CS --> OBS --> APP
    AA --> APP
```

<details>
<summary><b>Flusso completo di una chiamata con GPT-Live</b> (dalla domanda del cliente alla risposta dalla KB)</summary>
<br>
<img src="docs/diagrams/01-chiamata-gpt-live.png" alt="Sequenza di una chiamata GPT-Live">
</details>

<details>
<summary><b>Una domanda all'agente analytics</b> ("com'è andata l'ultima chiamata?")</summary>
<br>
<img src="docs/diagrams/02-dashboard-agente.png" alt="Sequenza agente analytics">
</details>

<details>
<summary><b>Chi vede cosa</b> (cliente e admin)</summary>
<br>
<img src="docs/diagrams/04-ruoli-e-dati.png" alt="Ruoli e dati">
</details>

I sorgenti Mermaid sono in [`docs/diagrams/`](docs/diagrams).

---

## 🚀 Avvio rapido

**Requisiti:** Docker Desktop, [uv](https://docs.astral.sh/uv/) (installa da solo Python 3.12), Node 20+ e pnpm.

```powershell
# 1. Database (solo questi girano in Docker)
docker compose up -d

# 2. Backend
cd backend
copy .env.example .env          # macOS/Linux: cp .env.example .env
uv sync --all-extras
uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
#    incolla la chiave in ENCRYPTION_KEY dentro .env

# 3. Dati: KB dell'azienda finta + 30 giorni di traffico sintetico per la dashboard
uv run python -m scripts.seed_kb --reset
uv run python -m scripts.seed_demo_traffic --days 30

# 4. API
uv run uvicorn app.main:app --reload --port 8000 --loop app.loop:loop_factory
```

```powershell
# 5. Frontend, in un altro terminale
cd frontend
pnpm install
pnpm dev
```

Apri **http://localhost:5173** e scegli con chi entrare: **Mario Rossi** o **Giulia Bianchi** (clienti) oppure **Admin**.

| Cosa | Comando (da `backend/`) |
|---|---|
| Chat da terminale | `uv run python -m terminal --user mario.rossi` |
| Test | `uv run pytest` |
| Scaricare in anticipo i modelli locali | `uv run python -m scripts.prefetch_models --voice` |
| Cancellare il traffico sintetico | `uv run python -m scripts.seed_demo_traffic --wipe` |

> [!TIP]
> **Windows:** l'opzione `--loop app.loop:loop_factory` serve perché psycopg (usato da LangGraph per memoria e checkpoint) non supporta l'event loop di default di Windows.

### Collegare un LLM vero

Dalla dashboard: **Provider LLM → Aggiungi provider**. Ci sono preset per Ollama, LM Studio, OpenAI, Groq e OpenRouter: premi **Prova** e poi **Default**. Le key sono cifrate nel database e le API ne mostrano solo le ultime 4 cifre. In alternativa compila `LLM_BASE_URL`, `LLM_MODEL` e `LLM_API_KEY` nel `.env` prima del primo avvio: vengono usati una volta sola come seed.

---

## 🎙️ Voce

Si sceglie da **Dashboard → Voce** e vale dalla chiamata successiva.

| | Pipeline Pipecat | OpenAI GPT-Live |
|---|---|---|
| Trascrizione | Whisper locale (gratis) o ElevenLabs Scribe realtime | integrata, full-duplex |
| Voce | Kokoro locale (gratis) o ElevenLabs | integrata (`marin` di default) |
| Turni e interruzioni | VAD Silero + pausa configurabile, barge-in, coda delle frasi | gestiti dal modello |
| "Un attimo, controllo" | frasi di attesa quando l'agente cerca | automatico |
| Cervello | il nostro agente vocale | il nostro agente, tramite delega al client |
| Richiede | extra `voice` | solo la API key OpenAI |

Con GPT-Live l'audio va diretto tra browser e OpenAI. Il backend crea la sessione (la key non arriva mai al browser), si collega con il sideband WebSocket e, quando GPT-Live delega, esegue il nostro agente con la KB e gli rimanda la risposta. Le domande aggiunte dal cliente mentre il backend cerca vengono risposte sulla stessa delega.

Whisper locale gira su CPU. Per la GPU NVIDIA: `uv pip install nvidia-cublas-cu12 nvidia-cudnn-cu12`, poi `VOICE_STT_DEVICE=cuda` e `VOICE_STT_COMPUTE_TYPE=float16`.

---

## 📈 Dashboard e agente analytics

<p align="center"><img src="docs/screenshots/analytics-agent.png" alt="Agente analytics" width="92%"></p>

L'agente ha solo tool in lettura e legge solo dati redatti o aggregati. I periodi sono esatti: "ultimi 4 giorni" significa oggi più i 3 giorni prima, da mezzanotte (Europe/Rome). Anche la dashboard ha un filtro **Intervallo** con date precise.

<img src="docs/diagrams/03-dashboard-use-case.png" alt="Casi d'uso della dashboard">

---

## 🛡️ Sicurezza e privacy

- **Ruoli applicati dal backend.** Lo switch di login è finto, ma genera un JWT firmato e ogni route dichiara i ruoli ammessi: un cliente riceve 403 su tutte le API admin e vede solo le proprie conversazioni.
- **Segreti cifrati.** Le API key (LLM, ElevenLabs, OpenAI) sono cifrate con Fernet e write-only: nessuno schema di risposta le contiene.
- **Guardrail di ambito.** Le richieste fuori tema, i tentativi di cambiare le istruzioni e le offese vengono bloccati prima dell'agente, senza costi di LLM o KB.
- **PII.** Email, telefoni, IBAN, carte e codici fiscali vengono redatti prima di essere salvati in forma leggibile dall'admin. I clienti sono pseudonimizzati.
- **Numeri di telefono.** Salvati come HMAC più le ultime 3 cifre: si possono cercare, non leggere.
- **Memoria trasparente.** Il cliente vede cosa l'assistente ricorda di lui e può cancellarlo.

---

## 🧩 Estendere

| Vuoi... | Fai così |
|---|---|
| un'altra KB (Elasticsearch, Qdrant, API esterna) | una classe con `async def search(query, top_k, filters) -> list[Chunk]`, registrala in `kb/factory.py` con `@KB_ADAPTERS.register("nome")`, poi `KB_ADAPTER=nome` |
| un altro embedder | `@EMBEDDERS.register("nome")` in `kb/embedders.py` |
| un nuovo agente | factory in `agents/channel_agents.py` con `@AGENTS.register("nome")`, poi mappala in `CHANNEL_AGENT` |
| un nuovo canale (WhatsApp, SIP) | identifica l'utente, crea un `ChannelContext`, chiama `conversation_service.run_turn(ctx, testo)` e inoltra gli eventi. Vedi `api/channels.py` |
| un altro provider STT o TTS | factory in `channels/voice_services.py` con `@STT_PROVIDERS.register(...)` o `@TTS_PROVIDERS.register(...)` |
| un altro tipo di provider LLM | `@PROVIDER_KINDS.register("nome")` in `llm/providers.py` |
| esportare gli span verso OpenTelemetry o Langfuse | gli span hanno già trace_id, span_id e parent: basta un exporter in `observability/recorder.py` |

<details>
<summary><b>Struttura del repository</b></summary>

```
backend/
  app/
    core/            porte (Protocol) e registry
    kb/              adapter KB: keyword, semantic (pgvector), hybrid (RRF), embedder
    llm/             provider LLM (OpenAI-compatible, mock) con key cifrate
    agents/          kb_researcher, agenti di canale, analytics, memoria
    guardrails/      filtro di ambito
    services/        ConversationService: un turno = messaggio -> agente -> stream di eventi
    observability/   span, redazione PII, classificatore, query aggregate
    voice/           impostazioni voce, GPT-Live (sessione + sideband)
    channels/        pipeline Pipecat e adapter STT/TTS
    api/             auth, chat (SSE), admin, voce, stub canali
  terminal/          client Textual
  scripts/           seed KB, traffico sintetico, download modelli
  tests/             test end-to-end con il provider mock
frontend/            React 19 + TanStack Router/Query/Table + Recharts + Zod + Zustand
docs/                banner, screenshot, diagrammi
docker-compose.yml   i due Postgres (applicativo e KB con pgvector)
```
</details>

<details>
<summary><b>Note sulla demo</b></summary>

- Le tabelle si creano all'avvio con `create_all` più qualche mini-migrazione: in un progetto vero si usa Alembic.
- Il traffico sintetico usa `user_id` che iniziano con `sintetico-`.
- La redazione PII usa regex; per i nomi propri si può aggiungere un NER.
- Con il provider mock le risposte copiano il documento trovato: servono a provare il flusso, non la qualità.
</details>

<p align="center"><sub>Fatto con FastAPI, LangGraph, Pipecat, React e tanta luce calda ✦</sub></p>
