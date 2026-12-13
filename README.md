# `cavanaug.switchctl`

**Automate repeatable switch changes with the playbooks you already use.**

`cavanaug.switchctl` was created for people who manage affordable switches in
homelabs, small businesses, and schools and want repeatable VLAN and port
configuration. Gather inventory, add VLAN memberships, or configure port
settings with the same Ansible resource modules across supported models.
Use check and diff mode to preview changes before applying them, and
inspect the structured before and after results.

The modules call the separately installed `switchctl` CLI through its v1
JSON API. The CLI handles device-specific communication and firmware
capabilities, so one playbook can use the same modules without requiring
Ansible `network_cli` or `httpapi` drivers.

The planned standalone repository for **ansible-switchctl** is
<https://github.com/cavanaug/ansible-switchctl>.

## Install

Use `ansible-core` 2.17 or newer with a supported Python version. From a
local collection checkout (the directory containing `galaxy.yml`), build
and install an artifact:

```sh
package_dir=$(mktemp -d)
ansible-galaxy collection build --output-path "$package_dir"
ansible-galaxy collection install --offline "$package_dir"/cavanaug-switchctl-*.tar.gz
ansible-doc cavanaug.switchctl.vlans cavanaug.switchctl.interfaces cavanaug.switchctl.l2_interfaces
```

If you already have a collection tarball, pass its path directly to
`ansible-galaxy collection install --offline`.

Install the **switchctl** CLI separately from a source checkout or binary
that supports JSON API v1. Its planned repository is
<https://github.com/cavanaug/switchctl>. The machine executing the module must
run Linux, have the binary on `PATH` (or set `executable` to its absolute
path), and be able to reach the switch. Use `connection: local` to run on
the controller, or delegate to an execution host that meets these requirements.

Supply `username` for switches that require one; omit it for password-only
devices. Pass the switch password via `SWITCHCTL_PASSWORD` in the execution
environment or via the `password` option sourced from Ansible Vault. The
module marks the password `no_log` and passes it to the CLI in the subprocess
environment. `allow_http` defaults to `false`.

If you used the development name `homelab.switchctl`, update the FQCNs in
your playbooks and install the renamed collection.

## Resources

| Module | States | Managed configuration |
| --- | --- | --- |
| `cavanaug.switchctl.vlans` | `gathered`, `merged`, `replaced`, `deleted` | VLAN name, tagged and untagged membership |
| `cavanaug.switchctl.interfaces` | `gathered`, `merged` | Port description and administrative `enabled` state |
| `cavanaug.switchctl.l2_interfaces` | `gathered`, `merged` | Port VLAN ID (`pvid`) and frame `admission` |

Use the switch's opaque strings for port IDs, such as `'7'`, `'g8'`, or
`'l1'`. `gathered` returns the collection of rows under `gathered` and
omits fields the firmware does not report. Mutating states require a
nonempty `config` list with unique resource IDs.

- VLAN `merged` adds supplied ports to the existing membership. Omitted and
  empty lists preserve existing membership. Supply `name` when creating a VLAN.
- VLAN `replaced` sets both lists exactly; an omitted list is empty.
  To clear one list and keep the other, supply the members to keep in the
  other list. Omitting `name` preserves the existing name. Other VLANs are
  left alone except for native firmware side effects.
- VLAN `deleted` takes a list of `vlan_id` values as rows. Missing VLANs
  are a no-op.
- Interface `merged` preserves omitted fields. It only updates existing
  ports, and there is no implicit reset or port removal.

`--check` uses live reads and `switchctl api plan` only, including for
create and delete previews. A multi-VLAN preview shows each plan against
live state independently and warns that it cannot predict side effects
between VLANs. Mutations return `changed`, `before`, and `after` for the
requested resources; absent VLANs are omitted from the corresponding list.
`--diff` displays the same scoped difference. Normal runs preflight all
rows, refresh and replan VLAN merges before applying them, and reread the
requested VLANs after the last write.

## Example playbook

```yaml
---
- name: Manage a switch
  hosts: localhost
  connection: local
  gather_facts: false
  vars:
    switch_host: '192.0.2.10'
    switch_username: automation
  tasks:
    - name: Gather VLANs
      cavanaug.switchctl.vlans:
        host: "{{ switch_host }}"
        username: "{{ switch_username }}"
        state: gathered
      register: switch_vlans

    - name: Ensure the staff VLAN has a tagged port
      cavanaug.switchctl.vlans:
        host: "{{ switch_host }}"
        username: "{{ switch_username }}"
        config:
          - vlan_id: 120
            name: Staff
            tagged_ports: ['7']

    - name: Label an existing port
      cavanaug.switchctl.interfaces:
        host: "{{ switch_host }}"
        username: "{{ switch_username }}"
        config:
          - port: '7'
            description: Staff uplink

    - name: Inspect Layer 2 port configuration
      cavanaug.switchctl.l2_interfaces:
        host: "{{ switch_host }}"
        username: "{{ switch_username }}"
        state: gathered
      register: switch_l2
```

Preview the playbook with `ansible-playbook switch.yml --check --diff`.
Set `switch_host` and `switch_username` for your environment.

## Firmware and apply behavior

The installed `switchctl` version determines device support. Current API v1
profiles provide:

| Switch and firmware | Available operations |
| --- | --- |
| TRENDnet TEG-3284WS `1.00.003` | Reads and guarded VLAN, description, administrative state, and PVID writes on the qualified web UI revision. Management writes require a literal IP. Frame admission is unavailable. |
| NETGEAR GS308T `1.0.5.12` | VLAN and interface reads; reported fields depend on the transport. |
| SODOLA SL-SWTGW218AS hardware `V1.1`, firmware `V1.9` | VLAN and interface reads. |

The modules expose API errors, including `unsupported`, via `error_code`.
Untagged VLAN moves can change a port's PVID and other VLAN memberships on
some firmware. VLAN `after` shows the final readback of all requested VLANs,
including those affected by a later write in the task.
Writes change running configuration only. Tasks are not transactions: use
separate, ordered tasks for dependent changes, avoid concurrently managing the
same switch, and reread state if an apply fails after an earlier row succeeded.
On `apply_uncertain`, reread the switch before retrying.

## Development

Place the checkout at `ansible_collections/cavanaug/switchctl` to run Ansible
sanity checks and the mock CLI suite. See [CONTRIBUTING.md](CONTRIBUTING.md)
for the test matrix, local commands, and package verification. The tests do
not need a switch, credentials, or a real `switchctl` binary.

## License

The collection is licensed under GPL-3.0-or-later; see [COPYING](COPYING).
