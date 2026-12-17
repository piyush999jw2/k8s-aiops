output "client_id" {
  description = "Put this in GitHub as AZURE_CLIENT_ID"
  value       = azurerm_user_assigned_identity.ci.client_id
}

output "principal_id" {
  value = azurerm_user_assigned_identity.ci.principal_id
}
