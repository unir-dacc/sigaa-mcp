"""Estruturas de dados devolvidas pelas ferramentas MCP."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Turma:
    codigo: str
    nome: str
    periodo: str | None = None
    local: str | None = None
    horario: str | None = None


@dataclass
class TurmaAnterior:
    """Uma linha da lista 'Todas as Turmas Virtuais' (``/sigaa/portais/discente/turmas.jsf``)."""

    periodo: str
    codigo: str
    nome: str
    turma: str | None = None  # ex.: "T01" (a página mostra "01")
    carga_horaria: str | None = None  # ex.: "80h"
    horario: str | None = None  # ex.: "6T1234 (05/08/2026 - 16/12/2026)"


@dataclass
class NotaDisciplina:
    codigo: str
    disciplina: str
    # cabeçalho da coluna -> valor (ex.: {"Unidade. 1": "8,5", "Recuperação": ""})
    notas: dict[str, str] = field(default_factory=dict)
    resultado: str | None = None
    faltas: str | None = None
    situacao: str | None = None


@dataclass
class PeriodoNotas:
    periodo: str
    disciplinas: list[NotaDisciplina] = field(default_factory=list)


@dataclass
class RegistroFrequencia:
    data: str
    situacao: str


@dataclass
class Frequencia:
    registros: list[RegistroFrequencia] = field(default_factory=list)
    # ex.: {"Presenças Registradas": "74", "Porcentagem de Frequência em relação a CH": "77%"}
    resumo: dict[str, str] = field(default_factory=dict)
    mensagens: list[str] = field(default_factory=list)


@dataclass
class Link:
    texto: str
    url: str | None = None


@dataclass
class Topico:
    titulo: str
    conteudo: str
    links: list[Link] = field(default_factory=list)


@dataclass
class Bloco:
    """Bloco lateral da turma virtual (Notícias, Atividades, Avaliações...)."""

    titulo: str
    itens: list[str] = field(default_factory=list)


@dataclass
class TurmaVirtual:
    turma: str
    topicos: list[Topico] = field(default_factory=list)
    blocos: list[Bloco] = field(default_factory=list)


def to_dict(obj: Any) -> Any:
    if isinstance(obj, list):
        return [to_dict(o) for o in obj]
    if hasattr(obj, "__dataclass_fields__"):
        return asdict(obj)
    return obj
