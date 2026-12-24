"""Cloudflare Worker + D1 세션 수신기(ink.bloub.app) — 정적 검사와 확장 zip 패키징."""

from __future__ import annotations

import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / "worker"
EXT = ROOT / "extension"
ZIP = WORKER / "public" / "ink.zip"


def testconfiguration() -> None:
    config = (WORKER / "wrangler.toml").read_text(encoding="utf-8")
    assert 'name = "ink"' in config
    assert 'main = "index.js"' in config
    assert 'binding = "DB"' in config
    assert 'binding = "ASSETS"' in config and 'directory = "./public"' in config
    assert "ADMIN" in config and "KEY" in config
    assert "ink.bloub.app" in config


def testschema() -> None:
    schema = (WORKER / "schema.sql").read_text(encoding="utf-8")
    for table in ("users", "tokens", "codes", "sessions"):
        assert f"CREATE TABLE IF NOT EXISTS {table}" in schema
    # 강제 동기화 요청 시각
    users = re.search(r"CREATE TABLE IF NOT EXISTS users \((.*?)\);", schema, re.S).group(1)
    assert "want TEXT" in users
    # 기기 토큰은 만료가 없다 — revoked 만 있다. 확장/에이전트 구분과 감지된 blog·nick
    tokens = re.search(r"CREATE TABLE IF NOT EXISTS tokens \((.*?)\);", schema, re.S).group(1)
    for column in ("id", "user", "device", "hash", "role", "blog", "nick", "created", "used", "revoked"):
        assert column in tokens
    assert "expires" not in tokens
    # 페어링 코드는 코드 숫자를 문자열로 둔다(앞자리 0 보존)
    codes = re.search(r"CREATE TABLE IF NOT EXISTS codes \((.*?)\);", schema, re.S).group(1)
    assert "code TEXT PRIMARY KEY" in codes and "expires TEXT NOT NULL" in codes and "used TEXT" in codes
    assert "blog TEXT" in codes and "nick TEXT" in codes
    # 세션은 유저·블로그당 하나, 암호문과 IV 만
    sessions = re.search(r"CREATE TABLE IF NOT EXISTS sessions \((.*?)\);", schema, re.S).group(1)
    assert "PRIMARY KEY (user, blog)" in sessions
    assert "blob TEXT NOT NULL" in sessions and "iv TEXT NOT NULL" in sessions
    assert "nick TEXT NOT NULL DEFAULT ''" in sessions
    assert "value" not in sessions
    # 0.3.0 → 0.4.0 운영 마이그레이션은 기존 행을 지우지 않는 ADD COLUMN 만
    migrate = (WORKER / "migrate-0.4.sql").read_text(encoding="utf-8")
    for column in ("users ADD COLUMN want", "tokens ADD COLUMN role", "tokens ADD COLUMN blog",
                   "tokens ADD COLUMN nick", "codes ADD COLUMN blog", "codes ADD COLUMN nick",
                   "sessions ADD COLUMN nick"):
        assert column in migrate
    assert "DROP" not in migrate.upper() and "DELETE" not in migrate.upper()


def testroutes() -> None:
    source = (WORKER / "index.js").read_text(encoding="utf-8")
    for route in ('"/health"', '\"/tokens\"', '\"/pair\"', '\"/pair/claim\"', '\"/session\"', '\"/download\"',
                  '\"/v1/session\"', '\"/v1/health\"', '\"/start\"', '\"/code\"', '\"/poll\"', '\"/stop\"'):
        assert route in source, route
    for idea in ("AES-GCM", "SHA-256", "NID_AUT", "NID_SES", "application/zip",
                 'attachment; filename="ink.zip"', "Content-Disposition", "github.com/deongdion/ink",
                 "refresh", 'source = "live"', 'source = "cache"', "want"):
        assert idea in source, idea
    assert "console.log" not in source  # 쿠키·토큰을 로그에 남기지 않는다
    assert "compare_digest" not in source
    assert "async function same(" in source  # 상수 시간 비교
    # 관리자 토큰으로 남의 세션을 읽는 경로(GET /session?user=)는 두지 않는다
    read = re.search(r"async function read\((.*?)\n\}", source, re.S).group(1)
    assert 'query.get("user")' not in read
    assert "guard(" not in read


def testpackage() -> None:
    run = subprocess.run(
        [sys.executable, str(WORKER / "pack.py"), "--check"],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    assert run.returncode == 0, run.stderr
    assert ZIP.is_file()
    with zipfile.ZipFile(ZIP) as archive:
        names = archive.namelist()
        assert "manifest.json" in names
        assert "background.js" in names and "popup.html" in names and "connect.js" in names
        assert "README.md" not in names  # 불필요 파일 제외
        assert all(not name.startswith(".") and "__pycache__" not in name for name in names)
        for name in names:
            assert (EXT / name).is_file(), name
        assert archive.read("manifest.json") == (EXT / "manifest.json").read_bytes()
        assert b'"version": "0.5.1"' in archive.read("manifest.json")


def testreadme() -> None:
    root = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "pickle" not in root.lower() and "피클" not in root
    assert not (ROOT / "docs").exists()  # 문서는 루트 README 하나
    assert "ink.bloub.app" in root and "https://ink.bloub.app/download" in root
    assert "session.claim" in root and "refresh=True" in root
    worker = (WORKER / "README.md").read_text(encoding="utf-8")
    for word in ("/pair/claim", "/download", "/start", "/code", "/poll", "refresh=1", "source"):
        assert word in worker, word
    assert "docs/pickle.md" not in worker and "docs/agent.md" not in worker
