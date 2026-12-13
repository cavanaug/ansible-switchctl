"""Build and run single-resource requests on behalf of Ansible resource tasks."""

# Copyright: (c) 2026, Homelab
# GNU General Public License v3.0+ (see https://www.gnu.org/licenses/gpl-3.0.txt)

import json

from ansible.module_utils.basic import AnsibleModule

from ansible_collections.cavanaug.switchctl.plugins.module_utils.cli import APIError, CONNECTION_OPTIONS, Switchctl, invalid_response


MEMBERSHIP = ("tagged_ports", "untagged_ports")
INTERFACE_OPTIONAL_TYPES = {
    "pvid": int,
    "description": str,
    "enabled": bool,
    "link_up": bool,
    "admission": str,
}


def validate_config(config, state, key):
    if state == "gathered":
        if config is not None:
            raise APIError("invalid_request", "config is not used with state=gathered.")
        return
    if not config:
        raise APIError("invalid_request", "Supply a nonempty config when modifying resources.")

    identities = set()
    for row in config:
        identity = row[key]
        if identity == "":
            raise APIError("invalid_request", "%s must not be empty." % key)
        if identity in identities:
            raise APIError("invalid_request", "Duplicate %s in config." % key)
        identities.add(identity)
        if state == "deleted" and any(value is not None for name, value in row.items() if name != key):
            raise APIError("invalid_request", "Specify only vlan_id for state=deleted.")


def is_json_type(value, expected):
    # JSON booleans are distinct from integers, even though bool subclasses int.
    return isinstance(value, expected) and (expected is not int or not isinstance(value, bool))


def project(row, fields, key, operation):
    identity_type = int if key == "vlan_id" else str
    if not isinstance(row, dict) or not is_json_type(row.get(key), identity_type):
        raise invalid_response(operation)
    if key == "vlan_id":
        if not isinstance(row.get("name"), str):
            raise invalid_response(operation)
        for field in MEMBERSHIP:
            ports = row.get(field)
            if not isinstance(ports, list) or any(not isinstance(port, str) for port in ports):
                raise invalid_response(operation)
    elif any(field in row and not is_json_type(row[field], expected) for field, expected in INTERFACE_OPTIONAL_TYPES.items()):
        raise invalid_response(operation)
    return {field: row[field] for field in fields if field in row}


def read_rows(client, operation, fields, key):
    data = client.call(operation)
    if not isinstance(data, list):
        raise invalid_response(operation)
    rows = [project(row, fields, key, operation) for row in data]
    if len({row[key] for row in rows}) != len(rows):
        raise invalid_response(operation)
    return rows


def vlan_inventory(client, fields):
    return {row["vlan_id"]: row for row in read_rows(client, "vlans", fields, "vlan_id")}


def vlan_request(desired, current, state):
    if state == "deleted":
        return "delete", desired
    if state == "replaced":
        for field in MEMBERSHIP:
            desired.setdefault(field, [])
    elif state == "merged":
        for field in MEMBERSHIP:
            ports = desired.get(field)
            if not ports:
                desired.pop(field, None)
            elif current is not None:
                desired[field] = list(dict.fromkeys(current[field] + ports))
    return ("create" if current is None else "update"), desired


def resource_request(row, resource, state, current):
    desired = {field: value for field, value in row.items() if value is not None}
    action = "update"
    if resource == "vlan":
        action, desired = vlan_request(desired, current, state)
    return {"api_version": 1, "resource": resource, "action": action, resource: desired}


def run_change(client, operation, request, fields, key):
    data = client.call(operation, request)
    if (not isinstance(data, dict) or not isinstance(data.get("changed"), bool)
            or "before" not in data or "after" not in data):
        raise invalid_response(operation)

    before, after = data["before"], data["after"]
    action = request["action"]
    if ((action == "create" and before is not None)
            or (action == "update" and before is None)
            or ((action == "delete") != (after is None))):
        raise invalid_response(operation)
    identity = request[request["resource"]][key]
    rows = []
    for row in (before, after):
        if row is not None:
            row = project(row, fields, key, operation)
            if row[key] != identity:
                raise invalid_response(operation)
        rows.append(row)
    return data["changed"], rows[0], rows[1]


def manage_resources(client, config, state, resource, fields, key):
    operation = resource + "s"
    if state == "gathered":
        return {"changed": False, "gathered": read_rows(client, operation, fields, key)}

    is_vlan = resource == "vlan"
    merge_vlans = is_vlan and state == "merged"
    current = vlan_inventory(client, fields) if is_vlan and state != "deleted" else {}

    plans = []
    for row in config:
        request = resource_request(row, resource, state, current.get(row[key]))
        plans.append((row, request, run_change(client, "plan", request, fields, key)))

    changed = False
    before, after = [], []
    for row, request, (needs_change, old, new) in plans:
        if not client.check_mode and (needs_change or (merge_vlans and changed)):
            try:
                if merge_vlans:
                    # An earlier write can move a port between VLANs and invalidate even a no-op plan.
                    current = vlan_inventory(client, fields)
                    request = resource_request(row, resource, state, current.get(row[key]))
                    needs_change, _refreshed_before, new = run_change(client, "plan", request, fields, key)
                if needs_change:
                    needs_change, live_before, new = run_change(client, "apply", request, fields, key)
                    if not is_vlan:
                        old = live_before
            except APIError as error:
                error.changed = error.changed or changed
                raise
        changed = changed or needs_change
        if old is not None:
            before.append(old)
        if new is not None:
            after.append(new)

    if is_vlan and changed and not client.check_mode:
        try:
            current = vlan_inventory(client, fields)
        except APIError:
            raise APIError(
                "apply_uncertain", "VLAN writes completed but final VLAN state could not be read; reread before retrying.",
                changed=True,
            ) from None
        after = [current[row[key]] for row in config if row[key] in current]
    return {"changed": changed, "before": before, "after": after}


def run_module(resource, key, fields, states):
    module = AnsibleModule(
        argument_spec=dict(
            CONNECTION_OPTIONS,
            state={"type": "str", "choices": states, "default": "merged"},
            config={"type": "list", "elements": "dict", "options": fields},
        ),
        supports_check_mode=True,
    )
    state, config = module.params["state"], module.params["config"]
    try:
        validate_config(config, state, key)
        client = Switchctl(module.params, module.check_mode)
        result = manage_resources(client, config, state, resource, fields, key)
    except APIError as error:
        failure = {"msg": str(error), "error_code": error.code, "changed": error.changed}
    else:
        if module.check_mode and resource == "vlan" and result["changed"] and len(config) > 1:
            module.warn("VLAN previews are independent; they do not predict firmware side effects between VLANs.")
        if module._diff and result["changed"]:
            result["diff"] = {
                view: json.dumps(result[view], indent=2, sort_keys=True) + "\n"
                for view in ("before", "after")
            }
        module.exit_json(**result)
        return

    password = module.params["password"]
    no_log_values = getattr(module, "no_log_values", ())
    if password and password in failure["error_code"] and password in no_log_values:
        # Older Ansible versions redact substrings of every result value. This failure
        # has only a fixed code and scrubbed diagnostics, and need not echo invocation arguments.
        failure["msg"] = failure["msg"].replace(password, "********")
        failure["invocation"] = {"module_args": {}}
        no_log_values.discard(password)
    module.fail_json(**failure)
