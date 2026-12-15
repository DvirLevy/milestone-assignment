# Temporary, isolated environment that runs the automation container once and stops.

# Set once when the resource is first created and never recomputed, so the creation_time tag
# stays identical on every later plan/apply. (timestamp() would change on every run.)
resource "time_static" "creation" {}

# Short suffix: two environments with the same name and run id (e.g. a re-run) cannot collide.
resource "random_string" "suffix" {
  length  = 4
  lower   = true
  upper   = false
  numeric = true
  special = false
}

locals {
  # <prefix>-<environment>-<run id>-<suffix>; the validations in variables.tf keep this <= 57
  # characters, inside the 63-character limit of a container group name.
  name = "${var.name_prefix}-${var.environment_name}-${var.pipeline_run_id}-${random_string.suffix.result}"

  # Metadata contract shared with tools/cleanup (see the README):
  #   creation_time: ISO-8601 UTC with a trailing Z, second precision
  #   ttl:           whole hours, as a string (Azure tag values are strings)
  tags = {
    owner           = var.owner
    purpose         = var.purpose
    creation_time   = time_static.creation.rfc3339
    ttl             = tostring(var.ttl_hours)
    pipeline_run_id = var.pipeline_run_id
  }

  use_private_registry = var.registry_server != null
}

resource "azurerm_resource_group" "this" {
  name     = local.name
  location = var.location
  tags     = local.tags
}

resource "azurerm_container_group" "this" {
  name                = local.name
  location            = azurerm_resource_group.this.location
  resource_group_name = azurerm_resource_group.this.name
  os_type             = "Linux"
  # The workload only makes outbound calls; there is nothing to expose.
  ip_address_type = "None"
  # Run to completion once. "Always" (the default) would restart a finished test run forever.
  restart_policy = "Never"
  tags           = local.tags

  container {
    name   = "automation"
    image  = var.container_image
    cpu    = var.cpu
    memory = var.memory_gb

    environment_variables = merge(
      { AUTOMATION_PIPELINE_RUN_ID = var.pipeline_run_id },
      var.environment_variables,
    )
  }

  dynamic "identity" {
    for_each = local.use_private_registry ? [1] : []
    content {
      type         = "UserAssigned"
      identity_ids = [var.registry_identity_id]
    }
  }

  dynamic "image_registry_credential" {
    for_each = local.use_private_registry ? [1] : []
    content {
      server                    = var.registry_server
      user_assigned_identity_id = var.registry_identity_id
    }
  }
}
