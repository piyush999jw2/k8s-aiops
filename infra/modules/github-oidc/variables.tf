variable "name" {
  type = string
}

variable "resource_group_name" {
  type = string
}

variable "location" {
  type = string
}

variable "acr_id" {
  description = "ACR the pipeline may push to"
  type        = string
}

variable "github_repo" {
  description = "owner/repo, e.g. piyush999jw2/k8s-aiops"
  type        = string
}

variable "github_branch" {
  type    = string
  default = "main"
}

variable "tags" {
  type    = map(string)
  default = {}
}
variable "github_subject_repo" {
  description = "Repo part of the OIDC subject as GitHub sends it, e.g. owner@id/repo@id. Defaults to github_repo."
  type        = string
  default     = null
}
