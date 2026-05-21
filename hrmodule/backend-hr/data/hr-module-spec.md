# HR Systém — MVP Specifikace
> Verze 0.1 · draft · 2026-04
> Rozsah: základní evidence zaměstnanců, proces nástupu, role HR Admin + Zaměstnanec

---

## Obsah
1. [Datový model](#datový-model)
   - [Zaměstnanec](#1-zaměstnanec--employee)
   - [Smlouvy](#2-smlouvy--contracts)
   - [Mzdy & odměňování](#3-mzdy--odměňování--payroll)
   - [Dokumenty](#4-dokumenty)
2. [HR Procesy](#hr-procesy)
   - [P-01 Nástup zaměstnance](#p-01-nástup-zaměstnance)
3. [Role & přístupy](#role--přístupy)

---

## Datový model

### 1. Zaměstnanec — Employee

#### 1.1 Identifikace

| Atribut | Typ | Povinný | Popis |
|---|---|:---:|---|
| `employee_id` | UUID | ✅ | Primární klíč |
| `first_name` | string | ✅ | Jméno |
| `last_name` | string | ✅ | Příjmení |
| `maiden_name` | string | — | Rodné příjmení |
| `birth_date` | date | ✅ | Datum narození |
| `birth_number` | string | ✅ | Rodné číslo (CZ formát) |
| `personal_id_type` | enum | ✅ | `OP` · `pas` · `povolení k pobytu` |
| `personal_id_number` | string | ✅ | Číslo dokladu |
| `nationality` | string | — | Státní příslušnost |
| `gender` | enum | — | `muž` · `žena` · `neuvedeno` |
| `photo` | file | — | Profilová fotografie |

#### 1.2 Kontakt

| Atribut | Typ | Povinný | Popis |
|---|---|:---:|---|
| `email_work` | email | ✅ | Pracovní e-mail |
| `email_personal` | email | — | Soukromý e-mail |
| `phone_work` | phone | ✅ | Pracovní telefon |
| `phone_personal` | phone | — | Soukromý telefon |
| `address_permanent` | Address | ✅ | Trvalé bydliště |
| `address_mailing` | Address | — | Korespondenční adresa (pokud se liší) |
| `emergency_contact_name` | string | — | Jméno kontaktu pro nouzové případy |
| `emergency_contact_phone` | phone | — | Telefon — nouzový kontakt |

**Address (vnořená struktura)**

| Atribut | Typ | Popis |
|---|---|---|
| `street` | string | Ulice a číslo popisné |
| `city` | string | Město |
| `zip` | string | PSČ |
| `country` | string | Stát (default: CZ) |

#### 1.3 Pracovní zařazení

| Atribut | Typ | Povinný | Popis |
|---|---|:---:|---|
| `hire_date` | date | ✅ | Datum nástupu |
| `end_date` | date | — | Datum ukončení PP (vyplní se při výstupu) |
| `status` | enum | ✅ | `aktivní` · `zkušební doba` · `dovolená` · `nemocenská` · `ukončen` |
| `department` | string | ✅ | Oddělení / tým |
| `position` | string | ✅ | Název pracovní pozice |
| `manager_id` | ref → Employee | — | Přímý nadřízený |
| `employment_type` | enum | ✅ | viz [Contract types](#22-contract-types) |
| `work_location` | enum | — | `office` · `remote` · `hybrid` |
| `seniority_level` | enum | — | `junior` · `mid` · `senior` · `lead` · `manager` |

#### 1.4 Finanční & daňové

| Atribut | Typ | Povinný | Popis |
|---|---|:---:|---|
| `bank_account` | string (IBAN) | ✅ | Bankovní účet pro výplatu |
| `tax_residence` | string | ✅ | Stát daňového rezidenství |
| `tax_discount_children` | int | — | Počet dětí pro daňové zvýhodnění |
| `tax_discount_spouse` | bool | — | Sleva na manžela/ku |
| `student_loan` | bool | — | Srážka na studijní půjčku |
| `pension_pillar_3` | bool | — | Penzijní připojištění (3. pilíř) |
| `pension_employer_pct` | decimal | — | Příspěvek zaměstnavatele na penzijko (%) |
| `health_insurer_code` | enum | ✅ | Kód ZP: `111` VZP · `201` VoZP · `205` ČPZP · `207` OZP · `209` ZPŠ · `211` ZPMV · `213` RBP |
| `health_insurer_valid_from` | date | ✅ | Platnost přihlášení k ZP |

---

### 2. Smlouvy — Contracts

#### 2.1 Smlouva

| Atribut | Typ | Povinný | Popis |
|---|---|:---:|---|
| `contract_id` | UUID | ✅ | Primární klíč |
| `employee_id` | ref → Employee | ✅ | Vazba na zaměstnance |
| `contract_type` | enum | ✅ | viz [Contract types](#22-contract-types) |
| `valid_from` | date | ✅ | Platnost od |
| `valid_to` | date | — | Platnost do (null = na dobu neurčitou) |
| `weekly_hours` | decimal | ✅ | Sjednaný pracovní úvazek (hod/týden) |
| `notice_period_days` | int | ✅ | Výpovědní lhůta (dny) |
| `probation_end_date` | date | — | Konec zkušební doby |
| `non_compete_months` | int | — | Délka konkurenční doložky (měsíce) |
| `remote_allowed` | bool | — | Práce z domova povolena |
| `signed_date` | date | — | Datum podpisu |
| `document_file` | file (PDF) | — | Naskenovaná / digitální smlouva |
| `gdpr_consent` | bool | ✅ | Souhlas se zpracováním osobních údajů |
| `amendments` | Amendment[] | — | Seznam dodatků ke smlouvě |

**Amendment (dodatek ke smlouvě)**

| Atribut | Typ | Popis |
|---|---|---|
| `amendment_id` | UUID | Primární klíč |
| `valid_from` | date | Platnost od |
| `description` | string | Popis změny |
| `document_file` | file (PDF) | Naskenovaný dodatek |

#### 2.2 Contract types

| Typ | Kód | Popis | Max. hod./rok |
|---|---|---|---|
| Hlavní pracovní poměr | `HPP` | Standardní zaměstnanecký poměr | neomezeno |
| Dohoda o pracovní činnosti | `DPČ` | Max. 20 hod./týden | ~1 040 |
| Dohoda o provedení práce | `DPP` | Max. 300 hod./rok u jednoho zaměstnavatele | 300 |
| Živnostenský list / B2B | `B2B` | Fakturace na IČO, není PP | — |
| Stáž / Internship | `INTERNSHIP` | Studenti, smluvní stáž | dle dohody |

> ⚡ **Automat:** U DPP automatické hlídání limitu 300 hod./rok a upozornění při překročení 80 %.

---

### 3. Mzdy & odměňování — Payroll

#### 3.1 Mzdový záznam

| Atribut | Typ | Povinný | Popis |
|---|---|:---:|---|
| `payroll_id` | UUID | ✅ | Primární klíč |
| `employee_id` | ref → Employee | ✅ | Vazba na zaměstnance |
| `period_year` | int | ✅ | Rok výplatního období |
| `period_month` | int | ✅ | Měsíc výplatního období (1–12) |
| `gross_salary` | decimal | ✅ | Hrubá mzda (CZK) |
| `salary_currency` | enum | ✅ | `CZK` · `EUR` · `USD` (default: CZK) |
| `bonus` | decimal | — | Bonus / mimořádná odměna |
| `bonus_type` | enum | — | `výkonnostní` · `roční` · `projektový` · `jiný` |
| `overtime_pay` | decimal | — | Příplatek za přesčasy |
| `tax_deducted` | decimal | ✅ | Sražená záloha na daň z příjmu |
| `social_insurance_employee` | decimal | ✅ | Odvod SP — zaměstnanec (6,5 %) |
| `social_insurance_employer` | decimal | ✅ | Odvod SP — zaměstnavatel (24,8 %) |
| `health_insurance_employee` | decimal | ✅ | Odvod ZP — zaměstnanec (4,5 %) |
| `health_insurance_employer` | decimal | ✅ | Odvod ZP — zaměstnavatel (9 %) |
| `net_salary` | decimal | ✅ | Čistá mzda k výplatě |
| `payment_date` | date | ✅ | Datum výplaty |
| `payslip_file` | file (PDF) | — | Výplatní páska |

> ⚡ **Automat:** Generování výplatní pásky (PDF) a odeslání zaměstnanci emailem po schválení.

#### 3.2 SalaryChange — audit trail změn mzdy

| Atribut | Typ | Povinný | Popis |
|---|---|:---:|---|
| `change_id` | UUID | ✅ | Primární klíč |
| `employee_id` | ref → Employee | ✅ | Vazba na zaměstnance |
| `change_date` | date | ✅ | Datum účinnosti změny |
| `old_gross` | decimal | ✅ | Původní hrubá mzda |
| `new_gross` | decimal | ✅ | Nová hrubá mzda |
| `reason` | enum | ✅ | `roční navýšení` · `povýšení` · `změna úvazku` · `mimořádné` |
| `approved_by` | ref → Employee | ✅ | Kdo schválil |
| `note` | text | — | Doplňující poznámka |

> ⚡ **Automat:** Schvalovací workflow — návrh od HR Admin → notifikace CEO/COO → schválení → automatické zanesení do systému.

---

### 4. Dokumenty

| Atribut | Typ | Povinný | Popis |
|---|---|:---:|---|
| `document_id` | UUID | ✅ | Primární klíč |
| `employee_id` | ref → Employee | ✅ | Vazba na zaměstnance |
| `doc_type` | enum | ✅ | viz níže |
| `file` | file | ✅ | PDF / DOCX / sken |
| `uploaded_at` | datetime | ✅ | Datum nahrání |
| `expiry_date` | date | — | Datum expirace (doklady, certifikáty) |
| `signed_by_employee` | bool | — | Zaměstnanec podepsal |
| `signed_by_hr` | bool | — | HR podepsalo |
| `note` | text | — | Poznámka |

**Typy dokumentů (`doc_type`)**

| Hodnota | Popis |
|---|---|
| `smlouva` | Pracovní smlouva |
| `dodatek` | Dodatek ke smlouvě |
| `vyplatni_paska` | Výplatní páska |
| `potvrzeni_prijmu` | Potvrzení o zdanitelných příjmech |
| `bozp_souhlas` | Prezenční listina — BOZP školení |
| `gdpr_souhlas` | Souhlas GDPR |
| `zaporny_list` | Zápočtový list (při výstupu) |
| `doklad_totoznosti` | Kopie OP / pasu |
| `jine` | Ostatní |

> ⚡ **Automat:** Upozornění HR Admin 30 dní před expirací dokumentu (např. platnost dokladu totožnosti, povolení k pobytu).

---

## HR Procesy

### P-01 Nástup zaměstnance

**Kategorie:** Onboarding
**Zodpovídá:** HR Admin
**Spouštěč:** Podpis pracovní smlouvy / potvrzení nástupu

#### Kroky

| # | Krok | Zodpovídá | Výstup | Automat? |
|---|---|---|---|:---:|
| 1 | Vytvoření záznamu zaměstnance v systému | HR Admin | Employee record | — |
| 2 | Nahrání smlouvy a vyplnění všech atributů | HR Admin | Contract record | — |
| 3 | Nahrání kopie dokladu totožnosti | HR Admin | Document record | — |
| 4 | Zaznamenání zdravotní pojišťovny | HR Admin | health_insurer_code | — |
| 5 | Zaznamenání bankovního účtu a daňových atributů | HR Admin | Payroll setup | — |
| 6 | Registrace u ČSSZ a ZP | HR Admin | Potvrzení přihlášky | ⚡ |
| 7 | Odeslání welcome e-mailu zaměstnanci | Systém | E-mail | ⚡ |
| 8 | Vytvoření pracovního emailu a IT přístupů | HR Admin / IT | Účty aktivní | ⚡ |
| 9 | BOZP školení + nahrání prezenční listiny | HR Admin | Document (bozp_souhlas) | — |
| 10 | GDPR souhlas — podpis zaměstnancem | Zaměstnanec | gdpr_consent = true | ⚡ |

> ⚡ **Automaty v P-01:**
> - Krok 6: Generování XML přihlášky pro ČSSZ a ZP ze zadaných dat
> - Krok 7: Automatický welcome e-mail se shrnutím nástupu po vytvoření záznamu
> - Krok 8: IT ticket (vytvoření emailu, přístupy) spuštěný automaticky
> - Krok 10: Digitální podpis GDPR souhlasu (e-podpis / DocuSign)

#### Kontrolní checklist (Definition of Done)

- [ ] Employee record vyplněn kompletně (všechny ✅ atributy)
- [ ] Smlouva nahrána a podepsána oběma stranami
- [ ] GDPR souhlas podepsán
- [ ] Zdravotní pojišťovna zadána a přihláška odeslána
- [ ] Bankovní účet a daňové atributy vyplněny
- [ ] BOZP školení absolvováno a prezenční listina nahrána
- [ ] Pracovní e-mail a přístupy aktivní

---

## Role & přístupy

### HR Admin

**Popis:** Plný přístup k HR systému. Zodpovídá za správu dat, procesy a compliance.

| Oblast | Číst | Vytvořit | Upravit | Smazat | Schválit |
|---|:---:|:---:|:---:|:---:|:---:|
| Zaměstnanec — všechna data | ✅ | ✅ | ✅ | ✅ | ✅ |
| Smlouvy | ✅ | ✅ | ✅ | ✅ | ✅ |
| Mzdy & payroll | ✅ | ✅ | ✅ | — | ✅ |
| SalaryChange | ✅ | ✅ | — | — | ✅ |
| Dokumenty | ✅ | ✅ | ✅ | ✅ | ✅ |

**Poznámka:** Mazání mzdových záznamů není povoleno (zákonná archivační povinnost 10 let).

---

### Zaměstnanec

**Popis:** Přístup pouze k vlastním datům. Může zobrazit a omezeně upravit svůj profil.

| Oblast | Číst | Upravit | Poznámka |
|---|:---:|:---:|---|
| Vlastní identifikace | ✅ | — | Jen HR Admin může měnit |
| Vlastní kontakt | ✅ | ✅ | Může aktualizovat adresu, telefon |
| Pracovní zařazení | ✅ | — | Read-only |
| Finanční & daňové | ✅ | ✅ | Může aktualizovat bankovní účet, daňové slevy |
| Vlastní smlouvy | ✅ | — | Read-only |
| Vlastní výplatní pásky | ✅ | — | Read-only, ke stažení |
| Vlastní dokumenty | ✅ | — | Read-only |
| Cizí zaměstnanci | ❌ | ❌ | Bez přístupu |

---

## Datové vazby — přehled

```
Employee (1) ──────────── (N) Contract
Employee (1) ──────────── (N) PayrollRecord
Employee (1) ──────────── (N) SalaryChange
Employee (1) ──────────── (N) Document
Contract  (1) ──────────── (N) Amendment
```