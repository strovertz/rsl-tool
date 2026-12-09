"""Linha de comando: rsl init | serve | restaurar."""
from __future__ import annotations

import argparse
import shutil
import sys
import threading
import webbrowser
import zipfile
from pathlib import Path, PurePosixPath

from .db import DB_NAME, db_path, ensure_dirs, inicializar


def cmd_init(args) -> int:
    data_dir = Path(args.dir).resolve()
    if inicializar(data_dir, args.revisor):
        print(f"Banco criado em {db_path(data_dir)} (protocolo v1, fontes, strings do Scopus, busca de 2026-12-08).")
    else:
        print(f"O banco já existe em {db_path(data_dir)}; nada foi alterado.")
    return 0


def cmd_serve(args) -> int:
    import uvicorn

    from .api import create_app

    data_dir = Path(args.dir).resolve()
    if not db_path(data_dir).exists():
        inicializar(data_dir, args.revisor)
    app = create_app(data_dir)
    url = f"http://{args.host}:{args.port}/"
    print(f"rsl-tool em {url} (dados: {data_dir}). Ctrl+C para encerrar.")
    if not args.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


def _membro_seguro(nome: str) -> bool:
    p = PurePosixPath(nome)
    return not p.is_absolute() and ".." not in p.parts and (
        nome in (DB_NAME, "manifesto.json") or p.parts[0] in ("imports", "pdfs"))


def cmd_restaurar(args) -> int:
    arq = Path(args.backup)
    data_dir = Path(args.dir).resolve()
    if not arq.is_file():
        print(f"Arquivo de backup não encontrado: {arq}", file=sys.stderr)
        return 2
    if db_path(data_dir).exists() and not args.forcar:
        print(f"Já existe um banco em {db_path(data_dir)}. Use --forcar para sobrescrever "
              "(o banco atual será renomeado para rsl.db.antes-restauracao).", file=sys.stderr)
        return 1
    with zipfile.ZipFile(arq) as z:
        nomes = z.namelist()
        if DB_NAME not in nomes:
            print("Backup inválido: rsl.db ausente.", file=sys.stderr)
            return 2
        ensure_dirs(data_dir)
        if db_path(data_dir).exists():
            shutil.move(db_path(data_dir), data_dir / "rsl.db.antes-restauracao")
            for suf in ("-wal", "-shm"):
                p = data_dir / (DB_NAME + suf)
                if p.exists():
                    p.unlink()
        for nome in nomes:
            if nome.endswith("/") or not _membro_seguro(nome) or nome == "manifesto.json":
                continue
            destino = data_dir / nome
            destino.parent.mkdir(parents=True, exist_ok=True)
            with z.open(nome) as src, open(destino, "wb") as dst:
                shutil.copyfileobj(src, dst)
    print(f"Backup restaurado em {data_dir}.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="rsl", description="Ferramenta local de revisão sistemática (PRISMA 2020).")
    sub = p.add_subparsers(dest="comando", required=True)

    pi = sub.add_parser("init", help="cria o banco e semeia o protocolo inicial")
    pi.add_argument("--dir", default="./data")
    pi.add_argument("--revisor", default="principal")
    pi.set_defaults(func=cmd_init)

    ps = sub.add_parser("serve", help="inicia o servidor local")
    ps.add_argument("--dir", default="./data")
    ps.add_argument("--port", type=int, default=8765)
    ps.add_argument("--host", default="127.0.0.1")
    ps.add_argument("--revisor", default="principal")
    ps.add_argument("--no-browser", action="store_true")
    ps.set_defaults(func=cmd_serve)

    pr = sub.add_parser("restaurar", help="restaura um backup.zip")
    pr.add_argument("backup")
    pr.add_argument("--dir", default="./data")
    pr.add_argument("--forcar", action="store_true", help="sobrescreve um banco existente")
    pr.set_defaults(func=cmd_restaurar)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
