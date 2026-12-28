# Vindex — blok 2: baza i GitHub integracija

Ovo je dodatak ranijoj Vindex strukturi, a ne novi Git repozitorijum. Paket ne sadrži
.git, .env, .venv, Docker volume podatke, produkcijske tajne ili postojeći Git history.

## 1. Instalacija (Windows PowerShell, iz root foldera vindex)

Prvo sačuvaj prethodne izmene u Git-u. Raspakuj ZIP sadržaj direktno u root
postojećeg vindex projekta. Paket zamenjuje ranije prikazane osnovne verzije
`apps/api/app/main.py`, `core/config.py`, `core/database.py` i
`apps/api/requirements.txt`. Ako si menjala te fajlove, pregledaj i spoji
izmene, umesto da ih naslepo prepišeš.

Potrebni su raniji .env, infra/docker-compose.yml i .venv.
Ne radi `alembic init`: migraciono okruženje je već kreirano.
Kreiraj .env iz prethodnog .env.example samo ako ga već nemaš.
Postojeća baza ne treba da ima tabele Vindex-a, osim ako su iz iste migracije.

```powershell
if ((Get-Item .).Name -ne "vindex" -or -not (Test-Path ".git")) { throw "Open the Vindex project first." }
git status --short
.\.venv\Scripts\python.exe -m pip install -r apps/api/requirements.txt
docker compose --env-file .env -f infra/docker-compose.yml up -d
docker compose --env-file .env -f infra/docker-compose.yml ps
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m pytest apps/api/tests -q
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir apps/api --reload
```

Pokreni migraciju samo kada je lokalni PostgreSQL healthy. Ako dobiješ grešku,
sačuvaj ispis i nemoj ručno brisati tabele ili raditi downgrade postojeće baze.
Ako koristiš drugačiju konfiguraciju, DATABASE_URL mora pokazivati na tvoj
lokalni Vindex database. Sve komande su iz root foldera.

## 2. Proba u Swagger-u

Otvori http://127.0.0.1:8000/docs.

1. GET /ready: očekuje se database=connected.
2. POST /api/v1/repositories → Try it out → body:
   `{"url": "https://github.com/psf/requests"}` (ili drugi javni repozitorijum).
   Sačuvaj id iz odgovora. Prvi import je 201; ponovljeni je 200 sa istim UUID-om.
3. POST /api/v1/repositories/{repo_id}/prs/sync → unesi UUID i limit (npr. 10).
   Ako GitHub dozvoljava pristup, dobijaš processed, created, updated i has_more.
   U ovoj fazi se čuva samo prva stranica najnovije ažuriranih PR-ova.
   has_more upozorava da postoje dodatne stranice; sync nikad ne briše stare PR-ove.
4. GET /api/v1/repositories/{repo_id}/prs → pogledaj stvarne podatke iz baze.
5. GET /api/v1/scans → lista je prazna dok ne napravimo scan worker.
   Scan i finding API-ji su namerno samo za čitanje; nema simuliranog skeniranja.

## 3. Šta je dodato

- SQLAlchemy ORM: repositories, pull_requests, scans, scan_files, findings.
  FK, unique i check constraints; kompozitni FK sprečava tuđe PR/file reference.
- Alembic revision 0001 i migration environment.
- Read-only GitHub client (samo public metadata): stroga validacija URL-a,
  fiksan api.github.com host, no redirects, timeout, rate limit i status greške.
- Servis uvoza i sinhronizacije. Deduplikacija po GitHub repo ID-u i PR broju,
  obnova metapodataka i ignorisanje starijih PR snapshot-ova.
- Pydantic response modeli, FastAPI routers i validacija pagination/filtera.
- Samo read-only pregled istorije scan-a i nalaza. Ne izvršava kod i ne preuzima
  kod iz repozitorijuma u ovom bloku.

## 4. Testovi i ograničenja

Automatizovani testovi koriste zasebnu SQLite bazu u memoriji ili temp folderu,
i mockovan GitHub HTTP transport. Testiraju import, deduplikaciju, PR sync,
validaciju URL-a, greške, read API, integritet i migration upgrade/check/downgrade.
PostgreSQL DDL se generiše offline; stvarnu migraciju i GitHub sync proveri
u svom lokalnom okruženju. Ne predstavlja se kao potvrđeno na živom PostgreSQL-u.

Lokalni, public-only MVP; nema auth-a ni tenant izolacije. Ne izlaži API internetu
dok ne napravimo autorizaciju i dodatne bezbednosne kontrole. GitHub rate limit
može dovesti do HTTP 429; ponovi kasnije, bez pokušaja zaobilaženja limita.

Relevantni GitHub REST opisi:
- https://docs.github.com/en/rest/repos/repos
- https://docs.github.com/en/rest/pulls/pulls

## 5. Commit

Kada migracija, testovi i proba rade, pregledaj git status i diff.
Ne commituj .env ili .venv.

```powershell
git add alembic.ini apps/api docs/phase-02-database-github.md
git commit -m "Add core database models, Alembic migrations and GitHub repository synchronization"
git push
```

Sledeći blok: preuzimanje PR diff-a (bez izvršavanja repozitorijumskog koda),
parser hunks i line mapping, deterministički AST analizator i scan worker.
