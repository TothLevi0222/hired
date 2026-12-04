"""Az ügynökök közti adatszerkezetek.

Ezek egyben a modell strukturált kimenetének sémái is, ezért nincs bennük
számszerű megkötés (min/max) – a pontszámokat a kód vágja a megfelelő sávba.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Level = Literal["gyakornok", "junior", "medior", "senior"]
Language = Literal["hu", "en"]


# --- Állásfelderítő -------------------------------------------------------

class JobLead(BaseModel):
    """Egy hirdetés, ahogy a LinkedIn-értesítő e-mailben szerepel."""

    id: str = ""
    title: str
    company: str
    location: str
    url: str
    # Webes keresésnél: távmunkában is végezhető-e, és ha a helyszín eltér a szűrőtől, miért maradt bent.
    remote: bool = False
    location_note: str = ""


class JobLeadList(BaseModel):
    jobs: list[JobLead]


# --- Interjúfigyelő -------------------------------------------------------

InterviewKind = Literal["meghivo", "idopontvalasztas", "atutemezes", "lemondas", "egyeb"]


class InterviewExtract(BaseModel):
    """Egy levélből kiolvasott állásinterjú-időpont (ahogy a levélben áll)."""

    kind: InterviewKind
    company: str = ""
    position: str = ""
    date: str = ""  # ÉÉÉÉ-HH-NN
    time: str = ""  # ÓÓ:PP, helyi idő
    duration_minutes: int = 0
    location: str = ""
    online_link: str = ""
    contact: str = ""
    # A levél szó szerinti mondata, amelyben a dátum és az időpont áll (a kódszintű ellenőrzéshez).
    evidence: str = ""


class SearchFilters(BaseModel):
    """A keresés szűkítése: hol, milyen munkavégzéssel, hány órában."""

    region: str = ""  # megye vagy Budapest (Profession.hu-azonosító, pl. "csongrad-csanad")
    city: str = ""  # település; a hirdetés helyszíne alapján szűrünk
    work_mode: Literal["", "onsite", "hybrid", "remote"] = ""  # bejárós / mindkettő / online
    hours: Literal["", "full", "part"] = ""  # teljes (heti 40 óra) / részmunkaidő (heti 20–30 óra)

    def describe(self, region_label: str = "") -> str:
        parts = []
        if region_label or self.region:
            parts.append(f"megye/régió: {region_label or self.region}")
        if self.city.strip():
            parts.append(f"település: {self.city.strip()}")
        parts.append(
            {
                "onsite": "munkavégzés: bejárós, a munkahelyen (nem távmunka)",
                "hybrid": "munkavégzés: hibrid – részben bejárós, részben home office",
                "remote": "munkavégzés: teljesen online / távmunka",
            }.get(self.work_mode, "")
        )
        parts.append(
            {
                "full": "munkaidő: teljes munkaidő (heti 40 óra)",
                "part": "munkaidő: részmunkaidő (heti kb. 20–30 óra)",
            }.get(self.hours, "")
        )
        return "; ".join(part for part in parts if part)


class BrowsedJob(BaseModel):
    """Egy hirdetés egy weboldal találati listájáról; a link az oldal számozott linkjeire mutat."""

    title: str
    company: str
    location: str
    link_index: int
    # Hamis, ha a listán látható adatok egyértelműen ellentmondanak a keresési szűrőknek.
    matches_filters: bool = True
    # Igaz, ha a listán látszik, hogy (részben) távmunkában / home office-ban is végezhető.
    remote: bool = False


class RegionGuess(BaseModel):
    """Egy település megyéje (Profession.hu-régióazonosító), vagy üres, ha nem ismert."""

    region: str
    city: str = ""  # a település helyes neve (elírásnál a javított alak)


class SearchKeyword(BaseModel):
    """Keresőszó az önéletrajzból, ha a felhasználó nem adott meg sajátot."""

    keyword: str
    reason: str = ""
    # Legfeljebb két rokon keresőszó (szinonima, tágabb megnevezés): a Profession.hu pontos
    # egyezést keres, egy szó eltérés is más találatokat ad.
    alternatives: list[str] = []


class BrowseStep(BaseModel):
    """A böngészőügynök döntése egy oldalon: mit talált, és merre menjen tovább."""

    jobs: list[BrowsedJob]
    next_link_index: int  # 0 = nincs több oldal, amit érdemes megnyitni
    note: str


class PostingPage(BaseModel):
    """Egy hirdetés oldala, megtisztítva a menüktől, sütisávoktól, ajánlóktól."""

    is_job_posting: bool
    title: str
    company: str
    location: str
    posting_markdown: str


class QuickScore(BaseModel):
    job_id: str
    score: int  # 0–100
    reason: str


class QuickScoreList(BaseModel):
    scores: list[QuickScore]


# --- Hirdetéselemző -------------------------------------------------------

class Requirement(BaseModel):
    id: str = ""
    text: str
    kind: Literal["kotelezo", "elony"]


class JobAnalysis(BaseModel):
    title: str
    company: str
    level: Level
    language: Language
    requirements: list[Requirement]
    keywords: list[str]


# --- Illesztő -------------------------------------------------------------

class MatchRow(BaseModel):
    requirement_id: str
    status: Literal["bizonyitek", "reszleges", "hianyzik"]
    evidence: str  # szó szerinti idézet az önéletrajzból, vagy üres
    suggestion: str


class MatchTable(BaseModel):
    rows: list[MatchRow]
    summary: str


# --- Író ------------------------------------------------------------------

class RemovedItem(BaseModel):
    """Az eredeti önéletrajz egy eleme, ami nem került be az igazított változatba."""

    text: str  # az eredeti önéletrajz szövege, szó szerint
    reason: str


class Draft(BaseModel):
    cv_markdown: str
    cover_letter_markdown: str
    change_notes: str
    # Amit az író kihagyott az eredetiből – csak a hirdetéshez semmilyen módon nem kapcsolódó elem
    # maradhat ki, és mindegyikhez indoklás kell.
    removed_items: list[RemovedItem] = []


# --- Tényellenőr ----------------------------------------------------------

class Claim(BaseModel):
    text: str
    where: Literal["cv", "level"]
    reason: str
    # Az igazolható, enyhített változat, amire a text-et cserélni kell; üres = törlés.
    replacement: str = ""


class FactCheck(BaseModel):
    unsupported: list[Claim]
    # Régi formátum (a mock még használja): a teljes megtisztított szövegek. A modell már nem
    # küldi vissza a teljes tervezetet (túllépte a kimeneti korlátot), csak a cseréket (Claim.replacement).
    cleaned_cv_markdown: str = ""
    cleaned_cover_letter_markdown: str = ""
    # Az eredeti önéletrajz azon elemei, amik kimaradtak, pedig kapcsolódnak a hirdetéshez
    # (készség, projekt, tapasztalat, végzettség, nyelv) – ezeket az írónak vissza kell tennie.
    wrongly_removed: list[RemovedItem] = []


# --- HR-kritikus ----------------------------------------------------------

class CriterionScore(BaseModel):
    criterion: str
    score: int  # 1–10
    reasoning: str


class Review(BaseModel):
    criteria: list[CriterionScore]
    summary: str
    improvements: list[str]


# --- Önéletrajz-interjú (chatbot) ---------------------------------------------


class CvChatTurn(BaseModel):
    """Az önéletrajz-interjú egy köre: a bot válasza és a teljes, frissített önéletrajz-vázlat."""

    reply: str  # a következő kérdés (vagy visszakérdezés), a felhasználónak
    topic: str  # melyik témáról szól a kérdés (cv_interviewer.TOPICS azonosítója, vagy "kesz")
    cv_markdown: str  # az eddigi válaszokból összeállított teljes önéletrajz
    done: bool = False
    cv_data: dict = Field(default_factory=dict)  # a strukturált önéletrajz (CvData), a böngésző visszaküldi


class CvItem(BaseModel):
    """Egy tétel: munkahely, tanulmány, projekt, készségcsoport, nyelv vagy egyéb. A src a felhasználó
    azon üzeneteinek sorszáma (1-től), amelyekből a tétel adatai származnak."""

    title: str = ""  # pozíció, szak/végzettség, projekt neve, nyelv, készségcsoport neve
    org: str = ""  # cég, intézmény
    place: str = ""
    start: str = ""
    end: str = ""  # „jelenleg” is lehet
    level: str = ""  # nyelvnél: szint, nyelvvizsga
    bullets: list[str] = Field(default_factory=list)  # feladatok, eredmények; készségeknél a készségek
    src: list[int] = Field(default_factory=list)


class CvData(BaseModel):
    """A strukturált önéletrajz. A megjelenítést a kód végzi (determinisztikusan), nem a modell."""

    name: str = ""
    name_src: list[int] = Field(default_factory=list)
    contacts: list[str] = Field(default_factory=list)  # e-mail, telefon, város, link – külön elemekként
    contacts_src: list[int] = Field(default_factory=list)
    summary: str = ""  # szakmai összefoglaló (a célpozícióból és a felhasználó tényeiből)
    summary_src: list[int] = Field(default_factory=list)
    education: list[CvItem] = Field(default_factory=list)
    experience: list[CvItem] = Field(default_factory=list)
    projects: list[CvItem] = Field(default_factory=list)
    skills: list[CvItem] = Field(default_factory=list)
    languages: list[CvItem] = Field(default_factory=list)
    other: list[CvItem] = Field(default_factory=list)


class CvChatModelTurn(BaseModel):
    """A modell válasza egy interjúkörben: a kérdés és a strukturált önéletrajz."""

    reply: str
    topic: str
    cv: CvData = Field(default_factory=CvData)
    done: bool = False
