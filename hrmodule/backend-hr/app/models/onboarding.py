import uuid
import secrets
from datetime import datetime

from sqlalchemy import Text, DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.database import Base


def gen_uuid() -> str:
    return str(uuid.uuid4())


def gen_token() -> str:
    return secrets.token_urlsafe(32)


class OnboardingTemplate(Base):
    __tablename__ = "onboarding_templates"

    id: Mapped[str] = mapped_column(Text, primary_key=True, default=gen_uuid)
    name: Mapped[str] = mapped_column(Text, nullable=False, default="Default")
    sections: Mapped[dict] = mapped_column(JSONB, nullable=False)
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class OnboardingCandidate(Base):
    __tablename__ = "onboarding_candidates"

    id: Mapped[str] = mapped_column(Text, primary_key=True, default=gen_uuid)
    template_id: Mapped[str] = mapped_column(Text, ForeignKey("onboarding_templates.id"), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    email: Mapped[str] = mapped_column(Text, nullable=False)
    token: Mapped[str] = mapped_column(Text, unique=True, nullable=False, default=gen_token)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="invited")
    # invited → in_progress → submitted → approved → expired
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    answers: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    employee_id: Mapped[str | None] = mapped_column(Text, ForeignKey("employees.employee_id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    internal_data: Mapped[dict | None] = mapped_column(JSONB, nullable=True)


# Default template with all 9 sections
DEFAULT_TEMPLATE_SECTIONS = [
    {
        "key": "personal",
        "title": "Osobní údaje",
        "enabled": True,
        "fields": [
            {"key": "first_name", "label": "Jméno", "type": "text", "required": True, "maps_to": "first_name"},
            {"key": "last_name", "label": "Příjmení", "type": "text", "required": True, "maps_to": "last_name"},
            {"key": "title", "label": "Titul(y)", "type": "text", "required": False, "maps_to": "title"},
            {"key": "birth_date", "label": "Datum narození", "type": "date", "required": True, "maps_to": "birth_date"},
            {"key": "birth_number", "label": "Rodné číslo", "type": "text", "required": True, "maps_to": "birth_number"},
            {"key": "birth_place", "label": "Místo narození", "type": "text", "required": False, "maps_to": "birth_place"},
            {"key": "addr_street", "label": "Kontaktní adresa — ulice, číslo", "type": "text", "required": True, "maps_to": "addr_street"},
            {"key": "addr_city", "label": "Město", "type": "text", "required": True, "maps_to": "addr_city"},
            {"key": "addr_zip", "label": "PSČ", "type": "text", "required": True, "maps_to": "addr_zip"},
            {"key": "work_addr_street", "label": "Adresa výkonu práce — ulice (pro zahraniční)", "type": "text", "required": False, "maps_to": "work_addr_street"},
            {"key": "work_addr_city", "label": "Město výkonu práce", "type": "text", "required": False, "maps_to": "work_addr_city"},
            {"key": "work_addr_zip", "label": "PSČ výkonu práce", "type": "text", "required": False, "maps_to": "work_addr_zip"},
            {"key": "phone_personal", "label": "Kontaktní telefon", "type": "text", "required": True, "maps_to": "phone_personal"},
            {"key": "email_personal", "label": "E-mail (soukromý)", "type": "text", "required": True, "maps_to": "email_personal"},
            {"key": "discord_name", "label": "Discord name", "type": "text", "required": False, "maps_to": "discord_name"},
            {"key": "health_insurer", "label": "Název pojišťovny", "type": "text", "required": True, "maps_to": None},
        ],
    },
    {
        "key": "work",
        "title": "Pracovní začlenění",
        "enabled": True,
        "fields": [
            {"key": "position", "label": "Název pozice / role", "type": "text", "required": False, "maps_to": "position"},
            {"key": "department", "label": "Oddělení / tým", "type": "text", "required": False, "maps_to": "department"},
            {"key": "manager_name", "label": "Nadřízený (jméno a funkce)", "type": "text", "required": False, "maps_to": None},
            {"key": "employment_type", "label": "Druh spolupráce", "type": "select", "required": False, "maps_to": "employment_type", "options": [
                {"value": "HPP", "label": "Zaměstnanec (pracovní poměr)"},
                {"value": "B2B", "label": "Kontraktor (IČO, externí spolupráce)"},
                {"value": "DPP", "label": "Dohoda (DPP)"},
                {"value": "DPČ", "label": "Dohoda (DPČ)"},
            ]},
            {"key": "hire_date", "label": "Datum nástupu / zahájení spolupráce", "type": "date", "required": False, "maps_to": "hire_date"},
        ],
    },
    {
        "key": "education",
        "title": "Vzdělání, zkušenosti a očekávání",
        "enabled": True,
        "fields": [
            {"key": "education", "label": "Nejvyšší dosažené vzdělání (škola, obor, rok ukončení)", "type": "textarea", "required": False, "maps_to": None},
            {"key": "certifications", "label": "Profesní a odborné certifikace", "type": "textarea", "required": False, "maps_to": None},
            {"key": "experience", "label": "Předchozí pracovní zkušenosti (stručně)", "type": "textarea", "required": False, "maps_to": None},
            {"key": "expectations", "label": "Co očekáváte od této pozice / spolupráce?", "type": "textarea", "required": False, "maps_to": None},
            {"key": "development", "label": "Které oblasti / dovednosti chcete rozvíjet?", "type": "textarea", "required": False, "maps_to": None},
        ],
    },
    {
        "key": "admin",
        "title": "Administrativní a formální náležitosti",
        "enabled": True,
        "fields": [
            {"key": "bank_account", "label": "Číslo účtu (pro zasílání výplaty)", "type": "text", "required": True, "maps_to": "bank_account"},
            {"key": "ico", "label": "IČO (pokud jste kontraktor / OSVČ)", "type": "text", "required": False, "maps_to": "ico"},
            {"key": "epc", "label": "EPČ (pokud jste zahraniční zaměstnanec)", "type": "text", "required": False, "maps_to": "epc"},
            {"key": "iban", "label": "IBAN (v případě zahraniční platby)", "type": "text", "required": False, "maps_to": "iban"},
            {"key": "swift", "label": "BIC / SWIFT", "type": "text", "required": False, "maps_to": "swift"},
            {"key": "tax_discount", "label": "Budu žádat úlevu z daní", "type": "select", "required": False, "maps_to": None, "options": [
                {"value": "yes", "label": "ANO"},
                {"value": "no", "label": "NE"},
            ]},
            {"key": "emergency_contact_name", "label": "Kontaktní osoba pro případ nouze (jméno)", "type": "text", "required": False, "maps_to": "emergency_contact_name"},
            {"key": "emergency_contact_phone", "label": "Kontaktní osoba — telefon", "type": "text", "required": False, "maps_to": "emergency_contact_phone"},
            {"key": "emergency_contact_relation", "label": "Kontaktní osoba — vztah", "type": "text", "required": False, "maps_to": None},
        ],
    },
    {
        "key": "tech",
        "title": "Technické vybavení a přístupy",
        "enabled": True,
        "fields": [
            {"key": "hw_need", "label": "Potřebujete notebook, stolní PC, nebo jinou formu HW?", "type": "text", "required": False, "maps_to": None},
            {"key": "os_preference", "label": "Preferovaný operační systém", "type": "select", "required": False, "maps_to": None, "options": [
                {"value": "windows", "label": "Windows"},
                {"value": "mac", "label": "Mac"},
                {"value": "linux", "label": "Linux"},
            ]},
            {"key": "software_tools", "label": "Potřebné software nástroje", "type": "textarea", "required": False, "maps_to": None},
            {"key": "access_needs", "label": "Přístupová oprávnění / účty", "type": "textarea", "required": False, "maps_to": None},
        ],
    },
    {
        "key": "org",
        "title": "Organizační informace",
        "enabled": True,
        "fields": [
            {"key": "work_location", "label": "Místo výkonu práce (kancelář, home office, pobočka)", "type": "text", "required": False, "maps_to": "work_location"},
            {"key": "work_schedule", "label": "Docházka / pracovní doba", "type": "text", "required": False, "maps_to": None},
            {"key": "planned_leave", "label": "Plánovaná dovolená v nejbližších měsících", "type": "textarea", "required": False, "maps_to": None},
            {"key": "training_needs", "label": "Účast na školeních (BOZP, GDPR, OHS)", "type": "textarea", "required": False, "maps_to": None},
        ],
    },
    {
        "key": "culture",
        "title": "Firemní kultura a zapojení",
        "enabled": True,
        "fields": [
            {"key": "knows_colleagues", "label": "Znáte někoho z kolegů / naše projekty?", "type": "textarea", "required": False, "maps_to": None},
            {"key": "specific_needs", "label": "Máte specifické požadavky / omezení? (dietní, zdravotní…)", "type": "textarea", "required": False, "maps_to": None},
            {"key": "comm_preference", "label": "Preferovaná forma komunikace", "type": "select", "required": False, "maps_to": None, "options": [
                {"value": "email", "label": "E-mail"},
                {"value": "phone", "label": "Telefon"},
                {"value": "chat", "label": "Chat"},
                {"value": "personal", "label": "Osobně"},
            ]},
        ],
    },
    {
        "key": "gdpr",
        "title": "Ochrana dat a bezpečnost",
        "enabled": True,
        "fields": [
            {"key": "gdpr_consent", "label": "Souhlas se zpracováním osobních údajů (dle GDPR)", "type": "checkbox", "required": True, "maps_to": None},
            {"key": "nda_consent", "label": "Poučení o mlčenlivosti a zacházení s interními informacemi (NDA)", "type": "checkbox", "required": True, "maps_to": None},
        ],
    },
    {
        "key": "feedback",
        "title": "Zpětná vazba a dotazy",
        "enabled": True,
        "fields": [
            {"key": "questions", "label": "Máte dotazy ohledně firmy, projektu, týmu?", "type": "textarea", "required": False, "maps_to": None},
            {"key": "other_notes", "label": "Další připomínky / požadavky / návrhy", "type": "textarea", "required": False, "maps_to": None},
        ],
    },
]
