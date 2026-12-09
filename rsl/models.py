"""Modelo de dados (CONTRATO §3). Datas UTC ingênuas."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (Boolean, Float, ForeignKey, Integer, String, Text,
                        UniqueConstraint, Index)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def agora() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class Review(Base):
    __tablename__ = "review"
    id: Mapped[int] = mapped_column(primary_key=True)
    titulo: Mapped[str] = mapped_column(Text)
    revisor_principal: Mapped[str] = mapped_column(String(100))
    criado_em: Mapped[datetime] = mapped_column(default=agora)


class ProtocolVersion(Base):
    __tablename__ = "protocol_version"
    id: Mapped[int] = mapped_column(primary_key=True)
    review_id: Mapped[int] = mapped_column(ForeignKey("review.id"))
    numero: Mapped[int] = mapped_column(Integer)
    conteudo_json: Mapped[str] = mapped_column(Text)
    justificativa: Mapped[str] = mapped_column(Text)
    criado_em: Mapped[datetime] = mapped_column(default=agora)
    __table_args__ = (UniqueConstraint("review_id", "numero"),)


class Source(Base):
    __tablename__ = "source"
    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(200), unique=True)
    origem: Mapped[str] = mapped_column(String(10), default="bases")  # 'bases' | 'outros'


class SearchString(Base):
    __tablename__ = "search_string"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("source.id"))
    versao: Mapped[str] = mapped_column(String(50))
    string: Mapped[str] = mapped_column(Text)
    executado_em: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    resultados: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    observacao: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    criado_em: Mapped[datetime] = mapped_column(default=agora)


class SearchRun(Base):
    __tablename__ = "search_run"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("source.id"))
    string: Mapped[str] = mapped_column(Text, default="")
    executado_em: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    total_informado: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    filtros: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    arquivo_nome: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    arquivo_sha256: Mapped[Optional[str]] = mapped_column(String(64), unique=True, nullable=True)
    formato: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    total_importado: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    protocol_version_id: Mapped[Optional[int]] = mapped_column(ForeignKey("protocol_version.id"), nullable=True)
    criado_em: Mapped[datetime] = mapped_column(default=agora)


class RawRecord(Base):
    __tablename__ = "raw_record"
    id: Mapped[int] = mapped_column(primary_key=True)
    search_run_id: Mapped[int] = mapped_column(ForeignKey("search_run.id"), index=True)
    campos_brutos_json: Mapped[str] = mapped_column(Text)


class Study(Base):
    __tablename__ = "study"
    id: Mapped[int] = mapped_column(primary_key=True)
    titulo: Mapped[str] = mapped_column(Text, default="")
    titulo_normalizado: Mapped[str] = mapped_column(Text, default="", index=True)
    autores: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    primeiro_autor: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    ano: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    venue: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    doi: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    doi_normalizado: Mapped[Optional[str]] = mapped_column(String(300), nullable=True, index=True)
    resumo: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    palavras_chave: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    tipo: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    is_controle: Mapped[bool] = mapped_column(Boolean, default=False)
    nota: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    origem: Mapped[str] = mapped_column(String(10), default="bases")
    merged_into_id: Mapped[Optional[int]] = mapped_column(ForeignKey("study.id"), nullable=True, index=True)
    raw_record_id: Mapped[Optional[int]] = mapped_column(ForeignKey("raw_record.id"), unique=True, nullable=True)
    criado_em: Mapped[datetime] = mapped_column(default=agora)


class DuplicateLink(Base):
    __tablename__ = "duplicate_link"
    id: Mapped[int] = mapped_column(primary_key=True)
    study_id_mantido: Mapped[int] = mapped_column(ForeignKey("study.id"), index=True)
    study_id_removido: Mapped[int] = mapped_column(ForeignKey("study.id"), index=True)
    metodo: Mapped[str] = mapped_column(String(50))
    score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    decidido_em: Mapped[datetime] = mapped_column(default=agora)
    desfeito_em: Mapped[Optional[datetime]] = mapped_column(nullable=True)


class DedupCandidate(Base):
    __tablename__ = "dedup_candidate"
    id: Mapped[int] = mapped_column(primary_key=True)
    study_a_id: Mapped[int] = mapped_column(ForeignKey("study.id"), index=True)
    study_b_id: Mapped[int] = mapped_column(ForeignKey("study.id"), index=True)
    score: Mapped[float] = mapped_column(Float)
    motivo: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(10), default="pendente")
    criado_em: Mapped[datetime] = mapped_column(default=agora)
    decidido_em: Mapped[Optional[datetime]] = mapped_column(nullable=True)


class Decision(Base):
    __tablename__ = "decision"
    id: Mapped[int] = mapped_column(primary_key=True)
    study_id: Mapped[int] = mapped_column(ForeignKey("study.id"), index=True)
    fase: Mapped[str] = mapped_column(String(2))
    revisor: Mapped[str] = mapped_column(String(100))
    decisao: Mapped[str] = mapped_column(String(10))
    reason_code: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    nota: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    protocol_version_id: Mapped[Optional[int]] = mapped_column(ForeignKey("protocol_version.id"), nullable=True)
    decidido_em: Mapped[datetime] = mapped_column(default=agora)
    anulada_em: Mapped[Optional[datetime]] = mapped_column(nullable=True)
    __table_args__ = (Index("ix_decision_fase_revisor", "fase", "revisor"),)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    entidade: Mapped[str] = mapped_column(String(50))
    entidade_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    acao: Mapped[str] = mapped_column(String(50))
    antes_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    depois_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    usuario: Mapped[str] = mapped_column(String(100))
    momento: Mapped[datetime] = mapped_column(default=agora)
