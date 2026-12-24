"""한 번에 연결 — 6자리 코드 → 토큰 보관 → 최신 세션 저장 → 로그인 확인.

    session.connect("482913")   # 처음 한 번
    session.connect()           # 그다음부터 — 보관한 토큰으로 최신 세션을 다시 받는다

토큰은 세션 파일 옆 ``token`` 파일에 소유자만 읽게 둔다. 값은 돌려주지도 출력하지도 않는다.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from ..errors import DENIED, EXPIRED, MISSING
from . import meta, remote
from .check import verify
from .store import Error, Store, restrict

ASK = "사용자에게 Bloub Ink 팝업의 6자리 코드를 받아 session.connect('코드') 를 부르세요"


def where(store: Store) -> Path:
    return store.path.with_name(f"{store.path.stem}.token")


def keep(path: Path, token: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    handle = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(handle, "w", encoding="utf-8") as file:
        file.write(token)
    restrict(tmp)
    os.replace(tmp, path)


def connect(
    code: str | int | None = None,
    session: str | Path | None = None,
    *,
    refresh: bool = True,
    url: str = remote.BASE,
) -> dict[str, Any]:
    """세션을 쓸 수 있는 상태로 만든다 → ``{"id", "nick", "source", "updated", "expires", "path"}``.

    ``code`` 가 있으면 토큰으로 바꿔 보관하고, 없으면 보관한 토큰을 쓴다. 토큰이 없거나 폐기됐으면
    ``missing``/``denied``, 네이버 로그인이 풀렸으면 ``expired`` 로 멈춘다.
    """
    store = Store(session)
    path = where(store)
    if code is not None:
        token = str(remote.claim(str(code).strip(), url)["token"])
        keep(path, token)
    elif path.exists():
        token = path.read_text(encoding="utf-8").strip()
    else:
        raise Error(f"아직 연결하지 않았습니다 — {ASK}", code=MISSING, exitcode=1)
    try:
        info = remote.peek(url, token, refresh=refresh)
        state = remote.fetch(url, token)
    except Error as error:
        if error.code == DENIED:
            path.unlink(missing_ok=True)
            raise Error(f"연결이 해제됐습니다 — {ASK}", code=DENIED, exitcode=1) from error
        raise
    store.save(state)
    found = verify(state, path=str(store.path))
    if not found.get("signed"):
        raise Error("네이버 로그인이 풀렸습니다 — 사용자가 브라우저에서 다시 로그인한 뒤 session.connect() 를 다시 부르세요", code=EXPIRED, exitcode=1)
    if found.get("id"):
        meta.write(store.path, state, found["id"], found.get("nick"))
    return {
        "id": found.get("id"),
        "nick": found.get("nick"),
        "source": info["source"],
        "updated": info["updated"],
        "expires": info["expires"],
        "path": str(store.path),
    }
