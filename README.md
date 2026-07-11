# ansible-grommunio

Ansible automation for a **grommunio** groupware server (an open Microsoft
Exchange / Microsoft 365 alternative) on stock **Debian 13 "trixie"**.

Design doc: `docs/design/2026-06-19-grommunio-debian-design.md`.

## Layout

- `site.yml` — imports `playbooks/provision-grommunio.yml`.
- `inventory/` — `hosts.yml` (production, empty `grommunio_servers`),
  `test.yml` (remote Debian 13 test VM), `group_vars/all/{main,vault}.yml`.
- `roles/` — infrastructure + grommunio roles.
- `tests/` — per-role isolated test playbooks.
- `files/ssh/` — deploy keypair for the test VM (private key git-ignored).

## Quick start (test VM)

    direnv allow                 # or: export ANSIBLE_CONFIG=$PWD/ansible.cfg
    ansible-galaxy collection install -r requirements.yml
    ansible-playbook -i inventory/test.yml site.yml

## Always run from the repo root

`ansible.cfg` sets relative `roles_path`. If a global `ANSIBLE_ROLES_PATH` /
`ANSIBLE_COLLECTIONS_PATH` is exported, `unset` them first (see `.envrc`).
