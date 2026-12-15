# Déploiement depuis GitHub Actions, sans clé : GitHub prouve son identité par un jeton
# OIDC de courte durée (Workload Identity Federation).
# Accepté seulement pour ce dépôt, sur la branche main. Les identifiants numériques
# résistent à un renommage du dépôt, ou à la reprise de son nom par quelqu'un d'autre.

locals {
  depot_github_id = "1353896440" # github.com/jackamrl/watchMyBusiness
}

resource "google_iam_workload_identity_pool" "github" {
  workload_identity_pool_id = "github"
  display_name              = "GitHub Actions"
  depends_on                = [google_project_service.apis]
}

resource "google_iam_workload_identity_pool_provider" "depot" {
  workload_identity_pool_id          = google_iam_workload_identity_pool.github.workload_identity_pool_id
  workload_identity_pool_provider_id = "depot"
  display_name                       = "watchMyBusiness, branche main"

  attribute_mapping = {
    "google.subject"          = "assertion.sub"
    "attribute.repository_id" = "assertion.repository_id"
  }
  attribute_condition = "assertion.repository_id == '${local.depot_github_id}' && assertion.ref == 'refs/heads/main'"

  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }
}

resource "google_service_account" "deploiement" {
  account_id   = "wmb-deploiement"
  display_name = "WatchMyBusiness — déploiement GitHub"
  depends_on   = [google_project_service.apis]
}

resource "google_service_account_iam_member" "github_deploiement" {
  service_account_id = google_service_account.deploiement.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github.name}/attribute.repository_id/${local.depot_github_id}"
}

# Droits limités à : publier une image, changer l'image du site et des jobs.
# Pas d'accès aux secrets, à BigQuery, aux droits IAM ni à l'état Terraform.
resource "google_artifact_registry_repository_iam_member" "deploiement" {
  repository = google_artifact_registry_repository.depot.name
  location   = var.region
  role       = "roles/artifactregistry.writer"
  member     = google_service_account.deploiement.member
}

resource "google_cloud_run_v2_service_iam_member" "deploiement" {
  name     = google_cloud_run_v2_service.web.name
  location = var.region
  role     = "roles/run.developer"
  member   = google_service_account.deploiement.member
}

resource "google_cloud_run_v2_job_iam_member" "deploiement" {
  for_each = google_cloud_run_v2_job.jobs
  name     = each.value.name
  location = var.region
  role     = "roles/run.developer"
  member   = google_service_account.deploiement.member
}

# Cloud Run exige ce droit pour lancer une version sous l'identité du site ou des jobs.
resource "google_service_account_iam_member" "deploiement_agit_comme" {
  for_each = {
    web      = google_service_account.web.name
    pipeline = google_service_account.pipeline.name
  }
  service_account_id = each.value
  role               = "roles/iam.serviceAccountUser"
  member             = google_service_account.deploiement.member
}
