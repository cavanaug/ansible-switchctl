"""Exercise the actual Ansible resource modules against a mock CLI executable."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[4]
VLAN = {"vlan_id": 120, "name": "Lab", "tagged_ports": ["g8"], "untagged_ports": ["7"]}
PORT = {"port": "g8", "pvid": 1, "description": "Uplink", "enabled": True, "link_up": False, "admission": "all"}


def success(operation, data):
    return {"operation": operation, "envelope": {"api_version": 1, "data": data}, "rc": 0}


def change(operation, before, after):
    return success(operation, {"changed": before != after, "before": before, "after": after})


def failure(operation, code, message, stderr="ignored diagnostic"):
    return {
        "operation": operation,
        "envelope": {"api_version": 1, "error": {"code": code, "message": message}},
        "rc": 1,
        "stderr": stderr,
    }


class SwitchctlResources(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.executable = self.directory / "switchctl mock"
        mock_source = Path(__file__).with_name("mock_switchctl.py").read_text(encoding="utf-8")
        self.executable.write_text("#!/usr/bin/env python3\n" + mock_source, encoding="utf-8")
        self.executable.chmod(0o700)

    def run_module(self, module, responses, *, check=False, diff=False, fails=False,
                   mock_password="mock-switch-password", warning=None, verbose=False, **kwargs):
        (self.directory / "responses.json").write_text(json.dumps(responses), encoding="utf-8")
        (self.directory / "password.txt").write_text(mock_password, encoding="utf-8")
        log = self.directory / "calls.jsonl"
        log.unlink(missing_ok=True)
        config = self.directory / "ansible.cfg"
        config.write_text("[defaults]\n", encoding="utf-8")
        password = "" if "password" in kwargs else mock_password
        environment = dict(
            os.environ,
            ANSIBLE_CONFIG=str(config),
            ANSIBLE_COLLECTIONS_PATH=str(ROOT),
            ANSIBLE_NOCOLOR="1",
            ANSIBLE_LOAD_CALLBACK_PLUGINS="0",
            SWITCHCTL_PASSWORD=password,
        )
        args = dict(host="switch.example.invalid", executable=str(self.executable), **kwargs)
        command = [
            "ansible", "localhost", "-i", "localhost,", "--connection", "local",
            "-m", f"cavanaug.switchctl.{module}", "-a", json.dumps(args),
        ]
        if check:
            command.append("--check")
        if diff:
            command.append("--diff")
        if verbose:
            command.append("-v")
        run = subprocess.run(command, env=environment, cwd=self.directory, capture_output=True,
                             text=True, timeout=45, check=False)
        output = run.stdout + run.stderr
        self.assertNotIn("mock-switch-password", output)
        self.assertEqual(run.returncode, 2 if fails else 0, output)
        if warning:
            self.assertIn(warning, " ".join(output.split()), output)
        prefix, separator, result_line = run.stdout.rpartition("localhost | ")
        self.assertTrue(separator, output)
        status, separator, payload = result_line.partition(" => ")
        self.assertTrue(status and separator, output)
        if diff:
            self.assertIn("--- before", prefix)
            self.assertIn("+++ after", prefix)
        result = json.loads(payload)
        calls = [json.loads(row) for row in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
        return result, calls

    def assert_operations(self, calls, *expected):
        self.assertEqual([call["argv"][1] for call in calls], list(expected))

    def test_gathered_vlans_preserves_opaque_ids_and_does_not_write(self):
        result, calls = self.run_module("vlans", [success("vlans", [VLAN])], check=True, state="gathered",
                                        username="admin; no-shell")
        self.assertEqual(result["gathered"], [VLAN], result)
        self.assertFalse(result["changed"])
        self.assertEqual(calls, [{
            "argv": ["api", "vlans", "--host", "switch.example.invalid", "--username", "admin; no-shell"],
            "request": None,
        }])

    def test_vlan_merge_preserves_empty_membership_and_uses_plan_only_in_check_mode(self):
        predicted = dict(VLAN, tagged_ports=["g8", "l1"])
        responses = [success("vlans", [VLAN]), change("plan", VLAN, predicted)]
        result, calls = self.run_module(
            "vlans", responses, check=True, diff=True, allow_http=True, password="mock-switch-password",
            config=[{"vlan_id": 120, "tagged_ports": ["l1"], "untagged_ports": []}],
        )
        self.assertTrue(result["changed"], result)
        self.assertEqual(result["before"], [VLAN])
        self.assertEqual(result["after"], [predicted])
        self.assert_operations(calls, "vlans", "plan")
        self.assertEqual(calls[1]["request"], {
            "api_version": 1, "resource": "vlan", "action": "update",
            "vlan": {"vlan_id": 120, "tagged_ports": ["g8", "l1"]},
        })
        self.assertTrue(all("--allow-http" in call["argv"] for call in calls))
        self.assertTrue(all("--apply" not in call["argv"] for call in calls))

    def test_vlan_merge_refreshes_membership_after_a_firmware_move(self):
        other = {"vlan_id": 121, "name": "Guest", "tagged_ports": [], "untagged_ports": []}
        move_to_other = dict(other, untagged_ports=["7"])
        moved_from_lab = dict(VLAN, untagged_ports=[])
        add_to_lab = dict(VLAN, untagged_ports=["8"])
        responses = [
            success("vlans", [VLAN, other]),
            change("plan", other, move_to_other),
            change("plan", VLAN, dict(VLAN, untagged_ports=["7", "8"])),
            success("vlans", [VLAN, other]),
            change("plan", other, move_to_other),
            change("apply", other, move_to_other),
            success("vlans", [moved_from_lab, move_to_other]),
            change("plan", moved_from_lab, add_to_lab),
            change("apply", moved_from_lab, add_to_lab),
            success("vlans", [add_to_lab, move_to_other]),
        ]
        result, calls = self.run_module("vlans", responses, config=[
            {"vlan_id": 121, "untagged_ports": ["7"]},
            {"vlan_id": 120, "untagged_ports": ["8"]},
        ])
        self.assert_operations(calls, "vlans", "plan", "plan", "vlans", "plan", "apply", "vlans", "plan", "apply", "vlans")
        self.assertEqual(calls[8]["request"]["vlan"], {"vlan_id": 120, "untagged_ports": ["8"]})
        self.assertEqual(result["before"], [other, VLAN])
        self.assertEqual(result["after"], [move_to_other, add_to_lab])

    def test_multi_vlan_preview_warns_of_unmodelled_side_effects_without_writes(self):
        other = {"vlan_id": 121, "name": "Guest", "tagged_ports": [], "untagged_ports": []}
        move_to_other = dict(other, untagged_ports=["7"])
        add_to_lab = dict(VLAN, untagged_ports=["7", "8"])
        responses = [success("vlans", [VLAN, other]), change("plan", other, move_to_other),
                     change("plan", VLAN, add_to_lab)]
        result, calls = self.run_module(
            "vlans", responses, check=True, warning="firmware side effects",
            config=[{"vlan_id": 121, "untagged_ports": ["7"]}, {"vlan_id": 120, "untagged_ports": ["8"]}],
        )
        self.assertTrue(result["changed"], result)
        self.assertEqual(result["after"], [move_to_other, add_to_lab])
        self.assert_operations(calls, "vlans", "plan", "plan")

    def test_vlan_replaced_clears_omitted_memberships_and_uses_verified_readback(self):
        predicted = dict(VLAN, name="New", tagged_ports=[], untagged_ports=[])
        verified = dict(predicted, name="NEW")
        responses = [success("vlans", [VLAN]), change("plan", VLAN, predicted),
                     change("apply", VLAN, verified), success("vlans", [verified])]
        result, calls = self.run_module("vlans", responses, state="replaced", config=[{"vlan_id": 120, "name": "New"}])
        self.assertEqual(result["after"], [verified], result)
        self.assert_operations(calls, "vlans", "plan", "apply", "vlans")
        self.assertEqual(calls[2]["request"]["vlan"], {
            "vlan_id": 120, "name": "New", "tagged_ports": [], "untagged_ports": [],
        })
        self.assertEqual(calls[2]["argv"][2], "--apply")

    def test_create_and_noop_are_preflighted_before_any_write(self):
        created = {"vlan_id": 121, "name": "New", "tagged_ports": ["l1"], "untagged_ports": []}
        responses = [success("vlans", [VLAN]), change("plan", VLAN, VLAN), change("plan", None, created),
                     success("vlans", [VLAN]), change("plan", None, created),
                     change("apply", None, created), success("vlans", [VLAN, created])]
        result, calls = self.run_module("vlans", responses, config=[
            {"vlan_id": 120},
            {"vlan_id": 121, "name": "New", "tagged_ports": ["l1"], "untagged_ports": []},
        ])
        self.assertTrue(result["changed"], result)
        self.assertEqual(result["before"], [VLAN])
        self.assertEqual(result["after"], [VLAN, created])
        self.assert_operations(calls, "vlans", "plan", "plan", "vlans", "plan", "apply", "vlans")
        self.assertEqual(calls[5]["request"], {
            "api_version": 1, "resource": "vlan", "action": "create",
            "vlan": {"vlan_id": 121, "name": "New", "tagged_ports": ["l1"]},
        })

    def test_deleted_affects_only_requested_ids_and_missing_is_a_noop(self):
        responses = [change("plan", VLAN, None), change("plan", None, None),
                     change("apply", VLAN, None), success("vlans", [])]
        result, calls = self.run_module("vlans", responses, state="deleted",
                                        config=[{"vlan_id": 120}, {"vlan_id": 121}])
        self.assertEqual(result["before"], [VLAN], result)
        self.assertEqual(result["after"], [])
        self.assert_operations(calls, "plan", "plan", "apply", "vlans")
        self.assertEqual(calls[2]["request"], {
            "api_version": 1, "resource": "vlan", "action": "delete", "vlan": {"vlan_id": 120},
        })

    def test_final_readback_reflects_later_writes_to_earlier_vlan_rows(self):
        guest = {"vlan_id": 121, "name": "Guest", "tagged_ports": [], "untagged_ports": []}
        new_lab = dict(VLAN, name="Lab renamed")
        new_guest = dict(guest, untagged_ports=["7"])
        final_lab = dict(new_lab, untagged_ports=[])
        responses = [
            success("vlans", [VLAN, guest]),
            change("plan", VLAN, new_lab),
            change("plan", guest, new_guest),
            change("apply", VLAN, new_lab),
            change("apply", guest, new_guest),
            success("vlans", [new_guest, final_lab]),
        ]
        result, calls = self.run_module("vlans", responses, state="replaced", config=[
            {"vlan_id": 120, "name": "Lab renamed", "tagged_ports": ["g8"], "untagged_ports": ["7"]},
            {"vlan_id": 121, "untagged_ports": ["7"]},
        ])
        self.assertEqual(result["before"], [VLAN, guest])
        self.assertEqual(result["after"], [final_lab, new_guest])
        self.assert_operations(calls, "vlans", "plan", "plan", "apply", "apply", "vlans")

    def test_final_read_failure_reports_an_uncertain_vlan_apply(self):
        responses = [change("plan", VLAN, None), change("apply", VLAN, None),
                     failure("vlans", "unavailable", "connection refused")]
        result, calls = self.run_module(
            "vlans", responses, fails=True, state="deleted", config=[{"vlan_id": 120}],
        )
        self.assertTrue(result["changed"], result)
        self.assertEqual(result["error_code"], "apply_uncertain")
        self.assertNotIn("after", result)
        self.assert_operations(calls, "plan", "apply", "vlans")

    def test_delete_preview_never_applies_even_when_a_vlan_exists(self):
        result, calls = self.run_module(
            "vlans", [change("plan", VLAN, None)], check=True, state="deleted", config=[{"vlan_id": 120}],
        )
        self.assertTrue(result["changed"], result)
        self.assertEqual(result["before"], [VLAN])
        self.assertEqual(result["after"], [])
        self.assert_operations(calls, "plan")

    def test_interface_returns_only_administrative_fields_and_retains_false(self):
        verified = dict(PORT, enabled=False)
        responses = [change("plan", PORT, verified), change("apply", PORT, verified)]
        result, calls = self.run_module("interfaces", responses, config=[{"port": "g8", "enabled": False}])
        self.assertEqual(result["after"], [{"port": "g8", "description": "Uplink", "enabled": False}], result)
        self.assert_operations(calls, "plan", "apply")
        self.assertEqual(calls[1]["request"], {
            "api_version": 1, "resource": "interface", "action": "update", "interface": {"port": "g8", "enabled": False},
        })

    def test_l2_check_mode_preserves_omitted_fields(self):
        predicted = dict(PORT, pvid=120)
        result, calls = self.run_module("l2_interfaces", [change("plan", PORT, predicted)], check=True,
                                        config=[{"port": "g8", "pvid": 120}])
        self.assertEqual(result["after"], [{"port": "g8", "pvid": 120, "admission": "all"}], result)
        self.assert_operations(calls, "plan")
        self.assertEqual(calls[0]["request"], {
            "api_version": 1, "resource": "interface", "action": "update", "interface": {"port": "g8", "pvid": 120},
        })

    def test_l2_gather_distinguishes_omitted_fields_from_reported_values(self):
        result, calls = self.run_module("l2_interfaces", [success("interfaces", [PORT, {"port": "l1"}])], state="gathered")
        self.assertEqual(result["gathered"], [{"port": "g8", "pvid": 1, "admission": "all"}, {"port": "l1"}], result)
        self.assert_operations(calls, "interfaces")

    def test_malformed_optional_interface_fields_are_rejected_on_read(self):
        for field, value in (("enabled", "false"), ("pvid", True), ("description", 17),
                             ("admission", ["all"]), ("link_up", 0)):
            with self.subTest(field=field):
                data = [dict(PORT, **{field: value})]
                result, calls = self.run_module(
                    "interfaces", [success("interfaces", data)], fails=True, state="gathered",
                )
                self.assertEqual(result["error_code"], "unavailable", result)
                self.assertFalse(result["changed"])
                self.assert_operations(calls, "interfaces")

    def test_malformed_interface_plan_stops_before_apply(self):
        responses = [change("plan", dict(PORT, pvid=2), dict(PORT, pvid=True))]
        result, calls = self.run_module("l2_interfaces", responses, fails=True, config=[{"port": "g8", "pvid": 120}])
        self.assertEqual(result["error_code"], "unavailable", result)
        self.assertFalse(result["changed"])
        self.assert_operations(calls, "plan")

    def test_malformed_optional_field_makes_apply_uncertain(self):
        changed = dict(PORT, enabled=False)
        responses = [change("plan", PORT, changed), change("apply", PORT, dict(changed, enabled="false"))]
        result, calls = self.run_module("interfaces", responses, fails=True, config=[{"port": "g8", "enabled": False}])
        self.assertEqual(result["error_code"], "apply_uncertain", result)
        self.assertTrue(result["changed"])
        self.assert_operations(calls, "plan", "apply")

    def test_interface_delete_is_rejected_before_launching_cli(self):
        result, calls = self.run_module("interfaces", [], fails=True, state="deleted", config=[{"port": "g8"}])
        self.assertIn("deleted", result["msg"], result)
        self.assert_operations(calls)

    def test_duplicate_vlan_config_is_rejected_before_launching_cli(self):
        result, calls = self.run_module("vlans", [], fails=True, config=[{"vlan_id": 120}, {"vlan_id": 120}])
        self.assertEqual(result["error_code"], "invalid_request", result)
        self.assertIn("duplicate", result["msg"].lower())
        self.assert_operations(calls)

    def test_preflight_rejection_prevents_all_writes(self):
        changed = dict(PORT, enabled=False)
        responses = [change("plan", PORT, changed), failure("plan", "unsupported", "field not supported")]
        result, calls = self.run_module("interfaces", responses, fails=True,
                                        config=[{"port": "g8", "enabled": False}, {"port": "g9", "description": ""}])
        self.assertEqual(result["error_code"], "unsupported", result)
        self.assertFalse(result["changed"])
        self.assert_operations(calls, "plan", "plan")

    def test_apply_uncertain_is_reported_and_never_retried(self):
        changed = dict(PORT, enabled=False)
        responses = [change("plan", PORT, changed),
                     failure("apply", "apply_uncertain", "reread before retrying: mock-switch-password",
                             stderr="hidden raw diagnostic")]
        result, calls = self.run_module("interfaces", responses, fails=True, config=[{"port": "g8", "enabled": False}])
        self.assertTrue(result["changed"], result)
        self.assertEqual(result["error_code"], "apply_uncertain")
        self.assertIn("reread before retrying", result["msg"])
        self.assertNotIn("hidden raw diagnostic", result["msg"])
        self.assertNotIn("after", result)
        self.assert_operations(calls, "plan", "apply")

    def test_short_password_does_not_corrupt_stable_error_code(self):
        for credentials in ({}, {"password": "a"}):
            with self.subTest(explicit_password=bool(credentials)):
                responses = [failure("interfaces", "unavailable", "secret=a:end")]
                result, calls = self.run_module(
                    "interfaces", responses, fails=True, state="gathered", mock_password="a", verbose=True, **credentials,
                )
                self.assertEqual(result["error_code"], "unavailable", result)
                self.assertNotIn("secret=a:end", result["msg"])
                self.assertNotEqual(result.get("invocation", {}).get("module_args", {}).get("password"), "a")
                self.assert_operations(calls, "interfaces")

    def test_unrecognized_error_code_is_not_returned_to_the_caller(self):
        responses = [failure("interfaces", "unexpected-code", "connection refused")]
        result, calls = self.run_module("interfaces", responses, fails=True, state="gathered")
        self.assertEqual(result["error_code"], "unavailable", result)
        self.assertIn("connection refused", result["msg"])
        self.assert_operations(calls, "interfaces")

    def test_version_mismatch_stops_check_mode(self):
        response = success("plan", {"changed": True, "before": PORT, "after": PORT})
        response["envelope"]["api_version"] = 2
        result, calls = self.run_module("interfaces", [response], check=True, fails=True,
                                        config=[{"port": "g8", "enabled": False}])
        self.assertEqual(result["error_code"], "unavailable", result)
        self.assertFalse(result["changed"])
        self.assert_operations(calls, "plan")

    def test_invalid_apply_readback_is_uncertain(self):
        changed = dict(PORT, enabled=False)
        responses = [change("plan", PORT, changed), change("apply", PORT, dict(changed, port="g9"))]
        result, calls = self.run_module("interfaces", responses, fails=True, config=[{"port": "g8", "enabled": False}])
        self.assertEqual(result["error_code"], "apply_uncertain", result)
        self.assertTrue(result["changed"])
        self.assert_operations(calls, "plan", "apply")


if __name__ == "__main__":
    unittest.main()
