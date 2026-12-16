"""Ajuda para testes de ferramentas de ESCRITA: confirmar como um cliente MCP faria."""

from typing import Any


async def confirmar(ferramenta: Any, *args: Any, **kwargs: Any) -> dict[str, Any]:
    """Chama a prévia (sem ``confirmar``) e confirma com o ``token_confirmacao`` dela.

    Com problemas na prévia o token é ``None`` e a confirmação é recusada (como no uso real).
    """
    previa = await ferramenta(*args, **kwargs)
    token = previa.get("token_confirmacao") if isinstance(previa, dict) else None
    return await ferramenta(*args, confirmar=True, token_confirmacao=token, **kwargs)
