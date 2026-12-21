resource "azurerm_user_assigned_identity" "this" {
  name                = var.name
  resource_group_name = var.resource_group_name
  location            = var.location
  tags                = var.tags
}

# Trust tokens from the AKS OIDC issuer for exactly one Kubernetes service account
resource "azurerm_federated_identity_credential" "this" {
  name      = "fic-${var.namespace}-${var.service_account}"
  parent_id = azurerm_user_assigned_identity.this.id
  issuer    = var.oidc_issuer_url
  audience  = ["api://AzureADTokenExchange"]
  subject   = "system:serviceaccount:${var.namespace}:${var.service_account}"
}

resource "azurerm_role_assignment" "this" {
  scope                = var.role_scope
  role_definition_name = var.role
  principal_id         = azurerm_user_assigned_identity.this.principal_id
}
