# VINDEX — blokovi 5 i 6: ML Lab backend i review priority

Ovo je dodatak prethodnim Vindex ZIP paketima, ne kompletan repozitorijum.
Raspakuj direktno u postojeći root `vindex` nakon što sačuvaš lokalne izmene.
Paket ne sadrži .git, .env, lokalne baze, model artefact ili preuzeti tuđi kod.
Ne zamenjuje Docker Compose niti korisnikove prethodne postavke. Ako si menjala
neki fajl iz paketa, prvo uporedi razlike i zadrži svoje izmene.

## 1. Pokretanje

Iz PowerShell-a u root-u (zaustavi prethodni uvicorn sa Ctrl+C):

```powershell
if ((Get-Item .).Name -ne "vindex" -or -not (Test-Path ".git")) { throw "Open Vindex first." }
git status --short
.\.venv\Scripts\python.exe -m pip install -r apps/api/requirements-ml.txt
docker compose --env-file .env -f infra/docker-compose.yml -f infra/docker-compose.worker.yml up -d postgres redis
docker compose --env-file .env -f infra/docker-compose.yml -f infra/docker-compose.worker.yml ps
```

Kada su PostgreSQL i Redis healthy:

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m pytest apps/api/tests -q
```

Nova migracija 0004 dodaje samo review_labels; postojeći repositories, PRs,
scan history, findings i features ostaju u bazi. Worker može ostati pokrenut,
ili ga pokreni prethodnim Compose overlay-em:

```powershell
docker compose --env-file .env -f infra/docker-compose.yml -f infra/docker-compose.worker.yml up -d --build worker
```

## 2. Prvi trening (DEMO, bez ručnog označavanja)

Ovo je samo numerički sintetički dataset (288 redova, 18 izmišljenih repo
grupa) za demonstraciju pipeline-a. Ne koristi preuzete PR-ove i rezultate
ne predstavljaj kao kvalitet na stvarnom kodu.

```powershell
.\.venv\Scripts\python.exe -m packages.ml.cli demo --output data/ml/demo-dataset.json
.\.venv\Scripts\python.exe -m packages.ml.cli train --dataset data/ml/demo-dataset.json --output data/ml/demo-model.json --allow-demo
.\.venv\Scripts\python.exe -m packages.ml.cli inspect --model data/ml/demo-model.json
```

Za ponavljanje sa istim odredištem dodaj `--overwrite` na demo/train.
Sačuvaj prethodne eksperimente pod drugim imenima ako želiš poređenje.

API normalno odbija sintetički model. Demo eksplicitno omogući samo za
lokalnu demonstraciju, u istoj PowerShell sesiji:

```powershell
$env:ML_MODEL_PATH = "data/ml/demo-model.json"
$env:ML_ALLOW_DEMO_MODEL = "true"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir apps/api --reload
```

Nemoj koristiti demo risk score za stvarne odluke o review-u. U drugoj
PowerShell sesiji environment varijable se ne moraju zadržati.

## 3. Swagger

Otvori http://127.0.0.1:8000/docs. Svi endpointi ispod imaju prefiks /api/v1.

| Method | Path | Namena |
|---|---|---|
| GET | /models | Dostupan konfigurisan model ili precizan unavailable razlog |
| GET | /models/current | Model card, split, metrike i baseline |
| GET | /models/{model_version} | Isti model prema SHA-256 verziji |
| PUT | /scans/{scan_id}/label | Dodaj ili izmeni ručni label |
| GET | /scans/{scan_id}/label | Učitaj ručni label |
| DELETE | /scans/{scan_id}/label | Ukloni ručni label |
| GET | /ml/dataset/summary | Broj kandidata i oznaka u bazi (pre dedupe i selekcije) |
| GET | /scans/{scan_id}/risk | Review risk score i doprinos svih 21 feature-a |
| GET | /scans/{scan_id}/export | JSON scan report (download) |
| GET | /dashboard/summary | Stvarni backend agregati za sledeći UI |

Koristi ID završenog skena iz GET /scans. Sken mora imati status completed i
novi kompatibilan feature vector. Prethodni sken bez vektora, partial/failed ili
sken bez analiziranog Python fajla ne dobija label ili predikciju (409). Ovo je
namerno konzervativno; u trenutnom analyzer-u mixed-language PR često završi
partial. Nađi PR sa samo Python izmenama i dovoljno malim brojem fajlova.

Risk endpoint daje raw sigmoid score 0–1, validation threshold, classification,
model_version (SHA-256 artifakta), coverage, intercept i 21 potpisani doprinos
standardizovanih feature-a logitu. To nisu kauzalni uticaji, garantovana
verovatnoća baga, confidence interval ili zamena za ljudsku odluku.

Bez dostupnog kompatibilnog modela risk vraća 503, a models/dashboard prikazuju
unavailable. Report uključuje risk status i razlog, bez lažnih rezultata.
JSON report obuhvata terminalni scan, feature vektor, ručni label ako postoji,
do 1000 nalaza (count i truncated flag) i analizirane/preskočene fajlove.
Dashboard findings broje istorijske completed/partial skenove; nije broj
jedinstvenih problema preko svih snapshotova.

## 4. Pravi dataset: ručno označavanje

Label schema review-priority-v1:

- review_advised: konkretna promena sa značajnim uticajem, nejasnim ili
  kompleksnim ponašanjem, potvrđenim relevantnim problemom ili značajnom
  potrebom za dodatnim proverama; drugi ljudski pregled je opravdan.
- routine_review: dovoljno razumljiva promena bez identifikovanog značajnog
  dodatnog rizika u posmatranom delu; redovan review je i dalje obavezan.
- uncertain: nema dovoljno dokaza, konteksta ili postoji neslaganje. Ovaj label
  se čuva, ali se isključuje iz treninga.

Prvo nezavisno pročitaj autorizovani PR diff/snapshot i odluči po rubric-u.
Ne koristi model score, broj statičkih findings-a ili merge outcome kao
automatsku istinu. Label je ljudski judgment, ne dokaz budućeg defekta.
Poželjno je da dve osobe nezavisno označe poduzorak i dokumentuju neslaganje.
Sa jednim reviewer-om evidentiraj subjektivnost. Ne koristi lične podatke,
privatni kod ili neautorizovane repozitorijume.

U PUT /api/v1/scans/{scan_id}/label unesi npr.:

```json
{
  "label": "review_advised",
  "reviewed_independently": true
}
```

Ovo je primer formata, ne instrukcija da svaki stvarni PR dobije taj label.
Menjaj oznaku istim PUT endpointom, ukloni DELETE endpointom. U ovom lokalnom
MVP-u nema auth-a ni audit trail-a više anotatora. Ne izlaži API javno.

Cilj pilot dataseta: 50–100 stvarno ručno označenih PR snapshotova iz više
autorizovanih repozitorijuma (minimum za pipeline 30 primera / 6 repo grupa).
Svaki split mora imati obe klase. Za stabilne rezultate ciljaj znatno više.
Skeniranje, manual review i licencna provera zahtevaju stvarni rad i vreme.
Dataset za taj eksperiment ovde nije popunjen stvarnim primerima.

## 5. Izvoz i trening manual-review dataseta

Eksplicitno odaberi repozitorijume (GET /repositories daje UUID; ponovi
--repo-id za svaki repo za koji imaš dozvolu). Primer komande; obavezno zameni
placeholder-e stvarnim autorizovanim UUID vrednostima i tačnom licencnom napomenom:

```powershell
.\.venv\Scripts\python.exe apps/api/export_ml_dataset.py --repo-id "<REPO_UUID_1>" --repo-id "<REPO_UUID_2>" --repo-id "<REPO_UUID_3>" --repo-id "<REPO_UUID_4>" --repo-id "<REPO_UUID_5>" --repo-id "<REPO_UUID_6>" --authorized --license-note "<Describe actual permission / license provenance>" --output data/ml/dataset.json
```

--authorized potvrđuje da si proverila dozvolu; nije mehanizam koji sam proverava
licencu. Izvoz je samo iz odabranih repo-a, uz numeričke feature-e, pseudonimizovan
repo group i snapshot identifikator, vreme prikupljanja, datum oznake, rubric
i schema verziju. Hash nije garancija anonimizacije niti potpis. Dataset ne sadrži
raw code, nazive repozitorijuma/PR-ova, putanje fajlova ili identitete autora.
Isti PR snapshot sa različitom scan konfiguracijom se deduplira; konflikt
oznaka blokira izvoz dok se ne reši. Partial i uncertain su isključeni.

```powershell
.\.venv\Scripts\python.exe -m packages.ml.cli train --dataset data/ml/dataset.json --output data/ml/model.json
.\.venv\Scripts\python.exe -m packages.ml.cli inspect --model data/ml/model.json
```

Za aktivaciju stvarnog lokalnog modela zaustavi API, pa:

```powershell
$env:ML_MODEL_PATH = "data/ml/model.json"
$env:ML_ALLOW_DEMO_MODEL = "false"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir apps/api --reload
```

Aktivna je samo eksplicitno konfigurisana JSON datoteka. Nema javnog model upload-a,
automatskog deployment-a, DB model registry istorije ili trajnog čuvanja
predikcija: risk se izračuna iz postojećeg feature vektora i aktivnog modela.
Promenu verzije kontrolišeš lokalno izborom putanje. Koristi samo pouzdane
artefact-e generisane ovim CLI-em; checksum detektuje slučajnu korupciju, nije
kriptografski dokaz autentičnosti.

## 6. Machine learning arhitektura i evaluacija

1. Validira se tačan feature schema redosled i numerički tipovi.
2. Deduplirani dataset deli se po repo grupama (približno 70/15/15).
   Stratifikacija zahteva obe klase u train/validation/test skupovima.
3. StandardScaler se fit-uje samo na training podacima.
4. Binarna LogisticRegression: class_weight balanced; random seed 42 default.
5. Threshold se bira na validation skupu, po macro-F1 (grid 0.20–0.80).
6. Holdout se meri bez podešavanja modela na holdout-u. Poređenje: majority
   class (training prevalence) i zamrznuti rule/churn heuristic baseline.
7. Model card čuva Accuracy, per-class Precision/Recall/F1, Macro F1,
   confusion matrix (labels routine_review, review_advised), Average Precision
   (PR-AUC summary), ROC AUC, Brier score, pet calibration binova i per-repo
   holdout rezultate sa sample count. Score nije kalibrisan.
8. JSON artifact čuva scaler means/scales, koeficijente i intercept; inference
   je čista Python matematika (bez pickle/joblib ili sklearn u API procesu).
   Hash, dataset verzija, seed, sklearn verzija, Git commit i dirty flag (ako
   Git dostupan) omogućavaju proverljivost. Istovetan seed i dataset daju
   ponovljive numeričke rezultate u istom okruženju; datum kreiranja utiče na
   hash verzije.
9. Training je offline, nikad u API request-u. Istorija eksperimenata se
   održava različitim imenima lokalnih artifakata.

Ograničenja: holdout sintetičkog dataseta ne meri kvalitet na stvarnom kodu.
Razdvajanje repo-a sprečava direktno mešanje istog repo-a, ali forkovi i
kopirani kod mogu ostati korelisani; dodatna deduplikacija sadržaja bi
zahtevala dodatni autorizovani dataset. Mala zastupljenost klasa i subjektivnost
oznaka zahtevaju više podataka, reviziju rubric-a i nezavisnu evaluaciju.
Konstantni feature-i (npr. coverage=1 za completed scans) mogu imati nulti
doprinos. Ciljevi Macro F1 ≥ 0.70 i Recall pozitivne klase ≥ 0.75 iz
specifikacije su ciljevi, nisu garantovani rezultati.

## 7. Commit

```powershell
git add apps/api packages/ml data/ml/.gitignore docs/phase-05-ml-review-priority.md
git status --short
git commit -m "Implement review labeling, reproducible ML training, risk inference and dashboard metrics"
git push
```

data/ml/.gitignore isključuje lokalni dataset i model iz Git istorije. Ne
komituj .env, license-sensitive dataset ili modele bez namerne provere.

Testovi koriste SQLite, simulirani GitHub i Redis, i stvarni Scikit-learn za
numerički demo trening. Test proverava da pure-Python JSON inference odgovara
sklearn predict_proba. Test migracije generiše i PostgreSQL SQL offline.
Docker/PostgreSQL/Redis server i live GitHub nisu provereni u okruženju izrade.
Na Windows-u raniji POSIX-only RQ smoke test se preskače. Sledeći blok:
React dashboard (dark teal vizuelni pravac), PR review details, ML Lab i report
download povezan sa stvarnim endpointima. RAG i autentifikacija ostaju kasnije.
