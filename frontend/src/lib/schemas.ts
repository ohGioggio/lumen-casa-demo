import { z } from "zod"

// Le risposte del backend vengono validate con Zod: se il contratto cambia, lo vediamo subito.

export const Role = z.enum(["user", "admin"])
export type Role = z.infer<typeof Role>

export const DemoUser = z.object({ user_id: z.string(), role: Role, display_name: z.string() })
export type DemoUser = z.infer<typeof DemoUser>

export const TokenOut = z.object({
  access_token: z.string(),
  user_id: z.string(),
  role: Role,
  display_name: z.string(),
})

export const Capabilities = z.object({
  voice: z.boolean(),
  voice_stack: z.object({ engine: z.enum(["pipecat", "gpt_live"]), stt: z.string(), tts: z.string(), live_model: z.string() }),
  company: z.string(),
  site: z.string(),
  kb_adapter: z.string(),
})

export const Source = z.object({ title: z.string(), url: z.string(), score: z.number().optional() })
export type Source = z.infer<typeof Source>

export const MyConversation = z.object({
  id: z.string(),
  channel: z.string(),
  started_at: z.string(),
  turns: z.number(),
  topic: z.string().nullable(),
})
export type MyConversation = z.infer<typeof MyConversation>

export const ChatMessage = z.object({
  role: z.enum(["user", "assistant"]),
  content: z.string(),
  sources: z.array(Source).nullable().optional(),
  created_at: z.string().optional(),
})
export type ChatMessage = z.infer<typeof ChatMessage>

export const Memory = z.object({ key: z.string(), fact: z.string(), created_at: z.string().nullable().optional() })

// ---------------------------------------------------------------- admin
const TopicStat = z.object({ topic: z.string(), count: z.number(), resolved_pct: z.number(), redirected_pct: z.number() })
export type TopicStat = z.infer<typeof TopicStat>

export const Overview = z.object({
  days: z.number(),
  period: z.string(),
  conversations: z.number(),
  turns: z.number(),
  users: z.number(),
  by_channel: z.record(z.string(), z.number()),
  resolved_pct: z.number(),
  redirected_pct: z.number(),
  avg_groundedness: z.number(),
  avg_turn_ms: z.number(),
  p95_turn_ms: z.number(),
  blocked_off_topic: z.number(),
  tokens_in: z.number(),
  tokens_out: z.number(),
  top_topics: z.array(TopicStat),
})
export type Overview = z.infer<typeof Overview>

export const DailyPoint = z.object({ day: z.string(), chat: z.number(), voice: z.number(), resolved: z.number() })
export const HeatCell = z.object({ dow: z.number(), hour: z.number(), count: z.number() })
export const Topics = z.array(TopicStat)
export const Intent = z.object({ topic: z.string().nullable(), intent: z.string(), count: z.number() })

export const Latency = z.object({
  daily: z.array(z.object({ day: z.string(), channel: z.string(), p50: z.number(), p95: z.number() })),
  by_step: z.array(
    z.object({ kind: z.string(), name: z.string(), calls: z.number(), p50: z.number(), p95: z.number(), errors: z.number() }),
  ),
})

export const AdminConversation = z.object({
  id: z.string(),
  customer: z.string(),
  channel: z.string(),
  caller: z.string().nullable(),
  started_at: z.string(),
  turns: z.number(),
  topic: z.string().nullable(),
  intent: z.string().nullable(),
  resolved: z.boolean().nullable(),
  redirected_to_site: z.boolean().nullable(),
  groundedness: z.number().nullable(),
  sentiment: z.string().nullable(),
})
export type AdminConversation = z.infer<typeof AdminConversation>
export const AdminConversationPage = z.object({ total: z.number(), items: z.array(AdminConversation) })

export const SpanEvent = z.object({
  trace_id: z.string(),
  span_id: z.string(),
  parent_span_id: z.string().nullable(),
  kind: z.string(),
  name: z.string(),
  started_at: z.string(),
  duration_ms: z.number(),
  tokens_in: z.number().nullable(),
  tokens_out: z.number().nullable(),
  status: z.string(),
  attributes: z.record(z.string(), z.unknown()).nullable(),
})
export type SpanEvent = z.infer<typeof SpanEvent>

export const ConversationDetail = z.object({
  id: z.string(),
  channel: z.string(),
  topic: z.string().nullable(),
  intent: z.string().nullable(),
  resolved: z.boolean().nullable(),
  redirected_to_site: z.boolean().nullable(),
  groundedness: z.number().nullable(),
  messages: z.array(ChatMessage),
  events: z.array(SpanEvent),
})

export const MemoryOverview = z.array(
  z.object({ user_id: z.string(), customer: z.string(), count: z.number(), facts: z.array(z.string()) }),
)

export const KBStats = z.object({
  documents: z.number(),
  chunks: z.number(),
  total_bytes: z.number(),
  index_bytes: z.number(),
  categories: z.record(z.string(), z.number()),
  last_updated: z.string().nullable(),
  adapter: z.string(),
  embedder: z.string(),
  embedding_model: z.string(),
})
export const KBDocument = z.object({
  id: z.string(),
  title: z.string(),
  url: z.string(),
  category: z.string().nullable(),
  bytes: z.number(),
  updated_at: z.string().nullable(),
  chunks: z.number(),
})
export type KBDocument = z.infer<typeof KBDocument>
export const KBChunk = z.object({
  chunk_id: z.string(),
  title: z.string(),
  content: z.string(),
  source_url: z.string(),
  score: z.number(),
  retriever: z.string(),
})

export const Provider = z.object({
  id: z.string(),
  name: z.string(),
  kind: z.enum(["openai_compatible", "mock"]),
  base_url: z.string().nullable(),
  model: z.string(),
  temperature: z.number(),
  is_default: z.boolean(),
  enabled: z.boolean(),
  has_api_key: z.boolean(),
  api_key_hint: z.string().nullable(),
  updated_at: z.string(),
})
export type Provider = z.infer<typeof Provider>

// Form "nuovo provider": validazione lato client prima della POST
export const ProviderForm = z.object({
  name: z.string().min(2, "Almeno 2 caratteri"),
  kind: z.enum(["openai_compatible", "mock"]),
  base_url: z.union([z.url("URL non valido"), z.literal("")]),
  model: z.string().min(1, "Obbligatorio"),
  api_key: z.string(),
  temperature: z.coerce.number().min(0).max(2),
  is_default: z.boolean(),
})
export type ProviderForm = z.infer<typeof ProviderForm>

export const AnalyticsAnswer = z.object({ answer: z.string(), tools_used: z.array(z.string()) })

// ---------------------------------------------------------------- voce
export const VoiceSettings = z.object({
  engine: z.enum(["pipecat", "gpt_live"]),
  openai_has_key: z.boolean(),
  openai_key_hint: z.string().nullable(),
  gpt_live_model: z.string(),
  gpt_live_voice: z.string(),
  stt_provider: z.enum(["whisper", "elevenlabs"]),
  tts_provider: z.enum(["kokoro", "elevenlabs"]),
  whisper_model: z.string(),
  kokoro_voice: z.string(),
  elevenlabs_has_key: z.boolean(),
  elevenlabs_key_hint: z.string().nullable(),
  elevenlabs_voice_id: z.string().nullable(),
  elevenlabs_voice_name: z.string().nullable(),
  elevenlabs_tts_model: z.string(),
  elevenlabs_stt_model: z.string(),
  turn_end_delay_ms: z.number(),
  tts_models: z.record(z.string(), z.string()),
  updated_at: z.string(),
})
export type VoiceSettings = z.infer<typeof VoiceSettings>

export const ElevenVoice = z.object({
  voice_id: z.string(),
  name: z.string(),
  category: z.string().nullable(),
  description: z.string().nullable(),
  gender: z.string().nullable(),
  accent: z.string().nullable(),
  languages: z.array(z.string()),
  preview_url: z.string().nullable(),
})
export type ElevenVoice = z.infer<typeof ElevenVoice>

export const VoicePreview = z.object({ audio_b64: z.string(), mime: z.string(), latency_ms: z.number() })
