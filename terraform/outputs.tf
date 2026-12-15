output "resource_group_name" {
  description = "Resource group holding the environment; deleting it removes everything."
  value       = azurerm_resource_group.this.name
}

output "container_group_name" {
  description = "Name of the container group running the automation."
  value       = azurerm_container_group.this.name
}

output "tags" {
  description = "Metadata tags applied to every resource."
  value       = local.tags
}

output "expires_at" {
  description = "creation_time + ttl, in the same format and unit the cleanup CLI uses."
  value       = timeadd(time_static.creation.rfc3339, "${var.ttl_hours}h")
}
