# VINDEX — React dashboard i ML Lab

Ovo je nadogradnja prethodnih Vindex ZIP paketa, ne kompletan repozitorijum.
Paket dodaje `apps/web`, novu read-only rutu za kontekst skena i testove.
Nema nove migracije, ne resetuje PostgreSQL niti menja .env, .git ili Docker
volume. Raspakuj sve direktno u postojeći root projekta, tek nakon što sačuvaš
prethodne izmene. Ako si ručno menjala fajlove koje paket zamenjuje,
uporedi i spoji izmene.

## 1. Pokretanje backenda (PowerShell 1)

Potrebni su prethodni blokovi, aktuelna baza na revision 0004, lokalni
Docker Desktop, Python .venv i Node.js 22.12+ (build je proveren na Node 24).

```powershell
cd "C:\Users\sleep\OneDrive\Radna površina\vindex"
docker compose --env-file .env -f infra/docker-compose.yml -f infra/docker-compose.worker.yml up -d postgres redis
docker compose --env-file .env -f infra/docker-compose.yml -f infra/docker-compose.worker.yml ps
```

Kada PostgreSQL i Redis postanu healthy:

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
docker compose --env-file .env -f infra/docker-compose.yml -f infra/docker-compose.worker.yml up -d --build worker
```

Ako želiš da demonstriraš ML i već si generisala demo model u prethodnom bloku:

```powershell
$env:ML_MODEL_PATH = "data/ml/demo-model.json"
$env:ML_ALLOW_DEMO_MODEL = "true"
```

Ove opcije su ISKLJUČIVO za lokalnu demonstraciju. Za stvarni model koristi
`data/ml/model.json` i `ML_ALLOW_DEMO_MODEL=false`. Bez modela UI radi i
prikazuje da predikcije nisu dostupne.

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir apps/api --reload
```

Swagger: http://127.0.0.1:8000/docs

## 2. Pokretanje frontenda (PowerShell 2)

U VS Code otvori drugi terminal:

```powershell
cd "C:\Users\sleep\OneDrive\Radna površina\vindex\apps\web"
node --version
npm ci
npm run dev
```

Otvori http://127.0.0.1:5173

Vite prosleđuje /api, /health i /ready na http://127.0.0.1:8000.
Frontend ne zahteva CORS izmene niti ključeve. Oba servera koriste loopback.
Ako je API na drugom lokalnom portu, pre `npm run dev` postavi npr.
`$env:VINDEX_API_TARGET = "http://127.0.0.1:8001"`; direktan Swagger link
u sidebar-u je za uobičajeni port 8000.

Ako je port 5173 zauzet, zaustavi drugi dev server ili pokreni
`npm run dev -- --port 5174`. Ne izlaži ovaj lokalni MVP na javnu mrežu:
nema login/RBAC, GitHub App, multi-tenant izolaciju ili production hardening.

## 3. Ekrani

- Overview: stvarni repo/PR/scan brojevi, raspodela statusa i istorijskih
  nalaza po severity, poslednji skenovi, ML model i dataset label status.
  Nalazi su istorijski zbir, ne unique findings poslednjeg snapshot-a.
- Repositories: unos javnog GitHub URL-a, pregled repo kartica, detalj,
  paginacija i sinhronizacija PR-ova.
- Pull requests: selekcija repoa, filter open/closed, promena Python file
  limita i start skena. API importuje prvih do 100 PR-ova pri sync-u.
- Scans: lista, paginacija, repo filter, automatsko osvežavanje, faza,
  progress, heartbeat, snapshot SHA, file outcomes, partial/failed razlog,
  cancel za queued/running. Backend može vratiti postojeći identični scan.
- Findings: filter po severity i detalji nalaza sa path/line/evidence
  referencom i linkom na snapshot na GitHub-u. Pun code/diff viewer nije
  dostupan jer backend ne čuva sirov kod/diff. Link ne garantuje da je
  fork commit javno dostupan na putanji base repozitorijuma.
- ML Lab: model card, zbir ručnih labela, holdout metrike, confusion matrix,
  baseline poređenje, repo-group split, calibration bins i input feature
  lista. Jasno označen synthetic demo model i upozorenje da score nije
  kalibrisana verovatnoća baga.
- Scan review: ML score i signed feature contributions iz aktivnog modela,
  ručni label tek kad je korisnik nezavisno pregledao PR i potvrdio pravo
  korišćenja. Ne postoji score ili label za nepodoban scan.
- Reports: download JSON izveštaja za terminalni scan, uključujući risk
  status i ručni label ako su dostupni.

UI je na engleskom, sa originalnim dark-teal stilom i responsive layout-om.
Koristi React, TypeScript, Vite, Lucide ikone, CSS i browser hash navigaciju.
Grafikoni nemaju hardkodovane poslovne metrike, trend ili lažnu istoriju.
Kod za ML trening ostaje u prethodnom offline modulu i ne pokreće se iz API-ja.

## 4. Mala backend nadogradnja

GET /api/v1/scans/{scan_id}/context vraća identitet repoa i trenutne PR
metapodatke radi čitljivih scan naslova i navigacije. Snapshot base/head SHA
ostaje u ScanResponse; PR metadata se može menjati nakon sync-a. Ne menja
postojeće response strukture niti bazu. Prethodni Python i worker moduli
ostaju nepromenjeni.

## 5. Provere

Iz root-a:

```powershell
.\.venv\Scripts\python.exe -m pytest apps/api/tests -q
```

Iz apps/web:

```powershell
npm run build
```

Opcioni automatizovani browser smoke test (uz prethodni requirements-ml.txt):

```powershell
npx playwright install chromium
npm run test:browser
```

Test sam pokreće zaseban FastAPI server na 18763 i Vite na 5176. Pre starta
proverava portove i identitet test servera. Koristi privremenu SQLite bazu,
simulirani GitHub API i queue, numerički synthetic demo model i stvarne
Vindex API/analysis/ML rute. Ne koristi korisničku .env, produkcijski repo,
Redis, GitHub mrežu ili PostgreSQL podatke. Test obuhvata invalid repo error,
unos repoa, sync, run scan, risk score, ručni label, download report,
severity filter, ML Lab, mobilnu navigaciju 390 px i horizontalno
prelivanje stranice. Screenshot i test JSON report ostaju u
`apps/web/test-results/` (gitignored).
Za prilagođenu .venv koristi VINDEX_TEST_PYTHON sa apsolutnom putanjom do
interpreter-a. VINDEX_TEST_CHROMIUM je opcionalna putanja do kompatibilnog
headless Chromium binary-ja. VINDEX_TEST_API_PORT / VINDEX_TEST_WEB_PORT
omogućavaju promenu izolovanih test portova.

Ranije backend testove smo ponovo izvršili; u testnom Linux okruženju
100 prolazi (jedno dependency deprecation upozorenje). Typecheck, Vite build
i browser smoke test su prošli. GitHub/Redis/PostgreSQL uživo nisu testirani
u okruženju izrade. Playwright CDN browser download je tamo bio nedostupan;
browser provera je izvršena pomoću lokalno raspakovanog kompatibilnog Chromium
binary-ja. Windows korisnik po potrebi instalira Chromium kroz gornju komandu.

## 6. Git commit

Iz root-a:

```powershell
git add apps/web apps/api/app/routers/scans.py apps/api/app/schemas/api.py apps/api/tests/test_web_context.py apps/api/tests/web_fixture_server.py docs/phase-06-react-dashboard.md
git status --short
git commit -m "Build responsive React dashboard, scan reviews and ML Lab"
git push
```

apps/web/.gitignore izuzima node_modules, dist, lokalne .env fajlove i
test-results. Ne komituj .env, .venv, lokalni dataset ili model bez namerne
provere. Sledeće faze: RAG kontekst i objašnjenja, višejezična analiza ili
stabilizacija/release (prijava/auth, GitHub App i deployment prema planu).
