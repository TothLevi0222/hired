"""Honnan jönnek az állásértesítő e-mailek.

A terv szerint az állásfelderítő a felhasználó saját postafiókjából olvassa ki a
LinkedIn-állásértesítőket MCP-n keresztül. A demóhoz egy helyi „postafiók” van
(data/demo/inbox/*.eml), a Gmail-MCP-s forrás még nincs megírva.
"""

from __future__ import annotations

import email
import email.policy
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from . import config


@dataclass
class AlertEmail:
    sender: str
    subject: str
    body: str


class AlertSource(Protocol):
    name: str

    def fetch(self) -> list[AlertEmail]: ...


class FixtureInbox:
    """Demó-postafiók: .eml fájlok egy mappából."""

    name = "demó-postafiók"

    def __init__(self, folder: Path | None = None) -> None:
        self.folder = folder or config.DATA_DIR / "inbox"

    def fetch(self) -> list[AlertEmail]:
        mails = []
        for path in sorted(self.folder.glob("*.eml")):
            message = email.message_from_bytes(path.read_bytes(), policy=email.policy.default)
            body = message.get_body(preferencelist=("plain",))
            mails.append(
                AlertEmail(
                    sender=str(message.get("From", "")),
                    subject=str(message.get("Subject", "")),
                    body=body.get_content() if body else "",
                )
            )
        return mails


class GmailMcpInbox:
    """TODO: valódi postafiók olvasása Gmail MCP-szerveren keresztül.

    Terv: keresés `from:jobalerts-noreply@linkedin.com newer_than:7d` szűrővel, majd a
    találatok törzsének átadása az állásfelderítőnek. Ehhez kell egy elérhető Gmail
    MCP-szerver és a felhasználó OAuth-hozzájárulása – ez még nincs eldöntve / bekötve.
    """

    name = "Gmail (MCP)"

    def fetch(self) -> list[AlertEmail]:
        raise NotImplementedError("A Gmail MCP-forrás még nincs megírva – lásd README, Nyitott kérdések.")


def saved_posting(job_id: str) -> str | None:
    """A demóhoz elmentett teljes hirdetésszöveg.

    Az értesítő e-mail csak címet, céget és linket tartalmaz; a LinkedInről nem töltünk le
    semmit, ezért élesben a felhasználó másolja be a kiválasztott hirdetés szövegét.
    """
    if not job_id.isalnum():
        return None
    path = config.DATA_DIR / "postings" / f"{job_id}.md"
    return path.read_text(encoding="utf-8") if path.is_file() else None
