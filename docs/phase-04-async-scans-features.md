# VINDEX — blok 4: asinhroni worker i ML feature extraction

Paket je dodatak ranijim blokovima, revision 0003. Raspakuj u isti root vindex
projekta, nakon što sačuvaš postojeće izmene. Ne sadrži .git, .env, .venv,
bazu ili tajne. Ako si menjala neki od fajlova iz paketa, prvo uporedi razlike.
Novi Compose fajl je dodatni overlay; raniji infra/docker-compose.yml ostaje.

## 1. Pokretanje iz PowerShell-a

Zaustavi stari uvicorn (Ctrl+C). Docker Desktop mora raditi.
Komande su iz vindex root-a. Ne radi docker compose down -v (briše volume podatke).

```powershell
if ((Get-Item .).Name -ne "vindex" -or -not (Test-Path ".git")) { throw "Open the Vindex project first." }
git status --short
.\.venv\Scripts\python.exe -m pip install -r apps/api/requirements.txt

docker compose --env-file .env -f infra/docker-compose.yml -f infra/docker-compose.worker.yml up -d postgres redis
docker compose --env-file .env -f infra/docker-compose.yml -f infra/docker-compose.worker.yml ps
```

Proveri da su PostgreSQL i Redis healthy, pa:

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m pytest apps/api/tests -q

docker compose --env-file .env -f infra/docker-compose.yml -f infra/docker-compose.worker.yml up -d --build worker
docker compose --env-file .env -f infra/docker-compose.yml -f infra/docker-compose.worker.yml ps

.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir apps/api --reload
```

Migracija 0003 dodaje progress/lifecycle polja i scan_features tabelu. Ne briše
prethodne repozitorijume, PR-ove, skenove ili nalaze. Za legacy skenove stage
se popunjava stvarnim statusom, a novi podaci koji nisu ranije beleženi ostaju
null (max_python_files, processed_files, total_files, heartbeat_at).
Istorijski skenovi nemaju feature vektor. Config hash novog skena sadrži i
feature schema version, pa je moguće napraviti novi sken istog PR snapshot-a.

Ovaj blok koristi ranije POSTGRES_DB, POSTGRES_USER, POSTGRES_PASSWORD iz .env.
Redis na hostu je 127.0.0.1:6380; worker se povezuje preko Docker mreže na
postgres:5432 i redis:6379. Host API može koristiti REDIS_URL (opciono u .env):
redis://127.0.0.1:6380/0.
Ako je port zauzet, promeni host port u overlay-u i REDIS_URL u .env, ne port
unutar Docker mreže. Worker koristi lokalne dev credentials iz prethodne faze;
ako si izabrala lozinku sa URL-specijalnim karakterima, DATABASE_URL za worker
treba formirati sa ispravnim URL encoding-om. Ne objavljuj credentials.

## 2. Provera u Swagger-u

Otvori http://127.0.0.1:8000/docs.

- GET /api/v1/scans/queue/health — Redis reachable i broj queued jobs.
  Ovo nije garancija da worker radi; proveri i Compose ps/logs.
- POST /api/v1/scans — kao ranije, repo_id + pr_id (UUID), max_python_files 1–20.
  Šalje se 202 Accepted, obično status queued; worker može brzo promeniti stanje.
  Isti active/completed snapshot i config vraća postojeći scan i 200.
  Ako Redis ne primi posao, scan dobija failed/queue_unavailable i HTTP 503.
- GET /api/v1/scans/{scan_id} — osvežavaj status, stage, progress, processed_files,
  total_files, heartbeat_at. Progress je procena etape; nije procena preostalog vremena.
- GET /api/v1/scans/{scan_id}/files i /findings — prethodni rezultati.
- POST /api/v1/scans/{scan_id}/cancel — queued ili running.
  Otkazivanje je kooperativno: status canceled odmah u bazi, trenutni HTTP poziv
  može završiti pre nego što worker stane; nalaz se ne upisuje nakon otkazivanja.
- GET /api/v1/scans/{scan_id}/features — versioned numeric-only vector nakon
  completed/partial. Failed/canceled/legacy scan vraća 404 za nedostupan vektor.

Kada worker nije vidljiv/proces ne radi, u drugom PowerShell-u:

```powershell
docker compose --env-file .env -f infra/docker-compose.yml -f infra/docker-compose.worker.yml logs --tail 100 worker
```

Ako je sken ostao queued/running posle pada procesa, POST /api/v1/scans/recover-stale
(stale_after_seconds default 600, minimum 300) proverava samo do 50 starih zapisa.
Oporavak je ručan i konzervativan: označava failed samo ako RQ posao nedostaje ili
ima terminalni status. Ne prekida aktivne poslove i ne pokreće automatski ponovo.
Posle failed/canceled/partial stanja može se napraviti novi scan.

## 3. Lifecycle i podaci

API commit-uje queued scan u PostgreSQL, zatim stavlja UUID u Redis RQ red,
sa JSONSerializer (bez pickle-a). Worker u Linux kontejneru atomarno preuzima
queued scan, proverava GitHub snapshot i analizira ga bez izvršavanja koda.
Progres je trajan u bazi. Worker finalizira nalaze, fajlove i features u istoj
transakciji. DB conditional update i final row lock sprečavaju dupliranje ili
upis posle otkazivanja. Redis i PostgreSQL nisu jedna atomska transakcija;
zato postoje status za queue failure i ručni stale recovery.

Sken status:
queued → running → completed / partial / failed
queued / running → canceled

21 numerički feature schema scan-features-v1 uključuje observed churn, broj
fajlova, Python i test fajlove, coverage ratio, distribuciju severity nalaza
i broj nalaza po pravilu. Ne čuva raw code, tajne, naslove PR-ova niti lične
identitete u feature vektoru. Vektor je tehnički kandidat za trening samo ako
je scan completed i postoji analizirani Python fajl; flag nije oznaka za izlaznu
klasu, dokaz kvaliteta, licenca ili dozvola za trening. Partial feature-i su
vidljivi ali nisu training-eligible. Potrebni su posebno odobren dataset,
label rubric i nezavisni test pre treniranja modela (sledeća faza).

Redis je lokalno bindovan na loopback na hostu i dostupan Docker worker-u.
Nema auth-a ni tenant izolacije: ne izlaži ovaj MVP javno.

## 4. Testovi i commit

Testovi koriste izolovanu SQLite bazu, mock GitHub HTTP i fakeredis. Sadrže test
RQ JSON job-a, job function, stvarni SimpleWorker loop na POSIX-u nad fakeredis,
deduplikaciju, queue outage, cancel u toku analize, progress, feature vector,
stale recovery i migraciju postojeće baze. Linux RQ smoke test je označen
skip na Windows-u; pravi worker pokreće se u Linux kontejneru.
Stvarni Docker/Redis server i PostgreSQL-server migration nisu izvršeni u
izolovanom okruženju izrade; proveri ih kod sebe. PostgreSQL SQL generisanje
offline i SQLite upgrade/check/downgrade prolaze.

```powershell
git add .dockerignore apps/api packages/ml infra/docker-compose.worker.yml infra/worker.Dockerfile docs/phase-04-async-scans-features.md
git status --short
git commit -m "Add Redis scan workers, lifecycle controls and versioned ML features"
git push
```

Sledeći blok: dataset manifest, labeling i dataset export, model training,
baseline i evaluacija. RAG, frontend i autentifikacija još nisu implementirani.

RQ i Docker worker detalji: https://python-rq.org/docs/workers/
