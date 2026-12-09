variable "name" {
  description = "VNet name"
  type        = string
}

variable "location" {
  type = string
}

variable "resource_group_name" {
  type = string
}

variable "address_space" {
  description = "VNet address ranges"
  type        = list(string)
}

variable "subnets" {
  description = "Subnets to create: name => address prefixes"
  type = map(object({
    address_prefixes = list(string)
  }))
}

variable "tags" {
  type    = map(string)
  default = {}
}
