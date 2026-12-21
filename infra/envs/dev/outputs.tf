output "resource_group_name" {
  value = module.rg.name
}

output "vnet_name" {
  value = module.network.vnet_name
}

output "aks_subnet_id" {
  value = module.network.subnet_ids["snet-aks"]
}

output "acr_login_server" {
  value = module.acr.login_server
}

output "aks_name" {
  value = module.aks.name
}

output "aks_node_resource_group" {
  value = module.aks.node_resource_group
}

output "github_ci_client_id" {
  value = module.github_oidc.client_id
}

output "kyverno_client_id" {
  value = module.kyverno_identity.client_id
}
