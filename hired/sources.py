"""Honnan jönnek az állásértesítő e-mailek.

Két forrás van: a demóhoz egy helyi „postafiók” (data/demo/inbox/*.eml), élesben pedig a
felhasználó saját postafiókja IMAP-on (Gmail, Outlook…), csak olvasásra. (Gmail-MCP helyett
IMAP: ahhoz minden felhasználónak saját Google Cloud OAuth-alkalmazás kellene; az IMAP-hoz
elég egy alkalmazásjelszó.)
"""

from __future__ import annotations

import email
import email.policy
import hashlib
import html
import imaplib
import re
from datetime import date, datetime, timedelta
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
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


@dataclass
class InboxMail:
    """Egy tetszőleges levél az interjúfigyelőnek: a meghívó bárkitől jöhet, nem csak a LinkedIntől."""

    message_id: str  # Message-ID (vagy a nyers levél kivonata): ezzel nem dolgozzuk fel kétszer
    sent: datetime | None  # a levél dátuma: ehhez képest értjük a „jövő kedden” típusú időpontokat
    sender: str
    subject: str
    body: str
    calendar: str = ""  # a csatolt naptármeghívó (text/calendar, .ics) szövege, ha van


def parse_mail(raw: bytes) -> InboxMail:
    message = email.message_from_bytes(raw, policy=email.policy.default)
    try:
        sent = parsedate_to_datetime(str(message.get("Date"))) if message.get("Date") else None
    except (TypeError, ValueError):
        sent = None
    calendar = ""
    for part in message.walk():
        if part.get_content_type() == "text/calendar" or str(part.get_filename() or "").lower().endswith(".ics"):
            try:
                content = part.get_content()
            except (LookupError, ValueError, KeyError):
                continue
            calendar = content.decode("utf-8", "replace") if isinstance(content, bytes) else str(content)
            break
    message_id = str(message.get("Message-ID", "")).strip() or "sha1:" + hashlib.sha1(raw).hexdigest()
    return InboxMail(
        message_id=message_id[:300],
        sent=sent,
        sender=str(message.get("From", "")),
        subject=str(message.get("Subject", "")),
        body=_text_of(message),
        calendar=calendar[:20000],
    )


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

    def fetch_recent(self) -> list[InboxMail]:
        """A mappa összes levele (az interjúfigyelő demójához)."""
        return [parse_mail(path.read_bytes()) for path in sorted(self.folder.glob("*.eml"))]


class MailboxError(RuntimeError):
    """A postafiók nem olvasható (rossz jelszó, nincs hálózat) – érthető üzenettel."""


# Ismert szolgáltatók IMAP-címe az e-mail-cím domainje szerint.
_IMAP_HOSTS = {
    "gmail.com": "imap.gmail.com",
    "googlemail.com": "imap.gmail.com",
    "outlook.com": "outlook.office365.com",
    "hotmail.com": "outlook.office365.com",
    "live.com": "outlook.office365.com",
    "freemail.hu": "imap.freemail.hu",
    "citromail.hu": "imap.citromail.hu",
    "yahoo.com": "imap.mail.yahoo.com",
    "icloud.com": "imap.mail.me.com",
}
_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
_TAG = re.compile(r"<[^>]+>")


def imap_host_for(address: str) -> str:
    domain = address.rsplit("@", 1)[-1].strip().lower()
    return _IMAP_HOSTS.get(domain, f"imap.{domain}" if domain else "")


def _imap_date(day: date) -> str:  # az IMAP angol hónapneveket vár, a gép nyelvétől függetlenül
    return f"{day.day:02d}-{_MONTHS[day.month - 1]}-{day.year}"


def _text_of(message) -> str:
    body = message.get_body(preferencelist=("plain", "html"))
    if body is None:
        return ""
    text = body.get_content()
    if body.get_content_type() == "text/html":
        text = html.unescape(_TAG.sub(" ", re.sub(r"(?is)<(script|style).*?</\1>", " ", text)))
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()[:8000]


class ImapInbox:
    """A felhasználó saját postafiókja (Gmail, Outlook…) IMAP-on, CSAK OLVASÁSRA.

    Csak az állásértesítő-feladók leveleit keresi (alapból a LinkedIn-értesítőket) az utolsó
    néhány napból; a leveleket nem jelöli olvasottnak, nem töröl és nem küld semmit. Gmailnél
    „alkalmazásjelszó” kell (Google-fiók → Biztonság → Alkalmazásjelszavak), nem a fiók jelszava.
    """

    name = "saját postafiók"

    def __init__(
        self,
        address: str,
        password: str,
        host: str = "",
        *,
        senders: list[str] | None = None,
        days: int | None = None,
        max_mails: int = 25,
        connect=None,
    ) -> None:
        self.address = address.strip()
        self.password = password.replace(" ", "").strip()  # a Google szóközökkel mutatja az alkalmazásjelszót
        self.host = (host.strip() or imap_host_for(self.address))
        self.senders = senders or config.MAIL_SENDERS
        self.days = days or config.MAIL_DAYS
        self.max_mails = max_mails
        self._connect = connect or (lambda host: imaplib.IMAP4_SSL(host, 993, timeout=20))
        self.name = f"saját postafiók ({self.address})"

    def fetch(self) -> list[AlertEmail]:
        """Az állásértesítők (a beállított feladóktól) az utolsó néhány napból."""

        def search(connection, since: str) -> set[bytes]:
            ids: set[bytes] = set()
            for sender in self.senders:
                status, data = connection.search(None, "FROM", f'"{sender}"', "SINCE", since)
                if status == "OK" and data and data[0]:
                    ids.update(data[0].split())
            return ids

        mails = []
        for raw in self._read(search, self.days, self.max_mails):
            message = email.message_from_bytes(raw, policy=email.policy.default)
            mails.append(AlertEmail(str(message.get("From", "")), str(message.get("Subject", "")), _text_of(message)))
        return mails

    def fetch_recent(self, days: int = 14, max_mails: int = 150) -> list[InboxMail]:
        """Az utolsó napok összes levele (feladótól függetlenül) az interjúfigyelőnek, csak olvasásra.
        Hogy van-e benne interjú, azt helyben szűrjük: így ékezetes kulcsszóra sem kell IMAP-keresés."""

        def search(connection, since: str) -> set[bytes]:
            status, data = connection.search(None, "SINCE", since)
            return set(data[0].split()) if status == "OK" and data and data[0] else set()

        return [parse_mail(raw) for raw in self._read(search, days, max_mails)]

    def _read(self, search, days: int, max_mails: int) -> list[bytes]:
        """Belépés, beérkezett levelek csak olvasásra, keresés; a legújabb levelek nyers alakja."""
        if not self.address or not self.password or not self.host:
            raise MailboxError("Add meg az e-mail-címet és az alkalmazásjelszót.")
        try:
            connection = self._connect(self.host)
        except (OSError, imaplib.IMAP4.error) as exc:
            raise MailboxError(f"Nem érem el a postafiókot ({self.host}) – van internet, és jó a cím?") from exc
        try:
            try:
                connection.login(self.address, self.password)
            except imaplib.IMAP4.error as exc:
                raise MailboxError(
                    "A postafiók nem fogadta el a belépést. Gmailnél alkalmazásjelszó kell (nem a fiók jelszava), "
                    "és az IMAP legyen engedélyezve."
                ) from exc
            connection.select("INBOX", readonly=True)  # csak olvasás: semmi nem lesz olvasottnak jelölve
            since = _imap_date(date.today() - timedelta(days=days))
            newest = sorted(search(connection, since), key=int, reverse=True)[:max_mails]
            raws: list[bytes] = []
            for message_id in newest:
                status, data = connection.fetch(message_id, "(BODY.PEEK[])")
                raw = next((part[1] for part in data or [] if isinstance(part, tuple)), None)
                if status == "OK" and raw:
                    raws.append(raw)
            return raws
        except MailboxError:
            raise
        except (OSError, imaplib.IMAP4.error) as exc:
            raise MailboxError(f"Hiba a postafiók olvasása közben ({self.host}): {exc}") from exc
        finally:
            try:
                connection.logout()
            except Exception:
                pass


def saved_posting(job_id: str) -> str | None:
    """A demóhoz elmentett teljes hirdetésszöveg.

    Az értesítő e-mail csak címet, céget és linket tartalmaz; a LinkedInről nem töltünk le
    semmit, ezért élesben a felhasználó másolja be a kiválasztott hirdetés szövegét.
    """
    if not job_id.isalnum():
        return None
    path = config.DATA_DIR / "postings" / f"{job_id}.md"
    return path.read_text(encoding="utf-8") if path.is_file() else None
