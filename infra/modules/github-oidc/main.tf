# The identity GitHub Actions will use (no password)
resource "azurerm_user_assigned_identity" "ci" {
  name                = var.name
  resource_group_name = var.resource_group_name
  location            = var.location
  tags                = var.tags
}

# Trust GitHub tokens only for this repo + branch
resource "azurerm_federated_identity_credential" "github" {
  name                = "github-${replace(var.github_repo, "/", "-")}-${var.github_branch}"
  parent_id           = azurerm_user_assigned_identity.ci.id
  issuer              = "https://token.actions.githubusercontent.com"
  audience            = ["api://AzureADTokenExchange"]
  subject             = "repo:${coalesce(var.github_subject_repo, var.github_repo)}:ref:refs/heads/${var.github_branch}"
}

# Allow pushing images to our ACR, nothing else
resource "azurerm_role_assignment" "acr_push" {
  scope                = var.acr_id
  role_definition_name = "AcrPush"
  principal_id         = azurerm_user_assigned_identity.ci.principal_id
}
