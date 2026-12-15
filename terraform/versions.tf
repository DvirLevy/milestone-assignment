terraform {
  required_version = ">= 1.9.0, < 2.0.0"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 5.16"
    }
    time = {
      source  = "hashicorp/time"
      version = "~> 0.14"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.9"
    }
  }

  # No backend block on purpose: the state backend is chosen per environment at `terraform init`
  # time (see the README, "Remote state"). Local validation runs with `-backend=false`.
}

# Credentials come from the environment (ARM_SUBSCRIPTION_ID and either OIDC or a service
# principal in the CI secret store). Nothing sensitive is ever written in these files.
provider "azurerm" {
  features {}
}
