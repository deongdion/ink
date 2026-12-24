"""id 발급 — 스마트에디터 ONE(SE) 문서가 쓰는 두 가지 id.

* 블럭·문단·글자 노드 id: ``SE-<uuid4>``. 편집기가 받아들이는 모양 그대로다.
* 문서 id: epoch(ms)를 크록포드 base32 10자리로 적고 무작위 16자리를 붙인다
  (``extension/src/naver/publish-form.ts`` 의 ``documentId()`` 와 같은 규칙).

무작위 값이라 테스트에서는 모양만 본다. 순서가 정해진 id 가 필요하면
:class:`IdSerial` 을 만들어 ``next()`` 로 받아 쓴다(템플릿 → 빈 문서가 그렇게 한다).
"""

from __future__ import annotations

import time
import uuid
from itertools import count
from typing import Iterator

ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def seid(prefix: str = "SE") -> str:
    """``SE-<uuid4>`` — 블럭 하나에 붙는 새 id."""
    return f"{prefix}-{uuid.uuid4()}"


def documentid(nowms: int | None = None) -> str:
    """문서 id — epoch(ms) base32 10자리 + 무작위 16자리."""
    ms = int(time.time() * 1000) if nowms is None else int(nowms)
    stamp = ""
    for unused in range(10):
        stamp = ALPHABET[ms % 32] + stamp
        ms //= 32
    tail = "".join(ALPHABET[uuid.uuid4().int % 32] for unused in range(16))
    return stamp + tail


class IdSerial:
    """``SE-<prefix>-1``, ``SE-<prefix>-2`` … 처럼 차례대로 붙이는 id 발급기.

    템플릿이 만드는 빈 문서와 채우기가 만드는 블럭이 같은 번호를 쓰도록
    한 문서 안에서 하나만 만들어 넘긴다.
    """

    def __init__(self) -> None:
        self.counter = count(1)

    def __call__(self, prefix: str) -> str:
        return f"SE-{prefix}-{next(self.counter)}"

    def many(self, prefix: str) -> Iterator[str]:
        while True:
            yield self(prefix)
