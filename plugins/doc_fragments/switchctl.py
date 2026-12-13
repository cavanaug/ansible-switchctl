# Copyright: (c) 2026, Homelab
# GNU General Public License v3.0+ (see https://www.gnu.org/licenses/gpl-3.0.txt)


class ModuleDocFragment:
    DOCUMENTATION = r"""
requirements:
  - Linux and switchctl with API v1 on the host executing the module
notes:
  - Use a local connection or delegate to the host that runs switchctl.
  - Use a literal management IP for TRENDnet changes, including check-mode previews.
  - A task plans all requested resources before starting writes.
  - Writes are sequential and may partially succeed. No rollback is attempted.
options:
  host:
    description: Switch management host or URL accepted by switchctl.
    type: str
    required: true
  username:
    description:
      - Supply a username for devices that require one.
      - Omit it for password-only devices.
    type: str
  password:
    description:
      - Switch password. Defaults to the C(SWITCHCTL_PASSWORD) environment variable on the execution host.
      - The value is marked as secret and passed to switchctl in its environment.
    type: str
    required: true
  allow_http:
    description: Explicitly permit plain HTTP on the management network.
    type: bool
    default: false
  executable:
    description: Absolute path to switchctl, or use the default executable on PATH.
    type: path
    default: switchctl
attributes:
  check_mode:
    description: Read and plan the requested changes without applying them.
    support: full
  diff_mode:
    description: Return a diff of the requested resources when changes are planned or applied.
    support: full
"""
