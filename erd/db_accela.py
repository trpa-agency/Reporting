"""Read-only SQLAlchemy engine for the Accela permit-system SQL Server database.

Pattern mirrors `db_corral.py`. Windows Authentication is preferred (ACCELA_USER
and ACCELA_PASSWORD left unset); falls back to SQL auth if those env vars are
present. No INSERT/UPDATE/DELETE paths are exposed - engine is set to
read-only and ApplicationIntent=ReadOnly on the connection string.

Required env vars (in .env at repo root):
  ACCELA_SERVER    e.g. accela-prod-sql or a fully qualified host
  ACCELA_DATABASE  the Accela Civic Platform database name

Optional (SQL auth fallback):
  ACCELA_USER
  ACCELA_PASSWORD
"""
from __future__ import annotations

import os
import urllib.parse
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import MetaData, create_engine
from sqlalchemy.engine import Engine

_REPO_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(_REPO_ROOT / ".env")


def _build_url() -> str:
    server = os.environ.get("ACCELA_SERVER", "")
    database = os.environ.get("ACCELA_DATABASE", "")
    user = os.environ.get("ACCELA_USER")
    password = os.environ.get("ACCELA_PASSWORD")
    if not server or not database:
        raise RuntimeError(
            "ACCELA_SERVER and ACCELA_DATABASE must be set in .env. "
            "See .env.example for the template."
        )
    odbc_parts = [
        "DRIVER={ODBC Driver 17 for SQL Server}",
        f"SERVER={server}",
        f"DATABASE={database}",
        "ApplicationIntent=ReadOnly",
    ]
    if user and password:
        odbc_parts.append(f"UID={user}")
        odbc_parts.append(f"PWD={password}")
    else:
        odbc_parts.append("Trusted_Connection=yes")
    odbc = ";".join(odbc_parts) + ";"
    return "mssql+pyodbc:///?odbc_connect=" + urllib.parse.quote_plus(odbc)


def get_engine() -> Engine:
    return create_engine(
        _build_url(),
        isolation_level="AUTOCOMMIT",
        pool_pre_ping=True,
    ).execution_options(readonly=True)


def reflect_metadata(engine: Engine | None = None) -> MetaData:
    engine = engine or get_engine()
    md = MetaData()
    md.reflect(bind=engine, views=True)
    return md
