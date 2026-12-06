<#
Deploy KaamAI to Google Cloud: one Cloud Run service (API + voice WebSocket + web app),
Cloud SQL Postgres, Memorystore Redis, a Cloud Storage bucket for bill photos, Secret Manager.

    ./infra/deploy.ps1 -Project my-project                 # create what's missing, build, deploy
    ./infra/deploy.ps1 -Project my-project -Step deploy    # rebuild and redeploy only
    ./infra/deploy.ps1 -Project my-project -Step seed      # reset the demo data (wipes the DB!)

Every step skips resources that already exist, so it is safe to run again.
Needs: gcloud signed in (gcloud auth login), billing linked to the project,
and GEMINI_API_KEY in backend/.env (copied into Secret Manager, never into the image).
#>
param(
    [Parameter(Mandatory)] [string] $Project,
    [string] $Region = "asia-south1",
    [ValidateSet("all", "infra", "deploy", "seed")] [string] $Step = "all",
    [string] $UseImage = ""   # skip the build and use this already-pushed image
)
$ErrorActionPreference = "Stop"
$Root = Split-Path $PSScriptRoot -Parent
if (-not (Get-Command gcloud -ErrorAction SilentlyContinue)) {
    $env:PATH += ";$env:LOCALAPPDATA\Google\Cloud SDK\google-cloud-sdk\bin"  # fresh install, shell not restarted
}

$Service = "kaamai"
$Sql = "kaamai-db"
$RedisName = "kaamai-redis"
$Bucket = "$Project-kaamai-uploads"
$Repo = "kaamai"
$Sa = "kaamai-run@$Project.iam.gserviceaccount.com"
$Image = "$Region-docker.pkg.dev/$Project/$Repo/app"

function G {
    $ErrorActionPreference = "Continue"  # gcloud reports progress on stderr; judge by exit code
    & gcloud @args --project $Project --quiet
    if ($LASTEXITCODE) { throw "gcloud $($args -join ' ') failed" }
}
function Exists {
    # Windows PowerShell turns redirected native stderr into errors; don't let "not found" stop the script.
    $ErrorActionPreference = "Continue"
    & gcloud @args --project $Project --quiet *> $null
    return -not $LASTEXITCODE
}
function Say($m) { Write-Host "`n== $m" -ForegroundColor Cyan }

function Read-EnvValue($name) {
    $line = Get-Content "$Root/backend/.env" | Where-Object { $_ -match "^$name=" } | Select-Object -First 1
    if ($line) { return $line.Substring($name.Length + 1).Trim() }
}

function Set-Secret($name, $value) {
    if (-not (Exists secrets describe $name)) { G secrets create $name --replication-policy=automatic }
    $tmp = New-TemporaryFile
    try {
        [IO.File]::WriteAllText($tmp, $value)  # no trailing newline
        G secrets versions add $name --data-file=$tmp
    } finally { Remove-Item $tmp -Force }
}

function Invoke-Infra {
    Say "APIs"
    G services enable run.googleapis.com sqladmin.googleapis.com redis.googleapis.com secretmanager.googleapis.com `
        artifactregistry.googleapis.com cloudbuild.googleapis.com compute.googleapis.com storage.googleapis.com translate.googleapis.com

    Say "Cloud SQL (Postgres 16) and Memorystore (Redis 7), created in parallel"
    if (-not (Exists sql instances describe $Sql)) {
        G sql instances create $Sql --database-version=POSTGRES_16 --edition=ENTERPRISE --tier=db-g1-small `
            --region=$Region --storage-size=10 --storage-auto-increase --availability-type=zonal --async
    }
    if (-not (Exists redis instances describe $RedisName --region=$Region)) {
        G redis instances create $RedisName --size=1 --region=$Region --tier=basic --redis-version=redis_7_0 `
            --network=default --async
    }

    Say "Artifact Registry, bucket, service account"
    if (-not (Exists artifacts repositories describe $Repo --location=$Region)) {
        G artifacts repositories create $Repo --repository-format=docker --location=$Region
    }
    if (-not (Exists storage buckets describe "gs://$Bucket")) {
        G storage buckets create "gs://$Bucket" --location=$Region --uniform-bucket-level-access
    }
    if (-not (Exists iam service-accounts describe $Sa)) {
        G iam service-accounts create kaamai-run --display-name="KaamAI Cloud Run"
    }
    foreach ($role in "roles/cloudsql.client", "roles/secretmanager.secretAccessor", "roles/cloudtranslate.user") {
        G projects add-iam-policy-binding $Project --member="serviceAccount:$Sa" --role=$role --condition=None | Out-Null
    }
    G storage buckets add-iam-policy-binding "gs://$Bucket" --member="serviceAccount:$Sa" --role=roles/storage.objectAdmin | Out-Null

    Say "Waiting for Cloud SQL (first creation takes about 10 minutes)"
    do { Start-Sleep 20; $state = & gcloud sql instances describe $Sql --project $Project --format="value(state)" } while ($state -ne "RUNNABLE")
    if (-not (Exists sql databases describe kaamai --instance=$Sql)) { G sql databases create kaamai --instance=$Sql }

    Say "Secrets"
    if (-not (Exists secrets describe kaamai-database-url)) {
        $pw = -join ((1..32) | ForEach-Object { "{0:x}" -f (Get-Random -Maximum 16) })
        if (Exists sql users describe kaam --instance=$Sql) { G sql users set-password kaam --instance=$Sql --password=$pw }
        else { G sql users create kaam --instance=$Sql --password=$pw }
        Set-Secret kaamai-database-url "postgresql+asyncpg://kaam:$pw@/kaamai?host=/cloudsql/${Project}:${Region}:$Sql"
    }
    if (-not (Exists secrets describe kaamai-gemini-key)) {
        $key = Read-EnvValue GEMINI_API_KEY
        if (-not $key) { throw "GEMINI_API_KEY is empty in backend/.env" }
        Set-Secret kaamai-gemini-key $key
    }
    if (-not (Exists secrets describe kaamai-auth-secret)) {
        $bytes = New-Object byte[] 48; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
        Set-Secret kaamai-auth-secret ([Convert]::ToBase64String($bytes))
    }

    Say "Waiting for Memorystore"
    do { Start-Sleep 20; $state = & gcloud redis instances describe $RedisName --region=$Region --project $Project --format="value(state)" } while ($state -ne "READY")
}

function Get-RedisUrl {
    $hostIp = & gcloud redis instances describe $RedisName --region=$Region --project $Project --format="value(host)"
    $port = & gcloud redis instances describe $RedisName --region=$Region --project $Project --format="value(port)"
    return "redis://${hostIp}:$port/0"
}

function Build-Image {
    if ($UseImage) { return $UseImage }
    $tag = "$Image`:$(Get-Date -Format 'yyyyMMdd-HHmmss')"
    Say "Building $tag with Cloud Build"
    G builds submit $Root --region=$Region --tag=$tag | Out-Host  # keep the log out of the return value
    return $tag
}

$Secrets = "DATABASE_URL=kaamai-database-url:latest,GEMINI_API_KEY=kaamai-gemini-key:latest,AUTH_SECRET=kaamai-auth-secret:latest"
$Connection = "${Project}:${Region}:$Sql"

function Invoke-Seed($tag) {
    Say "Migrate and seed (Cloud Run job)"
    $jobArgs = @("--image=$tag", "--region=$Region", "--service-account=$Sa", "--set-cloudsql-instances=$Connection",
        "--set-secrets=$Secrets", "--set-env-vars=REDIS_URL=$(Get-RedisUrl),MEMORY_ENABLED=false",
        "--network=default", "--subnet=default", "--vpc-egress=private-ranges-only",
        "--memory=1Gi", "--task-timeout=900", "--max-retries=0",
        "--command=sh", "--args=scripts/init_db.sh")
    if (Exists run jobs describe kaamai-seed --region=$Region) { G run jobs update kaamai-seed @jobArgs }
    else { G run jobs create kaamai-seed @jobArgs }
    G run jobs execute kaamai-seed --region=$Region --wait
}

function Invoke-Migrate($tag) {
    Say "Migrate (Cloud Run job)"
    $jobArgs = @("--image=$tag", "--region=$Region", "--service-account=$Sa", "--set-cloudsql-instances=$Connection",
        "--set-secrets=$Secrets", "--memory=1Gi", "--task-timeout=600", "--max-retries=0",
        "--command=alembic", "--args=upgrade,head")
    if (Exists run jobs describe kaamai-migrate --region=$Region) { G run jobs update kaamai-migrate @jobArgs }
    else { G run jobs create kaamai-migrate @jobArgs }
    G run jobs execute kaamai-migrate --region=$Region --wait
}

function Get-FirebaseEnv {
    # Public Firebase web config from backend/.env; empty values leave Firebase sign-in off.
    $mode = Read-EnvValue AUTH_MODE
    if (-not $mode) { $mode = "simple" }
    $pairs = @("AUTH_MODE=$mode")
    foreach ($k in "FIREBASE_PROJECT_ID", "FIREBASE_API_KEY", "FIREBASE_AUTH_DOMAIN", "FIREBASE_APP_ID") {
        $v = Read-EnvValue $k
        if ($v) { $pairs += "$k=$v" }
    }
    return $pairs -join ","
}

function Initialize-AdminKey {
    # The key for the platform admin page (/admin). Made once, random; read it with:
    #   gcloud secrets versions access latest --secret=kaamai-admin-key --project <project-id>
    if (-not (Exists secrets describe kaamai-admin-key)) {
        $bytes = New-Object byte[] 32; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
        Set-Secret kaamai-admin-key ([Convert]::ToBase64String($bytes).TrimEnd("=").Replace("+", "-").Replace("/", "_"))
    }
}

function Invoke-Deploy($tag) {
    Initialize-AdminKey
    Say "Deploying Cloud Run service $Service"
    # Scales from 1 to 5 instances: live events and approvals cross instances over Redis pub/sub.
    # min 1 avoids a cold start on the voice socket; concurrency 40 because a voice call holds a
    # slot for minutes. 5 instances x 9 DB connections stays under db-g1-small's 50.
    G run deploy $Service --image=$tag --region=$Region --service-account=$Sa --allow-unauthenticated `
        --add-cloudsql-instances=$Connection --set-secrets="$Secrets,ADMIN_KEY=kaamai-admin-key:latest" `
        --set-env-vars="REDIS_URL=$(Get-RedisUrl),UPLOAD_DIR=/mnt/uploads,MEMORY_ENABLED=true,STRICT_CONFIRM=true,$(Get-FirebaseEnv)" `
        --network=default --subnet=default --vpc-egress=private-ranges-only `
        --add-volume="name=uploads,type=cloud-storage,bucket=$Bucket" --add-volume-mount="volume=uploads,mount-path=/mnt/uploads" `
        --min-instances=1 --max-instances=5 --cpu=1 --memory=1Gi --concurrency=40 --timeout=3600 --cpu-boost `
        --session-affinity --execution-environment=gen2 --port=8080
    $url = & gcloud run services describe $Service --region=$Region --project $Project --format="value(status.url)"
    Say "Live at $url"
}

switch ($Step) {
    "infra"  { Invoke-Infra }
    "seed"   { $t = Build-Image; Invoke-Seed $t }
    "deploy" { $t = Build-Image; Invoke-Migrate $t; Invoke-Deploy $t }
    "all"    { Invoke-Infra; $t = Build-Image; Invoke-Seed $t; Invoke-Deploy $t }
}
