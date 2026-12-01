"""Interjúfigyelő: felismerés, tényvédelem, átütemezés/lemondás, naptárfeed és végpontok."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from hired import config, interviews, server
from hired.agents import interview_finder as finder
from hired.llm import LLMError
from hired.mock_llm import MockLLM
from hired.models import InterviewExtract
from hired.sources import FixtureInbox, ImapInbox, InboxMail


@pytest.fixture(autouse=True)
def fast_mock(monkeypatch):
    monkeypatch.setattr(config, "MOCK_DELAY", 0)


def mail(body: str, subject: str = "Meghívó állásinterjúra", sender: str = "HR <hr@ceg.example.hu>",
         sent: str = "2026-11-25T10:00", message_id: str = "<m1@x>", calendar: str = "") -> InboxMail:
    return InboxMail(message_id, datetime.fromisoformat(sent), sender, subject, body, calendar)


class FixedLLM:
    """A modell helyett: mindig ugyanazt a kiolvasást adja, és számolja a hívásokat."""

    mode = "fake"

    def __init__(self, result: InterviewExtract | Exception) -> None:
        self.result = result
        self.calls = 0

    async def structured(self, **kwargs):
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return self.result.model_copy()


def demo_scan() -> interviews.InterviewStore:
    store = interviews.InterviewStore(None)
    inbox = FixtureInbox(config.DATA_DIR / "interview_inbox")
    asyncio.run(interviews.scan(store, inbox.fetch_recent, MockLLM()))
    return store


def test_demo_inbox_invite_reschedule_teams_and_ignored_mails():
    store = demo_scan()
    by_company = {item["company"]: item for item in store.visible()}
    assert set(by_company) == {"Kódműhely Kft.", "Lumen Freight Technologies Ltd.", "Számvető Analitika Zrt."}

    kodmuhely = by_company["Kódműhely Kft."]  # meghívó 12.03. 14:00–15:00, majd átütemezés 12.04. 10:30-ra
    assert kodmuhely["status"] == interviews.IN_CALENDAR
    assert (kodmuhely["start"], kodmuhely["end"]) == ("2026-12-04T10:30", "2026-12-04T11:30")  # a hossz megmaradt
    assert "2026-12-03 14:00" in kodmuhely["note"] and kodmuhely["sequence"] == 1
    assert kodmuhely["location"].startswith("1117 Budapest")

    lumen = by_company["Lumen Freight Technologies Ltd."]  # csatolt .ics, UTC 09:00 → budapesti 10:00
    assert lumen["source"] == "naptármeghívó"
    assert (lumen["start"], lumen["end"]) == ("2026-12-08T10:00", "2026-12-08T10:45")
    assert lumen["online_link"].startswith("https://teams.microsoft.com/")

    choose = by_company["Számvető Analitika Zrt."]  # időpontot kell választani: nem kerül a naptárba
    assert choose["status"] == interviews.CHOOSE and choose["start"] == ""

    feed = interviews.to_ics([item for item in store.visible() if interviews.in_feed(item)])
    assert feed.count("BEGIN:VEVENT") == 2  # az elutasítás és a hírlevél (webinárium) kimaradt


def test_model_time_not_in_mail_is_not_put_into_calendar():
    letter = mail("Kedves Jelölt! Meghívjuk interjúra: 2026. december 3. (csütörtök) 14:00 órakor.")
    invented_time = InterviewExtract(kind="meghivo", company="Cég Kft.", date="2026-12-03", time="15:00",
                                     evidence="Meghívjuk interjúra: 2026. december 3. (csütörtök) 14:00 órakor.")
    store = interviews.InterviewStore(None)
    item = interviews.apply(store, letter, invented_time, None)
    assert item["status"] == interviews.TO_CHECK and "óra" in item["note"]
    assert not interviews.in_feed(item)

    paraphrase = invented_time.model_copy(update={"time": "14:00", "evidence": "Interjú december 3-án 14 órakor"})
    assert "szó szerint" in finder.check(paraphrase, letter)
    wrong_day = invented_time.model_copy(update={"date": "2026-12-04", "time": "14:00"})
    assert "dátum" in finder.check(wrong_day, letter)
    assert finder.check(invented_time.model_copy(update={"time": "14:00"}), letter) == ""


def test_relative_weekday_is_resolved_from_the_mail_date():
    # 2026-11-25 szerda; „jövő kedden” = 2026-12-01
    letter = mail("Szeretnénk, ha jövő kedden du. 2 órakor bejönne egy személyes interjúra.")
    extract = InterviewExtract(kind="meghivo", date="2026-12-01", time="14:00",
                               evidence="jövő kedden du. 2 órakor bejönne egy személyes interjúra")
    assert finder.check(extract, letter) == ""
    assert finder.check(extract.model_copy(update={"date": "2026-12-02"}), letter) != ""


def test_cancellation_marks_event_cancelled_in_feed():
    store = interviews.InterviewStore(None)
    invite = mail("Meghívjuk interjúra 2026. december 3-án 14:00-kor.")
    interviews.apply(store, invite, InterviewExtract(kind="meghivo", company="Cég Kft.", date="2026-12-03", time="14:00",
                                                     evidence="Meghívjuk interjúra 2026. december 3-án 14:00-kor."), None)
    cancel = mail("Sajnos a holnapi interjút le kell mondanunk.", subject="Interjú lemondása", message_id="<m2@x>")
    item = interviews.apply(store, cancel, InterviewExtract(kind="lemondas", company="Cég"), None)
    assert item["status"] == interviews.CANCELLED and item["sequence"] == 1
    feed = interviews.to_ics([i for i in store.visible() if interviews.in_feed(i)])
    assert "STATUS:CANCELLED" in feed and "LEMONDVA" in feed and "VALARM" not in feed


def test_job_alerts_are_not_interview_candidates():
    alert = mail("Új állás: interjú nélküli felvétel", sender="LinkedIn <jobalerts-noreply@linkedin.com>")
    assert not finder.looks_like_interview(alert)
    assert finder.looks_like_interview(mail("Invitation to an interview on Monday"))
    assert not finder.looks_like_interview(mail("Számla a havi előfizetésről", subject="Számla"))


def test_seen_mails_are_not_sent_to_the_model_twice_and_store_persists(tmp_path):
    path = tmp_path / "interjuk.json"
    letter = mail("Meghívjuk interjúra 2026. december 3-án 14:00-kor.")
    llm = FixedLLM(InterviewExtract(kind="meghivo", company="Cég Kft.", date="2026-12-03", time="14:00",
                                    evidence="Meghívjuk interjúra 2026. december 3-án 14:00-kor."))
    store = interviews.InterviewStore(path)
    asyncio.run(interviews.scan(store, lambda: [letter], llm))
    asyncio.run(interviews.scan(store, lambda: [letter], llm))
    assert llm.calls == 1
    reloaded = interviews.InterviewStore(path)
    assert [item["start"] for item in reloaded.items] == ["2026-12-03T14:00"] and letter.message_id in reloaded.seen


def test_model_error_leaves_mail_for_next_scan():
    store = interviews.InterviewStore(None)
    letter = mail("Meghívjuk interjúra 2026. december 3-án 14:00-kor.")
    asyncio.run(interviews.scan(store, lambda: [letter], FixedLLM(LLMError("nincs hálózat"))))
    assert store.items == [] and letter.message_id not in store.seen and "később" in store.last_error


def test_links_must_come_from_the_mail():
    letter = mail("Csatlakozás: https://zoom.us/j/123 – interjú")
    assert finder.safe_link("https://zoom.us/j/123", letter) == "https://zoom.us/j/123"
    assert finder.safe_link("https://evil.example/x", letter) == ""
    assert finder.safe_link("javascript:alert(1)", letter) == ""


def test_ics_is_folded_escaped_and_uses_budapest_time():
    item = {
        "id": "abc", "status": interviews.IN_CALENDAR, "company": "Árvíztűrő Tükörfúrógép Kft.", "position": "Fejlesztő; senior, backend",
        "start": "2026-12-03T14:00", "end": "2026-12-03T15:00", "location": "Budapest, Fő utca 1.", "online_link": "",
        "contact": "HR", "evidence": "x " * 80, "subject": "Meghívó", "sequence": 2,
    }
    feed = interviews.to_ics([item])
    assert feed.endswith("\r\n") and "\n" not in feed.replace("\r\n", "")
    assert all(len(line.encode("utf-8")) <= 75 for line in feed.split("\r\n"))
    unfolded = feed.replace("\r\n ", "")
    assert "DTSTART;TZID=Europe/Budapest:20261203T140000" in unfolded and "SEQUENCE:2" in unfolded
    assert "Fejlesztő\\; senior\\, backend" in unfolded and "LOCATION:Budapest\\, Fő utca 1." in unfolded
    assert "dates=20261203T140000%2F20261203T150000" in interviews.google_link(item)


def test_budapest_daylight_saving():
    assert finder.to_budapest(datetime(2026, 7, 1, 12, tzinfo=timezone.utc)) == datetime(2026, 7, 1, 14)
    assert finder.to_budapest(datetime(2026, 12, 8, 9, tzinfo=timezone.utc)) == datetime(2026, 12, 8, 10)


class FakeImap:
    def __init__(self, raw: bytes) -> None:
        self.raw, self.readonly, self.criteria, self.spec = raw, None, None, None

    def login(self, user, password):
        return "OK", []

    def select(self, mailbox, readonly=False):
        self.readonly = readonly
        return "OK", [b"1"]

    def search(self, charset, *criteria):
        self.criteria = criteria
        return "OK", [b"1"]

    def fetch(self, message_id, spec):
        self.spec = spec
        return "OK", [(b"1 (BODY[] {100}", self.raw), b")"]

    def logout(self):
        pass


def test_imap_recent_mails_are_read_only_from_any_sender():
    raw = (FixtureInbox(config.DATA_DIR / "interview_inbox").folder / "03_teams_meghivo_lumen.eml").read_bytes()
    fake = FakeImap(raw)
    mails = ImapInbox("valaki@gmail.com", "jelszo", connect=lambda host: fake).fetch_recent(days=7)
    assert fake.readonly is True and "PEEK" in fake.spec and fake.criteria[0] == "SINCE"
    assert mails[0].calendar.startswith("BEGIN:VCALENDAR") and mails[0].sent is not None


def test_interview_endpoints(monkeypatch):
    monkeypatch.setattr(server, "llm", MockLLM())
    monkeypatch.setattr(server, "demo_interviews", interviews.InterviewStore(None))
    monkeypatch.setattr(server, "mailbox", None)
    client = TestClient(server.app)

    assert client.post("/api/interviews/scan", json={"source": "mailbox"}).status_code == 422
    foreign = client.post("/api/interviews/scan", json={"source": "demo"}, headers={"Origin": "https://evil.example"})
    assert foreign.status_code == 403

    data = client.post("/api/interviews/scan", json={"source": "demo"}).json()
    assert data["ok"] and data["checked"] == 6 and len(data["items"]) == 3
    lumen = next(item for item in data["items"] if item["company"].startswith("Lumen"))
    assert lumen["google_url"].startswith("https://calendar.google.com/") and "message_id" not in lumen

    feed = client.get("/api/interviews.ics?source=demo")
    assert feed.headers["content-type"].startswith("text/calendar") and feed.text.count("BEGIN:VEVENT") == 2
    single = client.get(f"/api/interviews/{lumen['id']}.ics?source=demo")
    assert single.status_code == 200 and single.text.count("BEGIN:VEVENT") == 1

    after = client.post(f"/api/interviews/{lumen['id']}/dismiss", json={"source": "demo"}).json()
    assert all(item["id"] != lumen["id"] for item in after["items"])
    assert client.get("/api/interviews.ics?source=demo").text.count("BEGIN:VEVENT") == 1
    assert client.post("/api/interviews/nincs/confirm", json={"source": "demo"}).status_code == 404


# --- adatkezelési hozzájárulás --------------------------------------------------------------

class LiveLikeLLM(MockLLM):
    """Éles szolgáltatónak látszó modell (a hozzájárulás címzettjének változásához)."""

    mode = "api"
    label = "OpenAI"
    base_url = "https://api.openai.com/v1"


@pytest.fixture
def consent_server(monkeypatch, tmp_path):
    raw = (config.DATA_DIR / "interview_inbox" / "01_meghivo_kodmuhely.eml").read_bytes()
    real_init = ImapInbox.__init__

    def init(self, address, password, host="", **kwargs):
        real_init(self, address, password, host, connect=lambda h: FakeImap(raw))

    monkeypatch.setattr(ImapInbox, "__init__", init)
    monkeypatch.setattr(config, "ROOT", tmp_path)  # a .env-írás ne a valódi fájlba menjen
    monkeypatch.setattr(server, "llm", MockLLM())
    monkeypatch.setattr(server, "mailbox", ImapInbox("valaki@gmail.com", "jelszo"))
    monkeypatch.setattr(server, "interview_store", interviews.InterviewStore(tmp_path / "interjuk.json"))
    monkeypatch.setattr(server, "interview_consent", interviews.Consent(tmp_path / "hozzajarulas.json"))
    kicks = []
    monkeypatch.setattr(server, "_kick_interview_scan", lambda: kicks.append(1))
    return TestClient(server.app), tmp_path, kicks


def test_own_mailbox_is_not_read_without_consent(consent_server):
    client, tmp_path, kicks = consent_server
    state = client.get("/api/interviews").json()
    assert state["consent"]["required"] and not state["consent"]["granted"]
    assert server._mailbox_fetch() is None  # a háttérfigyelő sem olvas
    assert client.post("/api/interviews/scan", json={"source": "mailbox"}).status_code == 409
    assert client.post("/api/interviews/consent", json={"grant": True},
                       headers={"Origin": "https://evil.example"}).status_code == 403
    assert not (tmp_path / "hozzajarulas.json").exists()

    granted = client.post("/api/interviews/consent", json={"grant": True}).json()
    assert granted["consent"]["granted"] and granted["consent"]["recipient"] == "" and kicks == [1]
    record = server.interview_consent.record
    assert record["address"] == "valaki@gmail.com" and record["recipient"] == "mock"
    scanned = client.post("/api/interviews/scan", json={"source": "mailbox"}).json()
    assert scanned["ok"] and scanned["items"][0]["company"] == "Kódműhely Kft."


def test_consent_lapses_when_model_provider_or_mailbox_changes(consent_server, monkeypatch):
    client, _, _ = consent_server
    client.post("/api/interviews/consent", json={"grant": True})
    monkeypatch.setattr(server, "llm", LiveLikeLLM())
    state = client.get("/api/interviews").json()["consent"]
    assert not state["granted"] and state["outdated"] and state["recipient"] == "OpenAI (api.openai.com)"
    assert server._mailbox_fetch() is None

    client.post("/api/interviews/consent", json={"grant": True})
    assert server._consented()
    monkeypatch.setattr(server, "mailbox", ImapInbox("masik@gmail.com", "jelszo"))
    assert not server._consented() and server._mailbox_fetch() is None


def test_revoking_stops_reading_and_can_delete_stored_data(consent_server):
    client, tmp_path, _ = consent_server
    client.post("/api/interviews/consent", json={"grant": True})
    fetch = server._mailbox_fetch()
    client.post("/api/interviews/scan", json={"source": "mailbox"})
    assert (tmp_path / "interjuk.json").exists() and server.interview_store.items

    kept = client.post("/api/interviews/consent", json={"grant": False}).json()
    assert not kept["consent"]["granted"] and len(kept["items"]) == 1  # adatok maradnak, ha nem kérte a törlést
    assert fetch() == []  # egy korábban elindult átnézés sem olvas már

    client.post("/api/interviews/consent", json={"grant": True})
    cleared = client.post("/api/interviews/consent", json={"grant": False, "delete_data": True}).json()
    assert cleared["items"] == [] and not (tmp_path / "interjuk.json").exists()
    assert not (tmp_path / "hozzajarulas.json").exists()


def test_consent_can_come_first_and_binds_to_the_next_mailbox(consent_server, monkeypatch):
    client, _, kicks = consent_server
    monkeypatch.setattr(server, "mailbox", None)
    pending = client.post("/api/interviews/consent", json={"grant": True}).json()["consent"]
    assert pending["pending"] and not server.interview_consent.record and kicks == []
    result = client.post("/api/settings/mailbox", json={"address": "valaki@gmail.com", "password": "jelszo"}).json()
    assert result["ok"] and server._consented() and kicks == [1]
    assert server.interview_consent.record["address"] == "valaki@gmail.com"
