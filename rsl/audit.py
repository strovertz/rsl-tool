"""Registro de auditoria (audit_log)."""
from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any

from sqlalchemy.orm import Session

from .models import AuditLog, agora


def _default(o: Any):
    if isinstance(o, (datetime, date)):
        return o.isoformat()
    return str(o)


def dumps(obj: Any) -> str | None:
    if obj is None:
        return None
    return json.dumps(obj, ensure_ascii=False, default=_default)


def registrar(session: Session, entidade: str, entidade_id: int | None, acao: str,
              antes: Any = None, depois: Any = None, usuario: str = "sistema") -> AuditLog:
    entry = AuditLog(entidade=entidade, entidade_id=entidade_id, acao=acao,
                     antes_json=dumps(antes), depois_json=dumps(depois),
                     usuario=usuario or "sistema", momento=agora())
    session.add(entry)
    return entry


def to_dict(entry: AuditLog) -> dict:
    return {
        "id": entry.id,
        "entidade": entry.entidade,
        "entidade_id": entry.entidade_id,
        "acao": entry.acao,
        "antes": json.loads(entry.antes_json) if entry.antes_json else None,
        "depois": json.loads(entry.depois_json) if entry.depois_json else None,
        "usuario": entry.usuario,
        "momento": entry.momento.isoformat() if entry.momento else None,
    }
