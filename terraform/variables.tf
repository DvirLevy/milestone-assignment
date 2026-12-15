variable "environment_name" {
  description = "Short name of this environment, e.g. nightly or pr-42. Lowercase letters, digits and hyphens."
  type        = string

  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9-]{0,11}$", var.environment_name))
    error_message = "environment_name must be 1-12 characters: lowercase letters, digits and hyphens, starting with a letter or digit."
  }
}

variable "pipeline_run_id" {
  description = "CI pipeline run identifier. Part of every resource name and of the pipeline_run_id tag."
  type        = string

  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9-]{0,23}$", var.pipeline_run_id))
    error_message = "pipeline_run_id must be 1-24 characters: lowercase letters, digits and hyphens."
  }
}

variable "owner" {
  description = "Person or team responsible for this environment (owner tag)."
  type        = string

  validation {
    condition     = length(trimspace(var.owner)) > 0
    error_message = "owner must not be empty."
  }
}

variable "container_image" {
  description = "Full image reference, e.g. ghcr.io/<org>/briefcam-automation:<commit-sha>. Prefer an immutable tag or digest."
  type        = string

  validation {
    condition     = length(trimspace(var.container_image)) > 0
    error_message = "container_image must not be empty."
  }
}

variable "location" {
  description = "Azure region."
  type        = string
  default     = "westeurope"
}

variable "name_prefix" {
  description = "Fixed prefix of every resource name. The cleanup CLI only ever touches resources whose name starts with this value."
  type        = string
  default     = "briefcam-auto"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,13}$", var.name_prefix))
    error_message = "name_prefix must be 2-14 characters: lowercase letters, digits and hyphens, starting with a letter."
  }
}

variable "purpose" {
  description = "Value of the purpose tag. The cleanup CLI only touches resources with this exact purpose."
  type        = string
  default     = "briefcam-automation"
}

variable "ttl_hours" {
  description = "Time to live in whole hours, counted from creation_time. Written to the ttl tag."
  type        = number
  default     = 24

  validation {
    condition     = var.ttl_hours >= 1 && var.ttl_hours == floor(var.ttl_hours)
    error_message = "ttl_hours must be a whole number of hours, 1 or more."
  }
}

variable "cpu" {
  description = "vCPU cores for the container."
  type        = number
  default     = 1

  validation {
    condition     = var.cpu >= 1
    error_message = "cpu must be at least 1."
  }
}

variable "memory_gb" {
  description = "Memory in GB for the container. Headless Chrome needs at least 2."
  type        = number
  default     = 4

  validation {
    condition     = var.memory_gb >= 2
    error_message = "memory_gb must be at least 2 for headless Chrome."
  }
}

variable "environment_variables" {
  description = "Non-secret AUTOMATION_* settings passed to the container. Secrets are not supported here by design."
  type        = map(string)
  default     = {}
}

variable "registry_server" {
  description = "Private registry host (e.g. myregistry.azurecr.io). Leave null for a public image."
  type        = string
  default     = null
}

variable "registry_identity_id" {
  description = "Resource id of a user-assigned managed identity that has AcrPull on the registry. Required when registry_server is set; no registry password is ever stored."
  type        = string
  default     = null

  validation {
    condition     = (var.registry_server == null) == (var.registry_identity_id == null)
    error_message = "Set registry_server and registry_identity_id together, or neither."
  }
}
