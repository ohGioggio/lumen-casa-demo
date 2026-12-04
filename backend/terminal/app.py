"""Canale terminale: client Textual che parla con le stesse API del frontend.

    uv run --extra terminal python -m terminal --user mario.rossi

Passa dalle API (non chiama l'agente in-process) così valgono gli stessi controlli
di ruolo e lo stesso tracciamento di tutti gli altri canali.
"""
from __future__ import annotations

import argparse
import json

import httpx
from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, VerticalScroll
from textual.widgets import Footer, Header, Input, Markdown, Static


class Bubble(Markdown):
    DEFAULT_CSS = """
    Bubble { margin: 0 1 1 1; padding: 0 1; }
    Bubble.user { background: $primary 15%; border-left: thick $primary; }
    Bubble.assistant { background: $surface; border-left: thick $success; }
    Bubble.error { border-left: thick $error; }
    """


class ChatApp(App):
    TITLE = "Lumen Casa · assistente"
    CSS = """
    #body { height: 1fr; }
    #chat { width: 3fr; }
    #side { width: 1fr; min-width: 28; border-left: solid $panel; padding: 0 1; }
    #status { height: 1; color: $text-muted; padding: 0 1; }
    Input { margin: 0 1 1 1; }
    """
    BINDINGS = [Binding("ctrl+n", "new_conversation", "Nuova chat"), Binding("ctrl+q", "quit", "Esci")]

    def __init__(self, api: str, user_id: str) -> None:
        super().__init__()
        self.api = api.rstrip("/")
        self.user_id = user_id
        self.token: str | None = None
        self.conversation_id: str | None = None
        self.client = httpx.AsyncClient(base_url=self.api, timeout=httpx.Timeout(120, connect=5))

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Horizontal(id="body"):
            yield VerticalScroll(id="chat")
            yield Static("[b]Fonti[/b]\n\nNessuna ancora.", id="side")
        yield Static("", id="status")
        yield Input(placeholder="Scrivi una domanda e premi Invio…", id="prompt")
        yield Footer()

    async def on_mount(self) -> None:
        self.sub_title = self.user_id
        try:
            r = await self.client.post("/api/auth/demo-login", json={"user_id": self.user_id})
            r.raise_for_status()
        except httpx.HTTPError as exc:
            self._status(f"Backend non raggiungibile su {self.api}: {exc}")
            return
        self.token = r.json()["access_token"]
        self.client.headers["Authorization"] = f"Bearer {self.token}"
        await self.action_new_conversation()

    async def action_new_conversation(self) -> None:
        r = await self.client.post("/api/chat/conversations", json={"channel": "terminal"})
        r.raise_for_status()
        self.conversation_id = r.json()["id"]
        await self.query_one("#chat").remove_children()
        self.query_one("#side", Static).update("[b]Fonti[/b]\n\nNessuna ancora.")
        await self._add("assistant", "Ciao! Sono l'assistente di **Lumen Casa**. Come posso aiutarti?")
        self._status(f"Conversazione {self.conversation_id[:8]} · ctrl+n nuova chat")

    def _status(self, text: str) -> None:
        self.query_one("#status", Static).update(text)

    async def _add(self, role: str, text: str) -> Bubble:
        bubble = Bubble(text, classes=role)
        chat = self.query_one("#chat", VerticalScroll)
        await chat.mount(bubble)
        chat.scroll_end(animate=False)
        return bubble

    @on(Input.Submitted, "#prompt")
    async def submit(self, event: Input.Submitted) -> None:
        text = event.value.strip()
        if not text or not self.conversation_id:
            return
        event.input.value = ""
        await self._add("user", text)
        self.ask(text)

    @work(exclusive=True)
    async def ask(self, text: str) -> None:
        prompt = self.query_one("#prompt", Input)
        prompt.disabled = True
        bubble = await self._add("assistant", "…")
        buffer = ""
        self._status("L'assistente sta cercando nella knowledge base…")
        try:
            async with self.client.stream(
                "POST", f"/api/chat/conversations/{self.conversation_id}/messages", json={"text": text}
            ) as r:
                r.raise_for_status()
                event = None
                async for line in r.aiter_lines():
                    if line.startswith("event:"):
                        event = line.split(":", 1)[1].strip()
                        continue
                    if not line.startswith("data:"):
                        continue
                    data = json.loads(line.split(":", 1)[1].strip())
                    if event == "token":
                        buffer += data
                        await bubble.update(buffer)
                    elif event == "message":
                        await bubble.update(data["content"])
                    elif event == "sources":
                        lines = "\n".join(f"• {s['title']}\n  [dim]{s['url']}[/dim]" for s in data)
                        self.query_one("#side", Static).update(f"[b]Fonti[/b]\n\n{lines}")
                    elif event == "error":
                        bubble.add_class("error")
                        await bubble.update(f"⚠ {data}")
                    elif event == "meta":
                        self._status(f"Modello: {data.get('model')}")
            self.query_one("#chat", VerticalScroll).scroll_end(animate=False)
        except httpx.HTTPError as exc:
            bubble.add_class("error")
            await bubble.update(f"⚠ Errore di rete: {exc}")
        finally:
            prompt.disabled = False
            prompt.focus()

    async def on_unmount(self) -> None:
        await self.client.aclose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Chat da terminale con l'assistente")
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--user", default="mario.rossi", help="mario.rossi | giulia.bianchi | admin")
    args = parser.parse_args()
    ChatApp(args.api, args.user).run()


if __name__ == "__main__":
    main()
