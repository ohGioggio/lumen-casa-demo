"""Registry generico: nome -> factory.

Usato per adapter KB, embedder, provider LLM e agenti. Aggiungere un'implementazione
significa decorarla con @registry.register("nome") e selezionarla da config/DB.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Generic, TypeVar

T = TypeVar("T")


class Registry(Generic[T]):
    def __init__(self, kind: str) -> None:
        self.kind = kind
        self._factories: dict[str, Callable[..., T]] = {}

    def register(self, name: str) -> Callable[[Callable[..., T]], Callable[..., T]]:
        def deco(factory: Callable[..., T]) -> Callable[..., T]:
            if name in self._factories:
                raise ValueError(f"{self.kind} '{name}' già registrato")
            self._factories[name] = factory
            return factory

        return deco

    def create(self, name: str, *args, **kwargs) -> T:
        try:
            factory = self._factories[name]
        except KeyError as exc:
            available = ", ".join(sorted(self._factories)) or "nessuno"
            raise KeyError(f"{self.kind} '{name}' non trovato. Disponibili: {available}") from exc
        return factory(*args, **kwargs)

    def names(self) -> list[str]:
        return sorted(self._factories)
