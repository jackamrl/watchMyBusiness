# Tableau de bord public : même image que les jobs, commande « web ».
# Lecture du dataset + écriture limitée à la table `corrections`, et droit
# de lancer le job de réentraînement. Gemini seulement si Watchy est activé.

resource "google_service_account" "web" {
  account_id   = "wmb-web"
  display_name = "WatchMyBusiness — tableau de bord"
  depends_on   = [google_project_service.apis]
}

resource "google_project_iam_member" "web" {
  for_each = toset([
    "roles/bigquery.jobUser",
    "roles/logging.logWriter",
  ])
  project = var.projet
  role    = each.value
  member  = google_service_account.web.member
}

# dataEditor : corrections + tables de transit du MERGE (fusionner). Un seul secret
# lisible, le code d'accès du gérant ; pas d'accès à Gemini.
resource "google_bigquery_dataset_iam_member" "web" {
  dataset_id = google_bigquery_dataset.wmb.dataset_id
  role       = "roles/bigquery.dataEditor"
  member     = google_service_account.web.member
}

# Watchy (var.watchy_actif, désactivé par défaut) : lecture du modèle et secours Gemini.
resource "google_storage_bucket_iam_member" "web_watchy" {
  count  = var.watchy_actif ? 1 : 0
  bucket = google_storage_bucket.modeles.name
  role   = "roles/storage.objectViewer"
  member = google_service_account.web.member
}

resource "google_project_iam_member" "web_watchy_gemini" {
  count   = var.watchy_actif && !var.gemini_par_cle ? 1 : 0
  project = var.projet
  role    = "roles/aiplatform.user"
  member  = google_service_account.web.member
}

resource "google_secret_manager_secret_iam_member" "web_watchy_gemini" {
  count     = var.watchy_actif && var.gemini_par_cle ? 1 : 0
  secret_id = google_secret_manager_secret.secrets["gemini-api-key"].id
  role      = "roles/secretmanager.secretAccessor"
  member    = google_service_account.web.member
}

locals {
  watchy_env = {
    WATCHY_PAQUET = "gs://${google_storage_bucket.modeles.name}/${var.watchy_version}/"
    WATCHY_GEMINI = "1"
    MODELE_GEMINI = var.modele_gemini
    REGION_GEMINI = var.region_gemini
    SECRET_GEMINI = var.gemini_par_cle ? "gemini-api-key" : ""
  }
}

resource "google_cloud_run_v2_job_iam_member" "web_jobs" {
  for_each = toset(["boucle", "collecte", "analyse"])
  name     = google_cloud_run_v2_job.jobs[each.key].name
  location = var.region
  role     = "roles/run.invoker"
  member   = google_service_account.web.member
}

# Même droit, nouvelle adresse : sans ce bloc, Terraform le détruirait après l'avoir recréé.
moved {
  from = google_cloud_run_v2_job_iam_member.web_boucle
  to   = google_cloud_run_v2_job_iam_member.web_jobs["boucle"]
}

# Onboarding : lancer la collecte pour UN établissement passe par une surcharge
# d'environnement, que run.invoker n'autorise pas (erreur 502 sans ce rôle).
resource "google_cloud_run_v2_job_iam_member" "web_collecte_ciblee" {
  name     = google_cloud_run_v2_job.jobs["collecte"].name
  location = var.region
  role     = "roles/run.jobsExecutorWithOverrides"
  member   = google_service_account.web.member
}

resource "google_cloud_run_v2_service" "web" {
  name                = "wmb-web"
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = false

  template {
    service_account                  = google_service_account.web.email
    max_instance_request_concurrency = 40

    scaling {
      min_instance_count = 0
      max_instance_count = 2
    }

    containers {
      image = local.image
      args  = ["web"]

      ports {
        container_port = 8080
      }

      resources {
        limits = {
          cpu    = "1"
          memory = var.watchy_actif ? "1Gi" : "512Mi" # PyTorch + modèle Watchy
        }
        cpu_idle = true
      }

      env {
        name  = "GOOGLE_CLOUD_PROJECT"
        value = var.projet
      }
      env {
        name  = "REGION"
        value = var.region
      }
      env {
        name  = "DATASET"
        value = google_bigquery_dataset.wmb.dataset_id
      }
      env {
        name  = "BUCKET_MODELES"
        value = google_storage_bucket.modeles.name
      }
      env {
        name  = "VERSION_MODELE"
        value = var.version_modele
      }
      env {
        name  = "MOTEUR_ANALYSE"
        value = var.moteur_analyse
      }
      env {
        name  = "SEUIL_CONFIANCE"
        value = "0.92"
      }
      env {
        name  = "MODELE_MAISON"
        value = "gs://${google_storage_bucket.modeles.name}/${var.version_modele}/"
      }
      env {
        name  = "BOUCLE_SEUIL"
        value = tostring(var.boucle_seuil)
      }
      env {
        name  = "JOB_BOUCLE"
        value = "wmb-boucle"
      }
      env {
        name  = "JOB_COLLECTE"
        value = "wmb-collecte"
      }
      env {
        name  = "JOB_ANALYSE"
        value = "wmb-analyse"
      }
      dynamic "env" {
        for_each = { for k, v in local.watchy_env : k => v if var.watchy_actif }
        content {
          name  = env.key
          value = env.value
        }
      }

      startup_probe {
        http_get {
          path = "/api/sante"
        }
      }
    }
  }

  # L'image est changée par le déploiement (GitHub Actions ou deployer.ps1) : sans cette
  # règle, chaque `terraform apply` remettrait une ancienne version en ligne.
  lifecycle {
    ignore_changes = [client, client_version, template[0].containers[0].image]
  }

  depends_on = [
    google_project_iam_member.web,
    google_bigquery_dataset_iam_member.web,
    google_cloud_run_v2_job_iam_member.web_jobs,
  ]
}

resource "google_cloud_run_v2_service_iam_member" "public" {
  name     = google_cloud_run_v2_service.web.name
  location = var.region
  role     = "roles/run.invoker"
  member   = "allUsers"
}
