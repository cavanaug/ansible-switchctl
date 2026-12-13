#!/usr/bin/python
# Copyright: (c) 2026, Homelab
# GNU General Public License v3.0+ (see https://www.gnu.org/licenses/gpl-3.0.txt)

DOCUMENTATION = r"""
module: vlans
short_description: Manage VLANs through switchctl
description:
  - Gather or configure VLANs and their tagged and untagged port memberships.
  - Check mode plans each VLAN independently. Multi-VLAN previews cannot predict side effects from another VLAN's write.
version_added: '0.1.0'
author:
  - John Cavanaugh (@cavanaug)
extends_documentation_fragment:
  - cavanaug.switchctl.switchctl
options:
  config:
    description: VLANs to manage. Required except with O(state=gathered).
    type: list
    elements: dict
    suboptions:
      vlan_id:
        description: IEEE 802.1Q VLAN ID.
        type: int
        required: true
      name:
        description: VLAN name. Required for creation. When omitted, an existing name is preserved.
        type: str
      tagged_ports:
        description: Opaque IDs of tagged member ports.
        type: list
        elements: str
      untagged_ports:
        description: Opaque IDs of untagged member ports. Adding a member may change its PVID on some switches.
        type: list
        elements: str
  state:
    description:
      - V(gathered) reads all VLANs.
      - V(merged) creates or updates listed VLANs and adds supplied ports to their existing membership.
        Empty or omitted lists leave existing membership unchanged.
      - V(replaced) sets both membership lists to the supplied values, treating omitted lists as empty.
      - V(deleted) removes only the listed VLANs. Provide only O(config[].vlan_id).
    type: str
    choices: [gathered, merged, replaced, deleted]
    default: merged
"""

EXAMPLES = r"""
- name: Add a tagged port to the staff VLAN
  cavanaug.switchctl.vlans:
    host: '192.0.2.10'
    username: automation
    config:
      - vlan_id: 120
        name: Staff
        tagged_ports: ['7']
  delegate_to: localhost

- name: Gather VLANs
  cavanaug.switchctl.vlans:
    host: "{{ ansible_host }}"
    username: "{{ switch_username | default(omit) }}"
    state: gathered
  delegate_to: localhost
"""

RETURN = r"""
before:
  description: Before state of the listed VLANs that existed, in config order.
  type: list
  elements: dict
  returned: on successful mutation or check-mode preview
after:
  description:
    - Final readback after writes, current state on a no-op, or independent previews in check mode.
    - Includes the listed VLANs that exist, in config order.
  type: list
  elements: dict
  returned: on successful mutation or check-mode preview
gathered:
  description: Configured VLANs as reported by switchctl.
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
        "vlan", "vlan_id",
        fields={
            "vlan_id": {"type": "int", "required": True},
            "name": {"type": "str"},
            "tagged_ports": {"type": "list", "elements": "str"},
            "untagged_ports": {"type": "list", "elements": "str"},
        },
        states=["gathered", "merged", "replaced", "deleted"],
    )


if __name__ == "__main__":
    main()
