"""Transport for the switchctl v1 API."""

# Copyright: (c) 2026, Homelab
# GNU General Public License v3.0+ (see https://www.gnu.org/licenses/gpl-3.0.txt)

import json
import os
import subprocess

from ansible.module_utils.basic import env_fallback


CONNECTION_OPTIONS = {
    "host": {"type": "str", "required": True},
    "username": {"type": "str"},
    "password": {
        "type": "str",
        "required": True,
        "no_log": True,
        "fallback": (env_fallback, ["SWITCHCTL_PASSWORD"]),
    },
    "allow_http": {"type": "bool", "default": False},
    "executable": {"type": "path", "default": "switchctl"},
}
ERROR_CODES = frozenset({
    "invalid_request", "not_found", "unsupported", "conflict", "unavailable", "apply_uncertain",
})


class APIError(Exception):
    def __init__(self, code, message, changed=False):
        super().__init__(message)
        self.code = code
        self.changed = changed


def invalid_response(operation):
    if operation == "apply":
        return APIError(
            "apply_uncertain", "No valid switchctl apply response; reread switch state before retrying.", changed=True,
        )
    return APIError("unavailable", "Incomplete or incompatible switchctl API v1 response for %s." % operation)


class Switchctl:
    def __init__(self, params, check_mode):
        self.params = params
        self.check_mode = check_mode
        executable = params["executable"]
        if executable != "switchctl" and not os.path.isabs(executable):
            raise APIError("invalid_request", "executable must be switchctl or an absolute path.")
        if not params["password"]:
            raise APIError("invalid_request", "Supply a password or set SWITCHCTL_PASSWORD on the execution host.")

    def call(self, operation, request=None):
        if operation == "apply" and self.check_mode:
            raise APIError("invalid_request", "switchctl apply is forbidden in check mode.")

        params = self.params
        argv = [params["executable"], "api", operation]
        if operation == "apply":
            argv.append("--apply")
        argv.extend(["--host", params["host"]])
        if params["username"] is not None:
            argv.extend(["--username", params["username"]])
        if params["allow_http"]:
            argv.append("--allow-http")

        stdin_options = {"stdin": subprocess.DEVNULL}
        if request is not None:
            argv.extend(["--input", "-"])
            stdin_options = {"input": json.dumps(request).encode("utf-8")}

        password = params["password"]
        environment = dict(os.environ, SWITCHCTL_PASSWORD=password)
        # AnsibleModule.run_command has no execution timeout. A hung apply must
        # time out and report uncertain state without returning subprocess output.
        try:
            completed = subprocess.run(  # pylint: disable=ansible-bad-function
                argv, env=environment, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                timeout=120, check=False, **stdin_options,
            )
        except subprocess.TimeoutExpired:
            if operation == "apply":
                raise APIError("apply_uncertain", "switchctl apply timed out; reread switch state before retrying.", changed=True)
            raise APIError("unavailable", "switchctl %s timed out." % operation)
        except (OSError, ValueError):
            raise APIError("unavailable", "Could not start switchctl on the execution host.")

        try:
            envelope = json.loads(completed.stdout)
        except ValueError:
            raise invalid_response(operation)
        version = envelope.get("api_version") if isinstance(envelope, dict) else None
        if not isinstance(version, int) or isinstance(version, bool) or version != 1:
            raise invalid_response(operation)
        if completed.returncode == 0 and "data" in envelope and "error" not in envelope:
            return envelope["data"]

        error = envelope.get("error")
        if completed.returncode > 0 and "data" not in envelope and isinstance(error, dict):
            code, message = error.get("code"), error.get("message")
            if isinstance(code, str) and code and isinstance(message, str):
                if code not in ERROR_CODES:
                    if operation == "apply":
                        raise invalid_response(operation)
                    code = "unavailable"
                raise APIError(
                    code,
                    message.replace(password, "********"),
                    changed=operation == "apply" and code == "apply_uncertain",
                )
        raise invalid_response(operation)
