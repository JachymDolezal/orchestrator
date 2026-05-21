# Claude Code — Prompt: HR Systém (BitSwan)

## Kontext

Vytváříš HR aplikaci pro správu zaměstnanců nasazenou v prostředí **BitSwan**.

Před tím než začneš cokoliv implementovat, přečti si a důsledně dodržuj tyto dva dokumenty:

1. **`bitswan-coding-agent CLI`** — architektura, tech stack, konvence, strukturu projektu a způsob práce v BitSwanu. Tento dokument je závazný pro veškerá technická rozhodnutí (framework, databáze, naming conventions, způsob deploymentu atd.).
2. **`hr-module-spec.md`** — datový model, atributy, HR procesy a role. Tento dokument definuje co aplikace dělá a jaká data eviduje.

---

## Cíl první iterace

Implementuj **Frontend UI** pro základní evidenci zaměstnanců dle `hr-spec-mvp.md`.

---

## Co má první iterace obsahovat

### 1. Seznam zaměstnanců (přehledová tabulka)
- Tabulka se zaměstnanci s následujícími sloupci:
  - Jméno a příjmení
  - Pracovní pozice
  - Oddělení
  - Typ úvazku (`employment_type`)
  - Datum nástupu (`hire_date`)
  - Status (`status`)
- Vyhledávání / filtrování (minimálně podle jména a statusu)
- Tlačítko **+ Nový zaměstnanec**

### 2. Detail zaměstnance
Stránka / view s kompletním profilem zaměstnance rozdělená do záložek nebo sekcí dle `hr-spec-mvp.md`:

- **Identifikace** — všechny atributy ze sekce 1.1
- **Kontakt** — všechny atributy ze sekce 1.2 včetně Address
- **Pracovní zařazení** — všechny atributy ze sekce 1.3
- **Finanční & daňové** — všechny atributy ze sekce 1.4
- **Smlouvy** — přehled smluv zaměstnance, detail smlouvy, seznam dodatků
- **Mzdy** — přehled mzdových záznamů, výplatní pásky ke stažení
- **Historie mezd** — tabulka SalaryChange (audit trail)
- **Dokumenty** — seznam nahraných dokumentů, upload nového dokumentu

### 3. Formulář nového zaměstnance (onboarding)
- Formulář pokrývající proces **P-01 Nástup zaměstnance** z `hr-spec-mvp.md`
- Kroky formuláře odpovídají checklist krokům P-01
- Validace povinných polí (označených ✅ v hr-spec-mvp.md)
- Po uložení zobrazit onboarding checklist se stavem splněných kroků

### 4. Role a přístupy v UI
Implementuj dvě role přesně dle sekce **Role & přístupy** v `hr-spec-mvp.md`:

- **HR Admin** — plný přístup, vidí a může editovat vše
- **Zaměstnanec** — vidí pouze vlastní profil, může editovat pouze povolené atributy (kontakt, bankovní účet, daňové slevy), vše ostatní je read-only

---

## Technická pravidla

- Veškerá technická rozhodnutí (stack, struktura souborů, knihovny, API volání, styl kódu) **řídit se bitswan-coding-agent CLI**
- Pokud **bitswan-coding-agent CLI** neurčuje konkrétní řešení pro daný případ, zvol nejjednodušší přístup a zdokumentuj proč
- Datový model implementuj přesně dle `hr-module-spec.md` — názvy atributů, typy, povinnost
- Pro mock data použij minimálně 3 fiktivní zaměstnance pokrývající různé stavy (`aktivní`, `zkušební doba`, `ukončen`) a různé typy smluv (HPP, DPP, B2B)

---

## Výstupy první iterace

Na konci první iterace musí existovat:

- [ ] Funkční přehledová tabulka zaměstnanců
- [ ] Funkční detail zaměstnance se všemi sekcemi
- [ ] Funkční formulář pro nového zaměstnance (P-01)
- [ ] Onboarding checklist s vizuálním stavem kroků
- [ ] Přepínání rolí HR Admin / Zaměstnanec (pro účely vývoje a demo)
- [ ] Kód je v souladu s AGENTS.md

---

## Co neimplementovat v první iteraci

- Back-end ani API endpointy (připraveno na druhou iteraci)
- Integrace s ČSSZ, ZP, účetním SW
- Generování PDF výplatnic
- E-mailové notifikace
- Reálná autentizace (stačí přepínač rolí pro demo)

---

## Reference

- Architektura a tech stack: `bitswan-coding-agent CLI`
- Datový model a procesy: `hr-module-spec.md`
