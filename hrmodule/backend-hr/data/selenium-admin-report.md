# HR Module — Admin Report: Selenium test + CORS problémy

## Zadání

1. Vytvořit Selenium test, který otevře frontend HR modulu, klikne na "Import CSV" a nahraje testovací CSV soubor (`hr-data.csv`, 21 zaměstnanců).
2. Spustit test přes `bitswan-coding-agent deployments exec` v platformovém kontejneru s Chrome.

## Co jsem vytvořil

### Selenium automation (`hr-module/selenium/`)
- `automation.toml` — expose=false, external-testing-network=true, předpřipravený selenium image
- `image/Dockerfile` — python:3.12-slim + chromium + pytest + selenium
- `image/entrypoint.sh` — drží kontejner naživu pro exec
- `tests/conftest.py` — Chrome headless fixture (standardní vzor z invoice-automation)
- `tests/test_csv_import.py` — REQ-001 test: otevře stránku, klikne Import CSV, nahraje soubor, ověří úspěch

### Testovací data
- `hr-module/backend/data/hr-data.csv` — 21 zaměstnanců s kompletními údaji

### CORS fix v backendu
- `hr-module/backend/app/main.py` — změna z `allow_credentials=True` na `allow_credentials=False` (kombinace `["*"]` + credentials=True prohlížeč odmítá)

---

## Problém 1: CLI nevidí běžící kontejnery (deployment exec nefunguje)

### Popis
Selenium kontejner byl úspěšně deploynut přes BitSwan editor (logy potvrzují: "Selenium testing container ready."), ale CLI ho nevidí.

### Co jsem zkoušel
```bash
# Status — hlásí "not deployed" i když kontejner prokazatelně běží
$ bitswan-coding-agent deployments list | grep selenium.*hr-module
selenium-wt-tomas-hr-module-live-dev    not deployed

# Exec — vrací 404
$ bitswan-coding-agent deployments exec selenium-wt-tomas-hr-module-live-dev -- pytest /app/tests/ -v
Error: API error (HTTP 404): "No running container found for deployment 'selenium-wt-tomas-hr-module-live-dev'"

# Start — chybí povinný parametr relative_path, který CLI nepodporuje
$ bitswan-coding-agent deployments start selenium-wt-tomas-hr-module-live-dev
Error: API error (HTTP 422): "Field required: relative_path"

# Build-and-restart — zasekne se na "in progress" (trvalo 5+ minut bez dokončení)
$ bitswan-coding-agent deployments build-and-restart selenium-wt-tomas-hr-module-live-dev
Error: API error (HTTP 409): "Deployment is already in progress"

# Logy — prázdné
$ bitswan-coding-agent deployments logs selenium-wt-tomas-hr-module-live-dev
{"message": "No containers found"}
```

### Pravděpodobná příčina
CLI pracuje s live-dev deployment ID (`selenium-wt-tomas-hr-module-live-dev`), ale kontejner byl deploynut přes editor na dev stage s jiným ID (pattern `-666a-dev`). CLI nemá přístup k dev stage kontejnerům.

---

## Problém 2: CORS blokuje frontend→backend komunikaci

### Popis
Frontend na `https://tomasdolezal-play-2-internal-frontend-666a-dev.tomasdolezal-play.bswn.io` nemůže komunikovat s backendem na `https://tomasdolezal-play-2-backend-666a-dev.tomasdolezal-play.bswn.io`. Prohlížeč hlásí:

```
Access to fetch at '.../internal/hr/import-csv' from origin '...-internal-frontend-666a-dev...'
has been blocked by CORS policy: No 'Access-Control-Allow-Origin' header is present
on the requested resource.
```

### Co jsem ověřil
- Backend `/health` endpoint odpovídá `{"status": "ok"}` — backend běží
- Přímý přístup na `/internal/hr/employees` vrací `{"detail":"Missing authorization token"}` (401) — endpoint funguje správně
- CORS middleware je v kódu nakonfigurovaný (`allow_origins=["*"]`, `allow_credentials=False`)

### Co jsem zkoušel
1. Původní konfigurace: `allow_origins=["*"]` + `allow_credentials=True` → nefunguje (prohlížeč odmítá wildcard s credentials)
2. Dynamický výpočet origins z BITSWAN env vars → nefunguje (deployment ID pattern `-666a` se liší od očekávaného `-backend` suffixu)
3. Zjednodušení: `allow_origins=["*"]` + `allow_credentials=False` → stále nefunguje

### Kořenová příčina
Backend běží na **dev stage** (built image `internal/backend:sha0beb...`). Moje změny v `main.py` jsou v souborech worktree, ale ty se mountují do kontejneru **pouze v live-dev stage**. Na dev stage běží starý, zabudovaný image bez mých úprav.

**Redeploy na dev stage restartuje stejný image — nezahrne nové změny z worktree.**

### Řešení (vyžaduje admin akci)
Jedna z variant:
- **Rebuild image** backendu, aby se nový kód zabalil do nového image pro dev stage
- **Spustit backend na live-dev** stage, kde se kód mountuje z worktree a změny se projeví okamžitě
- **Umožnit CLI přistupovat k dev stage** kontejnerům (pro exec testů)

---

## Shrnutí blokujících problémů

| # | Problém | Dopad | Potřeba |
|---|---------|-------|---------|
| 1 | CLI nevidí kontejnery deploynuté přes editor | Nemůžu spustit Selenium testy přes `deployments exec` | Fix CLI nebo umožnit exec na dev stage |
| 2 | Změny v kódu se neprojeví na dev stage | CORS fix se nedostal do běžícího backendu | Rebuild image nebo přepnout na live-dev |
| 3 | `deployments start` vyžaduje `relative_path` | Nelze startovat deployment z CLI | CLI podpora pro tento parametr |
| 4 | `build-and-restart` se zasekne v "in progress" | Nelze buildovat přes CLI | Admin panel pro odblokování |

---

*Report vygenerován 2026-04-19*
