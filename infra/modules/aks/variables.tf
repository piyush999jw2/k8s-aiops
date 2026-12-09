variable "name" {
  type = string
}

variable "location" {
  type = string
}

variable "resource_group_name" {
  type = string
}

variable "subnet_id" {
  description = "Subnet for the AKS nodes"
  type        = string
}

variable "acr_id" {
  description = "ACR the nodes may pull from"
  type        = string
}

variable "vm_size" {
  type    = string
  default = "Standard_D2s_v5"
}

variable "node_count" {
  type    = number
  default = 2
}

variable "kubernetes_version" {
  description = "null = AKS default version"
  type        = string
  default     = null
}

variable "service_cidr" {
  type    = string
  default = "10.20.0.0/16"
}

variable "dns_service_ip" {
  type    = string
  default = "10.20.0.10"
}

variable "tags" {
  type    = map(string)
  default = {}
}
