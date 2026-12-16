"""Ajuda para testes de ferramentas de ESCRITA: confirmar como um cliente MCP faria."""

from typing import Any


async def confirmar(ferramenta: Any, *args: Any, **kwargs: Any) -> dict[str, Any]:
    """Chama a prévia (sem ``confirmar``) e confirma com o ``token_confirmacao`` dela.

    Com problemas na prévia o token é ``None`` e a confirmação é recusada (como no uso real).
    """
    previa = await ferramenta(*args, **kwargs)
    token = previa.get("token_confirmacao") if isinstance(previa, dict) else None
    return await ferramenta(*args, confirmar=True, token_confirmacao=token, **kwargs)


def sem_token(obj: Any) -> Any:
    """Cópia de ``obj`` sem as chaves ``token_confirmacao`` (em qualquer nível).

    Use antes de procurar dígitos (CPF, matrícula, login...) no retorno de uma escrita: o
    token começa com um timestamp de 10 dígitos e tem trechos hexadecimais aleatórios, que
    casariam por acaso com ``\\d{9,}``/``\\d{11}``."""
    if isinstance(obj, dict):
        return {k: sem_token(v) for k, v in obj.items() if k != "token_confirmacao"}
    if isinstance(obj, list | tuple):
        return [sem_token(v) for v in obj]
    return obj
