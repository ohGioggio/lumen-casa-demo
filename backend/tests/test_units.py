from app.core.ports import Chunk
from app.kb.hybrid import HybridRRFKB
from app.observability.pii import redact


def test_redact_pii():
    out = redact("Sono raggiungibile a mario.rossi@gmail.com o al 347 123 4567, CF RSSMRA80A01F205X, IBAN IT60X0542811101000000123456")
    assert "gmail" not in out and "347" not in out and "RSSMRA" not in out and "IT60" not in out
    assert "[EMAIL]" in out and "[TELEFONO]" in out
    # contatti aziendali pubblici restano
    assert redact("scrivi ad assistenza@lumencasa.example") == "scrivi ad assistenza@lumencasa.example"


class FakeKB:
    def __init__(self, name, ids):
        self.name, self.ids = name, ids

    async def search(self, query, top_k=5, filters=None):
        return [
            Chunk(chunk_id=i, document_id=i, title=i, content=i, source_url=f"https://x/{i}", score=0.5, retriever=self.name)
            for i in self.ids[:top_k]
        ]


async def test_hybrid_rrf_prefers_agreement():
    kb = HybridRRFKB([FakeKB("keyword", ["a", "b", "c"]), FakeKB("semantic", ["c", "d", "a"])])
    res = await kb.search("x", top_k=3)
    assert [c.chunk_id for c in res][:2] == ["a", "c"]
    assert all(c.retriever == "hybrid" for c in res)
    assert res[0].score > 0.5  # bonus di accordo


async def test_hybrid_survives_failing_retriever():
    class Broken:
        name = "broken"

        async def search(self, *a, **k):
            raise RuntimeError("giù")

    res = await HybridRRFKB([Broken(), FakeKB("semantic", ["z"])]).search("x")
    assert [c.chunk_id for c in res] == ["z"]
