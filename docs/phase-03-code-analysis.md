# VINDEX – blok 3: Python code analysis engine

Ovaj paket se dodaje preko prethodnog Vindex bloka (revision 0001).
Sadrži samo nove/izmenjene fajlove. Ne sadrži .git, .env, .venv, podatke iz baze,
Docker volume ili tuđi izvorni kod. Ako si ručno menjala iste fajlove, pregledaj
razlike pre zamene. Sačuvaj prethodni rad u Git-u.

## Instalacija (PowerShell, root folder vindex)

1. Zaustavi pokrenuti uvicorn (Ctrl+C).
2. Raspakuj ZIP direktno u postojeći root vindex projekta, ne kao novi podfolder.
3. Pokreni naredne komande. PostgreSQL servis iz prethodnog bloka mora raditi.
   Migracija 0002 dodaje partial unique index za isti PR/base/head/ruleset config
   za active/completed skenove. Ne briše postojeće repozitorijume, PR-ove ili nalaze.
   Ako već postoje konflikti, migracija će se zaustaviti; ne brisati redove naslepo.

```powershell
if ((Get-Item .).Name -ne "vindex" -or -not (Test-Path ".git")) { throw "Open the Vindex project first." }
git status --short
docker compose --env-file .env -f infra/docker-compose.yml up -d
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m pytest apps/api/tests -q
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir apps/api --reload
```

Nema novih Python biblioteka u ovom bloku. Testovi ne koriste lokalnu produkcionu
bazu i HTTP prema GitHub-u je simuliran. Offline PostgreSQL DDL nije isto što i
izvršena migracija na PostgreSQL serveru: proveri `alembic current` kod sebe.

## Prvi stvarni sken: Swagger

1. http://127.0.0.1:8000/docs
2. GET /api/v1/repositories/{repo_id}/prs — pronađi željeni PR, njegov UUID `id`
   (nije GitHub PR broj) i `repo_id`.
3. Ako su PR podaci stari, POST /api/v1/repositories/{repo_id}/prs/sync.
4. POST /api/v1/scans → Try it out. JSON body:

```json
{
  "repo_id": "UUID iz baze repozitorijuma",
  "pr_id": "UUID iz GET liste PR-ova",
  "max_python_files": 10
}
```

Prvi zahtev obično vraća HTTP 201 sa scan UUID-om i terminalnim stanjem.
Ovaj blok radi sinhrono i lokalno, pa zahtev može potrajati. Ne šalji dupli zahtev
dok prvi traje. Isti active/completed snapshot i config vraća 200 (postojeći scan).
Partial ili failed rezultat je moguće ponoviti. Ako PR promeni SHA, prvo ga ponovo
sinhronizuj. Ako worker/proces padne, running zapis može ostati — restart recovery
i pravi Redis/RQ job queue dolaze u sledećem bloku.

5. GET /api/v1/scans/{scan_id}
6. GET /api/v1/scans/{scan_id}/files — putanja, status analize i skip_reason.
7. GET /api/v1/scans/{scan_id}/findings — nalazi, severity, rule, line range,
   poruka i blob SHA kao evidence_ref. Nema čuvanja raw source koda.

## Kako radi

GitHub public-only repo -> PR snapshot (base/head SHA) -> prva stranica PR file
liste -> verifikovan Git blob po SHA -> unified diff parser -> poređenje added i
context linija sa blob-om i GitHub counts -> AST pravila za added-line intersection
-> ponovna verifikacija PR-a -> transakciono čuvanje rezultata.

Granice:
- Do 100 prikazanih promenjenih fajlova po PR-u; dodatni fajlovi se broje kao omitted.
- max_python_files 1–20, default 10, 5.000 procesiranih izmenjenih Python linija.
- PR file patch do 250.000 znakova, Python blob do 256 KiB / 5.000 linija,
  do 35.000 AST čvorova i 250 nalaza po fajlu.
- Približan budget od 90 sekundi, proverava se između fajlova; HTTP timeout nije
  garancija strogog ukupnog vremena.
- Samo tekstualni Python fajlovi sa dodatim linijama; deleted, unsupported,
  missing/truncated patch, oversized, pogrešan SHA, syntax error ili mismatch se
  eksplicitno preskaču. Sken je partial ako bilo šta ostane neanalizirano.
- Public fork mora i dalje biti javno dostupan; obrisani ili privatni head repo
  nije podržan. Ako PR tokom skena promeni snapshot, rezultat se odbacuje.
- GitHub API bez tokena ima limite; 429 je očekivana moguće stanje. Nema kloniranja,
  izvršavanja koda, slanja koda AI servisu, pristupa privatnom kodu ili auto-push-a.

| Rule | Tip signala |
|---|---|
| PY-001 | Potencijalno rizično dinamičko izvršavanje/evaluacija |
| PY-002 | Hardcoded credential-like literal (vrednost se ne prikazuje) |
| PY-003 | Širok ili progutan exception |
| PY-004 | Visoka kompleksnost izmenjene funkcije |

Svi nalazi su heuristike za ljudski pregled, ne dokaz exploita, bagova, odsustva
problema ili bezbednosti. Kompletnost je ograničena sa statičkim subset-om pravila.
ML, RAG, auth/tenant izolacija, asinhroni queue, export i dashboard još nisu
implementirani. API je za lokalni razvoj, ne za javni deployment.

GitHub REST dokumentacija:
- https://docs.github.com/en/rest/pulls/pulls
- https://docs.github.com/en/rest/git/blobs

## Commit posle provere

```powershell
git add apps/api/app apps/api/migrations/versions/0002_scan_snapshot_dedupe.py apps/api/tests packages docs/phase-03-code-analysis.md
git commit -m "Implement snapshot-based Python code analysis and scan results"
git push
```

Sledeće: asinhroni worker, scan lifecycle i otkazivanje, feature extraction za
pravi ML dataset (bez treniranja na tuđem nedozvoljenom ili privatnom kodu).
