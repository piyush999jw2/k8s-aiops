locals {
  tags = {
    project    = var.project
    env        = var.env
    managed_by = "terraform"
  }
}

module "rg" {
  source   = "../../modules/resource-group"
  name     = "rg-${var.project}-${var.env}"
  location = var.location
  tags     = local.tags
}

module "network" {
  source              = "../../modules/network"
  name                = "vnet-${var.project}-${var.env}"
  location            = module.rg.location
  resource_group_name = module.rg.name
  address_space       = ["10.10.0.0/16"]

  subnets = {
    "snet-aks" = { address_prefixes = ["10.10.1.0/24"] }
  }

  tags = local.tags
}

resource "random_string" "suffix" {
  length  = 5
  upper   = false
  special = false
}

module "acr" {
  source              = "../../modules/acr"
  name                = "acr${var.project}${var.env}${random_string.suffix.result}"
  resource_group_name = module.rg.name
  location            = module.rg.location
  tags                = local.tags
}

module "aks" {
  source              = "../../modules/aks"
  name                = "aks-${var.project}-${var.env}"
  location            = module.rg.location
  resource_group_name = module.rg.name
  subnet_id           = module.network.subnet_ids["snet-aks"]
  acr_id              = module.acr.id
  vm_size             = "Standard_D2s_v5"
  node_count          = 2
  tags                = local.tags
}

module "github_oidc" {
  source              = "../../modules/github-oidc"
  name                = "id-github-ci"
  resource_group_name = module.rg.name
  location            = module.rg.location
  acr_id              = module.acr.id
  github_repo         = "piyush999jw2/k8s-aiops"
  github_branch       = "main"
  github_subject_repo = "piyush999jw2@168752419/k8s-aiops@1489662047"
  tags                = local.tags
}

module "kyverno_identity" {
  source              = "../../modules/workload-identity"
  name                = "id-kyverno"
  resource_group_name = module.rg.name
  location            = module.rg.location
  oidc_issuer_url     = module.aks.oidc_issuer_url
  namespace           = "kyverno"
  service_account     = "kyverno-admission-controller"
  role                = "AcrPull"
  role_scope          = module.acr.id
  tags                = local.tags
}
