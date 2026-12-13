# Contributing to `cavanaug.switchctl`

The planned home for **ansible-switchctl** is
<https://github.com/cavanaug/ansible-switchctl>. Bring a reproducible playbook
or mock case when reporting an issue. Include the collection, `ansible-core`,
and CLI versions, expected and observed behavior, and the switch model and
firmware if relevant. Remove credentials and private addresses from examples
and output.

## Development setup

Put your checkout at a path ending in `ansible_collections/cavanaug/switchctl`,
for example `~/src/ansible_collections/cavanaug/switchctl`. This is the
collection root for `ansible-test` and lets the mock suite load the modules by
their fully qualified names. Run the following commands from that directory.

CI runs on Linux with these pairs:

| Python | Package specifier |
| --- | --- |
| 3.11 | `ansible-core==2.17.0` (minimum supported version) |
| 3.13 | `ansible-core>=2.21.7,<2.22` (maintained branch) |

For example, to run the minimum-version checks:

```sh
python3.11 -m venv "$HOME/.venvs/switchctl-ansible-217"
. "$HOME/.venvs/switchctl-ansible-217/bin/activate"
python -m pip install 'ansible-core==2.17.0'
ansible-test sanity --requirements --python 3.11
python -B -m unittest discover -s tests -v
```

For the second matrix entry, create a separate environment with `python3.13`,
install `'ansible-core>=2.21.7,<2.22'`, and pass `--python 3.13` to
`ansible-test`. The sanity check can download its Python dependencies.
The tests in `tests/test_resources.py` run the actual modules against
`tests/mock_switchctl.py`, an offline CLI substitute. They need no device,
switch credentials, or `switchctl` installation.

## Check the Galaxy package

From the collection root with your test environment active:

```sh
package_dir=$(mktemp -d)
ansible-galaxy collection build --output-path "$package_dir"
tar -tzf "$package_dir"/cavanaug-switchctl-*.tar.gz
(
  cd "$package_dir" || exit
  export ANSIBLE_COLLECTIONS_PATH="$package_dir/installed"
  ansible-galaxy collection install --offline ./cavanaug-switchctl-*.tar.gz
  ansible-galaxy collection verify --offline cavanaug.switchctl
  ansible-doc cavanaug.switchctl.vlans cavanaug.switchctl.interfaces cavanaug.switchctl.l2_interfaces
)
```

The archive should include the modules, metadata, README, and license, with
no `.github/` or `tests/` content. Verification uses the installed
collection manifest and does not contact Galaxy.

## Changes to modules and the CLI contract

Keep module options, examples, and return values in the embedded module
documentation in sync with behavior. Use the mock CLI suite to cover behavior
changes, including check mode and error handling where relevant. Keep
device-specific behavior in **switchctl** — <https://github.com/cavanaug/switchctl>
(planned repository) — and coordinate any changes to the JSON API with that
project.
