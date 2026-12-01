"""Scenario specification: the YAML in ``scenarios/*.yaml`` that seeds a synthetic domain."""

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from professor.errors import ScenarioError
from professor.paths import default_scenarios_dir
from professor.scenario.entra import EntraSpec

RESERVED_TLDS = (".TEST", ".EXAMPLE", ".INVALID")
"""RFC 2606 reserved TLDs. Synthetic domains must use one so they can never be real."""


class MisconfigSpec(BaseModel):
    """How many of each common misconfiguration to plant."""

    model_config = ConfigDict(extra="forbid")

    helpdesk_reset_fraction: float = Field(0.25, ge=0, le=1)
    helpdesk_reset_admins: int = Field(1, ge=0)
    domain_users_rdp_servers: int = Field(2, ge=0)
    da_sessions_on_servers: int = Field(2, ge=0)
    admin_sessions_on_workstations: int = Field(2, ge=0)
    stale_acl_grants: int = Field(6, ge=0)
    dcsync_service_account: bool = True
    laps_readers: bool = True
    svc_delegation_to_dc: int = Field(1, ge=0)
    rbcd_grants: int = Field(1, ge=0)
    it_admins_add_member_server_admins: bool = True
    gpo_editors: bool = True
    legacy_wrapper_groups: int = Field(3, ge=0)


class ScenarioSpec(BaseModel):
    """A seeded synthetic Active Directory domain, optionally with an Entra ID tenant."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    title: str
    description: str
    seed: int = 0
    domain: str
    staff_users: int = Field(ge=4)
    admin_users: int = Field(ge=1)
    domain_admins: int = Field(ge=1)
    service_accounts: int = Field(ge=1, le=12)
    workstations: int = Field(ge=1)
    servers: int = Field(ge=2)
    domain_controllers: int = Field(1, ge=1)
    departments: list[str] = Field(min_length=1)
    disabled_fraction: float = Field(0.05, ge=0, lt=1)
    misconfig: MisconfigSpec = Field(default_factory=MisconfigSpec)
    entra: EntraSpec | None = None
    """Optional Entra ID tenant synced with the domain (hybrid scenarios)."""

    @field_validator("domain")
    @classmethod
    def _reserved_domain(cls, value: str) -> str:
        upper = value.upper()
        if not upper.endswith(RESERVED_TLDS):
            raise ValueError(f"synthetic domains must end in one of {RESERVED_TLDS}")
        return upper


def scenario_path(name: str) -> Path:
    """Path of the shipped scenario ``name`` (``royal-mint`` -> ``royal_mint.yaml``)."""
    return default_scenarios_dir() / f"{name.replace('-', '_')}.yaml"


def load_spec(name_or_path: str | Path) -> ScenarioSpec:
    """Load a scenario by shipped name or by file path."""
    path = Path(name_or_path)
    if not path.suffix:
        path = scenario_path(str(name_or_path))
    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ScenarioError(f"cannot read scenario {path}: {exc}") from exc
    try:
        return ScenarioSpec.model_validate(doc)
    except ValidationError as exc:
        raise ScenarioError(f"invalid scenario {path}: {exc}") from exc
