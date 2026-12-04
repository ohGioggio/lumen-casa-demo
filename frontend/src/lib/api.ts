import type { z } from "zod"
import { useAuth } from "@/stores/auth"

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message)
  }
}

function authHeaders(): Record<string, string> {
  const token = useAuth.getState().token
  return token ? { Authorization: `Bearer ${token}` } : {}
}

async function handle(res: Response): Promise<unknown> {
  if (res.status === 401) {
    useAuth.getState().logout()
  }
  if (!res.ok) {
    let detail = res.statusText
    try {
      const body = await res.json()
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail)
    } catch {
      /* risposta non JSON */
    }
    throw new ApiError(res.status, detail)
  }
  if (res.status === 204) return null
  return res.json()
}

export async function api<T extends z.ZodType>(
  path: string,
  schema: T,
  init: RequestInit & { json?: unknown } = {},
): Promise<z.infer<T>> {
  const { json, headers, ...rest } = init
  const res = await fetch(path, {
    ...rest,
    headers: { ...(json !== undefined ? { "Content-Type": "application/json" } : {}), ...authHeaders(), ...headers },
    body: json !== undefined ? JSON.stringify(json) : rest.body,
  })
  return schema.parse(await handle(res))
}

export async function apiVoid(path: string, init: RequestInit = {}): Promise<void> {
  const res = await fetch(path, { ...init, headers: { ...authHeaders(), ...init.headers } })
  await handle(res)
}

export type SSEEvent = { event: string; data: unknown }

/** POST + Server-Sent Events. EventSource non permette header Authorization, quindi fetch + stream. */
export async function* postSSE(path: string, body: unknown, signal?: AbortSignal): AsyncGenerator<SSEEvent> {
  const res = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "text/event-stream", ...authHeaders() },
    body: JSON.stringify(body),
    signal,
  })
  if (!res.ok || !res.body) {
    await handle(res)
    return
  }
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ""
  while (true) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += value.replace(/\r\n/g, "\n")
    let idx: number
    while ((idx = buffer.indexOf("\n\n")) >= 0) {
      const raw = buffer.slice(0, idx)
      buffer = buffer.slice(idx + 2)
      let event = "message"
      const data: string[] = []
      for (const line of raw.split("\n")) {
        if (line.startsWith("event:")) event = line.slice(6).trim()
        else if (line.startsWith("data:")) data.push(line.slice(5).trimStart())
      }
      if (data.length) yield { event, data: JSON.parse(data.join("\n")) }
    }
  }
}
