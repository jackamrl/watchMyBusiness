resource "google_artifact_registry_repository" "depot" {
  repository_id = "watchmybusiness"
  location      = var.region
  format        = "DOCKER"

  cleanup_policies {
    id     = "garder-10-dernieres"
    action = "KEEP"
    most_recent_versions {
      keep_count = 10
    }
  }

  depends_on = [google_project_service.apis]
}

locals {
  image = "${var.region}-docker.pkg.dev/${var.projet}/${google_artifact_registry_repository.depot.repository_id}/pipeline:${var.image_tag}"

  # Un seul conteneur, plusieurs jobs : seule la commande change.
  jobs = {
    # 2Gi : une collecte ciblée enchaîne l'analyse par le modèle maison.
    collecte = { args = ["collecte"], timeout = "1800s", memoire = "2Gi" }
    analyse  = { args = ["analyse"], timeout = "1800s", memoire = "2Gi" }
    rapport  = { args = ["rapport"], timeout = "900s", memoire = "512Mi" }
    # Réentraînement léger CPU + reclassement des avis (boucle de feedback).
    boucle = { args = ["boucle"], timeout = "3600s", memoire = "4Gi" }
  }

  environnement = {
    GOOGLE_CLOUD_PROJECT = var.projet
    REGION               = var.region
    DATASET              = google_bigquery_dataset.wmb.dataset_id
    BUCKET_BRUT          = google_storage_bucket.brut.name
    BUCKET_MODELES       = google_storage_bucket.modeles.name
    MODELE_GEMINI        = var.modele_gemini
    REGION_GEMINI        = var.region_gemini
    FUSEAU               = var.fuseau
    SMTP_HOTE            = var.smtp.hote
    SMTP_PORT            = tostring(var.smtp.port)
    SMTP_UTILISATEUR     = var.smtp.utilisateur
    EMAIL_EXPEDITEUR     = var.smtp.expediteur
    MOTEUR_ANALYSE       = var.moteur_analyse
    MODELE_MAISON        = "gs://${google_storage_bucket.modeles.name}/${var.version_modele}/"
    VERSION_MODELE       = var.version_modele
    SECRET_GEMINI        = var.gemini_par_cle ? "gemini-api-key" : ""
    BOUCLE_SEUIL         = tostring(var.boucle_seuil)
    JOB_BOUCLE           = "wmb-boucle"
  }
}

resource "google_cloud_run_v2_job" "jobs" {
  for_each            = local.jobs
  name                = "wmb-${each.key}"
  location            = var.region
  deletion_protection = false

  template {
    task_count = 1

    template {
      service_account = google_service_account.pipeline.email
      timeout         = each.value.timeout
      max_retries     = 1

      containers {
        image = local.image
        args  = each.value.args

        resources {
          limits = {
            cpu    = "1"
            memory = each.value.memoire
          }
        }

        dynamic "env" {
          for_each = local.environnement
          content {
            name  = env.key
            value = env.value
          }
        }
      }
    }
  }

  # L'image est changée par le déploiement (GitHub Actions ou deployer.ps1) : sans cette
  # règle, chaque `terraform apply` remettrait une ancienne version en ligne.
  lifecycle {
    ignore_changes = [client, client_version, template[0].template[0].containers[0].image]
  }

  depends_on = [
    google_project_iam_member.pipeline,
    google_bigquery_dataset_iam_member.pipeline,
    google_storage_bucket_iam_member.pipeline,
  ]
}
