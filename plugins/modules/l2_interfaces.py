#!/usr/bin/python
# Copyright: (c) 2026, Homelab
# GNU General Public License v3.0+ (see https://www.gnu.org/licenses/gpl-3.0.txt)

DOCUMENTATION = r"""
module: l2_interfaces
short_description: Manage interface PVID and frame admission through switchctl
description:
  - Gather or merge Layer 2 settings on existing interfaces.
  - Omitted settings stay as they are. Replacement and deletion are unsupported because switchctl does not expose a port reset.
  - VLAN membership is managed with M(cavanaug.switchctl.vlans).
version_added: '0.1.0'
author:
  - John Cavanaugh (@cavanaug)
extends_documentation_fragment:
  - cavanaug.switchctl.switchctl
options:
  config:
    description: Interfaces to manage. Required with O(state=merged).
    type: list
    elements: dict
    suboptions:
      port:
        description: Opaque interface ID reported by the switch.
        type: str
        required: true
      pvid:
        description: Port VLAN ID for classifying untagged ingress frames.
        type: int
      admission:
        description: Frame admission mode as reported by switchctl. Accepted values depend on firmware.
        type: str
  state:
    description: V(gathered) reads interface settings. V(merged) updates only supplied settings.
    type: str
    choices: [gathered, merged]
    default: merged
"""

EXAMPLES = r"""
- name: Set the PVID of an existing interface
  cavanaug.switchctl.l2_interfaces:
    host: '192.0.2.10'
    username: automation
    config:
      - port: '7'
        pvid: 120
  delegate_to: localhost
"""

RETURN = r"""
before:
  description: Layer 2 settings of the listed interfaces before the operation, in config order.
  type: list
  elements: dict
  returned: on successful mutation or check-mode preview
after:
  description: Verified or predicted Layer 2 settings, in config order.
  type: list
  elements: dict
  returned: on successful mutation or check-mode preview
gathered:
  description: Reported Layer 2 settings. Fields unreported by the switch are omitted.
  type: list
  elements: dict
  returned: when O(state=gathered)
error_code:
  description: Stable switchctl API code or a local transport or validation error code.
  type: str
  returned: on API failure
"""

from ansible_collections.cavanaug.switchctl.plugins.module_utils.resources import run_module


def main():
    run_module(
        "interface", "port",
        fields={
            "port": {"type": "str", "required": True},
            "pvid": {"type": "int"},
            "admission": {"type": "str"},
        },
        states=["gathered", "merged"],
    )


if __name__ == "__main__":
    main()
