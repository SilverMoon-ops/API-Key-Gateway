import random

from fastapi import APIRouter

from app.deps import AuthDep

router = APIRouter()

_QUOTES = [
    ("Simplicity is prerequisite for reliability.", "Edsger W. Dijkstra"),
    ("Premature optimization is the root of all evil.", "Donald Knuth"),
    ("Make it work, make it right, make it fast.", "Kent Beck"),
    ("Programs must be written for people to read.", "Harold Abelson"),
    ("Talk is cheap. Show me the code.", "Linus Torvalds"),
]
_rng = random.SystemRandom()


@router.get("/v1/quote")
async def get_quote(_key: AuthDep) -> dict[str, str]:
    """The protected, read-only product. Dummy data."""
    text, author = _rng.choice(_QUOTES)
    return {"quote": text, "author": author}
