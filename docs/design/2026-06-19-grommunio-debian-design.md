# grommunio on Debian 13 — Ansible Automation Design

**Date:** 2026-06-19
**Status:** Approved (design) — implementation pending
**Repo:** `~/Workspace/repos/ansible-grommunio`

## Purpose

Provision, with Ansible, a complete **grommunio** groupware server (an open
Microsoft Exchange / Microsoft 365 alternative) on stock **Debian 13 "trixie"**,
fast enough to use for repeatable rollouts. Everything an operator would
normally hand-configure during the manual Debian install is templated and
gated behind variables/toggles so a new deployment is a matter of filling in an
inventory and a vault.

grommunio's own appliance ships as an openSUSE-based `.iso` with an interactive
`grommunio-setup` TUI. On **Debian there is no such wizard** — the documented
install is genuinely manual, component by component (MariaDB, gromox, nginx,
php-fpm, Postfix, rspamd, TLS). This automation fills exactly that gap.

## Scope

**In scope:**

- grommunio **community** package repository (deb822) + GPG key, channel-aware
  (community vs supported-with-subscription) and Debian-release-aware.
- All-in-one host: OS baseline, chrony, nftables firewall, MariaDB, Redis cache,
  nginx + php-fpm, gromox, grommunio-web, admin-api, admin-web.
- TLS via Let's Encrypt (ACME), bring-your-own cert/key, or self-signed.
- Postfix MTA in **direct-send** or **smarthost-relay** mode (toggle), with DKIM
  signing via rspamd; antispam/antivirus (rspamd + ClamAV).
- Optional components, each a toggle: grommunio-sync (EAS), grommunio-dav
  (CalDAV/CardDAV), grommunio-chat, grommunio-meet, grommunio-files,
  grommunio-office (Collabora; implies files).
- Data plane via `grommunio-admin` CLI: organization, mail domain(s), admin
  user, optional sample users.
- Optional LDAP/AD directory sync (off by default), able to target the
  `ansible-samba-ad` Samba AD.
- Optional backup (DB dump + mailbox data + config; off by default).
- Optional Proxmox VM/LXC provisioning (toggle, off by default) to build the
  host before provisioning into it.
- Vagrant (Debian 13) test loop, per-role test playbooks, lint gate.

**Out of scope (deferred / explicit non-goals):**

- The **grommunio Desk** desktop *client* (`grommunio-desk_*.deb`) — an end-user
  workstation app, not a server component. Trivial future client role if wanted.
- Configuring host NICs / static IPs (asserted, not set — `os_base` philosophy
  borrowed from `ansible-samba-ad`).
- Publishing DNS records via an API. The automation **emits** the required
  records (MX, SPF, DKIM, DMARC, autodiscover/autoconfig, PTR guidance) for the
  operator to publish; it does not talk to a DNS provider.
- Multi-host split tiers (separate DB/MTA/app). Roles are kept internally split
  so this is a later inventory-only change, but it is not built now.
- HA / clustering, PKI/ADCS, mail archiving appliance, migration tooling.

## Approach (decided)

**Hybrid (option C).** Native Ansible roles own the **infrastructure plane**
(OS, repo, MariaDB, Redis, nginx/php-fpm, Postfix, rspamd, TLS, firewall) with
templated config files + handlers + up-front asserts — the same style as
`ansible-samba-ad` (template `smb.conf`, drive domain ops with `samba-tool`).
The grommunio **data plane** (DB schema init, org/domain/user creation, LDAP
config, admin password) is driven through the vendor-blessed `grommunio-admin`
CLI, which is idempotent and survives package-version changes.

Rejected: (A) wrapping `grommunio-setup` — does not exist on Debian; (B) fully
templating every grommunio config including the data plane — brittle against
schema changes and re-implements what `grommunio-admin` already does well.

## Topology

One inventory group, `grommunio_servers`, all-in-one. Target host: fresh
Debian 13 "trixie", reachable over SSH, with a **static IPv4** and a
**resolvable FQDN** (both asserted, not configured). Roles remain internally
decoupled so a future split into DB/MTA/app tiers is inventory work, not a
rewrite.

## Repository facts (verified 2026-06-19)

- Apt repo (binary, deb822): `https://download.grommunio.com/community/Debian_13`
  — the web index shows only `dists/` and `pool/` because it is a normal apt
  repo rendered by h5ai; apt consumes `dists/Debian_13/main/binary-amd64/Packages`
  and `pool/` directly.
- Suite: `Debian_13`; Component: `main`.
- GPG key: `https://download.grommunio.com/RPM-GPG-KEY-grommunio`, dearmored to
  `/usr/share/keyrings/download.grommunio.com.gpg`.
- Core packages: `grommunio-common`, `gromox`, `grommunio-admin-api`,
  `grommunio-admin-web`, `grommunio-web`; infra: `nginx`, `mariadb-server`,
  `php-fpm`, `postfix`, `postfix-mysql`.

deb822 `.sources` template (release + channel parameterized):

```
Types: deb
URIs: https://download.grommunio.com/{{ grommunio_channel }}/{{ grommunio_repo_dist }}
Suites: {{ grommunio_repo_dist }}
Components: main
Signed-By: /usr/share/keyrings/download.grommunio.com.gpg
```

## Roles

Infrastructure plane:

- `os_base` — hostname/FQDN, `/etc/hosts`, apt cache, base packages, timezone;
  asserts static IPv4 + resolvable FQDN.
- `time_sync` — chrony (mail requires accurate clocks).
- `host_firewall` — nftables, profile-driven open ports (see Ports below);
  `firewall_allowed_sources` for management.
- `grommunio_repo` — deb822 `.sources` + dearmored GPG key; `grommunio_channel`
  (`community`|`supported`) and `grommunio_repo_dist` (`Debian_13`).
- `mariadb` — `mariadb-server`, the gromox/admin schema DB + DB user; tuned for
  grommunio; bound to localhost in all-in-one.
- `redis` — cache backend (toggle `grommunio_redis_enabled`, default **on**).
- `tls` — mode `acme` (default) | `byo` | `selfsigned`; ACME via certbot/lego
  with a renewal systemd timer; wires cert/key into nginx + gromox.

Core (always installed):

- `grommunio_core` — installs `grommunio-common gromox grommunio-admin-api
  grommunio-admin-web grommunio-web`; configures php-fpm pools, nginx vhosts
  (grommunio-web on 443, admin-web on 8443), gromox service config under
  `/etc/gromox`, points gromox at MariaDB + Redis; runs `grommunio-admin`
  config/schema init.

Mail plane:

- `mta` — Postfix; `mta_mode` = `direct` | `smarthost`; `postfix-mysql` lookups
  for grommunio domains/aliases; delivery handoff to gromox; submission
  (587/465). Smarthost mode: relayhost + SASL auth from vault.
- `antispam` — rspamd + ClamAV; rspamd milter into Postfix; DKIM key generation
  per domain (key material emitted for DNS). Toggle, default **on**.

Optional add-ons (each a toggle, defaults noted):

- `grommunio_sync` — EAS. Default **on**.
- `grommunio_dav` — CalDAV/CardDAV. Default **on**.
- `grommunio_chat` — Mattermost-fork chat. Default **off**.
- `grommunio_meet` — Jitsi-based video. Default **off**.
- `grommunio_files` — file storage integration. Default **off**.
- `grommunio_office` — Collabora Online document editing; implies `files`.
  Default **off**.

Data plane:

- `grommunio_provision` — `grommunio-admin` org + mail domain(s) + admin user +
  optional sample users; idempotent existence checks before each create.
- `ldap_sync` — optional LDAP/AD backend config + initial import; off by
  default; targets external directory (e.g. Samba AD).

Lifecycle / infra-optional:

- `backup` — MariaDB dump + gromox mailbox tree + `/etc/gromox` + admin config;
  systemd service+timer. Toggle, default **off**.
- `proxmox_vm` — create the VM/LXC first via `community.proxmox` (mirrors
  `ansible-samba-ad`). Toggle, default **off**.

## Playbooks & repository layout

```text
ansible-grommunio/
├── ansible.cfg                      # inventory, roles_path=roles, become=False, yaml callback
├── site.yml                         # import provision-vm (guarded) then provision-grommunio
├── playbooks/
│   ├── provision-vm.yml             # optional Proxmox VM/LXC (toggle)
│   ├── provision-grommunio.yml      # all-in-one, end-to-end
│   └── users.yml                    # day-2: manage domains/users only
├── inventory/
│   ├── hosts.yml                    # production: empty group grommunio_servers
│   ├── vagrant.yml                  # disposable Debian 13 test box
│   └── group_vars/
│       ├── all/
│       │   ├── main.yml             # all toggles, org/domain, ports, mail mode, TLS mode
│       │   └── vault.yml            # ansible-vault: DB/admin/smarthost/ACME/LDAP secrets
│       └── grommunio_servers.yml
├── roles/                           # os_base, time_sync, host_firewall, grommunio_repo,
│                                    # mariadb, redis, tls, grommunio_core, mta, antispam,
│                                    # grommunio_sync, grommunio_dav, grommunio_chat,
│                                    # grommunio_meet, grommunio_files, grommunio_office,
│                                    # grommunio_provision, ldap_sync, backup, proxmox_vm
├── tests/                           # per-role tests/test-<role>.yml
├── requirements.yml                 # community.general, community.proxmox, community.mysql
├── Vagrantfile                      # Debian 13 single box
├── .yamllint, .envrc, .gitignore
└── README.md
```

`site.yml` imports `provision-vm.yml` (a play that no-ops unless
`provision_vm_enabled`) then `provision-grommunio.yml`. The latter runs the
roles in dependency order: os_base → time_sync → host_firewall → grommunio_repo
→ mariadb → redis → tls → grommunio_core → mta → antispam → optional add-ons →
grommunio_provision → ldap_sync → backup.

## Data flow

Control node → SSH → Debian host. apt repo → packages. `grommunio-admin`
initializes the DB schema in MariaDB and writes admin-api config; org/domain/
users are created through it. nginx terminates TLS and reverse-proxies:
grommunio-web + admin-web (php-fpm) and gromox `http` (MAPI/HTTP, EWS,
ActiveSync, autodiscover, DAV). Postfix (25/587/465) receives mail and hands to
gromox delivery; rspamd runs as a milter and signs DKIM. Redis backs admin-api
and session/cache. Mailbox data lives on the filesystem under the gromox tree;
metadata in MariaDB.

## Ports (host_firewall profile `grommunio`)

- 22 SSH (restricted to `firewall_allowed_sources`)
- 25 SMTP, 587 submission, 465 SMTPS
- 80 HTTP (ACME + redirect), 443 HTTPS (grommunio-web, EAS, EWS, DAV, MAPI/HTTP)
- 143/993 IMAP/IMAPS, 110/995 POP3/POP3S (toggle via gromox imap/pop3)
- 8443 admin-web (restricted to `firewall_allowed_sources` by default)
- Optional: chat/meet ports only when those toggles are on.

## Configuration surface (key variables)

In `group_vars/all/main.yml` (non-secret):

```yaml
# Identity
grommunio_org_name: "Example Org"
grommunio_primary_domain: "example.com"
grommunio_fqdn: "mail.example.com"          # public hostname / cert CN
grommunio_admin_user: "admin@example.com"

# Repo
grommunio_channel: community                 # community | supported
grommunio_repo_dist: Debian_13

# Component toggles
grommunio_redis_enabled: true
grommunio_antispam_enabled: true
grommunio_sync_enabled: true
grommunio_dav_enabled: true
grommunio_chat_enabled: false
grommunio_meet_enabled: false
grommunio_files_enabled: false
grommunio_office_enabled: false              # implies files

# TLS
tls_mode: acme                               # acme | byo | selfsigned
tls_acme_email: "hostmaster@example.com"
tls_byo_cert: ""                             # path, when byo
tls_byo_key: ""

# Mail flow
mta_mode: direct                             # direct | smarthost
mta_smarthost_host: ""
mta_smarthost_port: 587

# Protocols
grommunio_imap_enabled: true
grommunio_pop3_enabled: false

# Directory
ldap_sync_enabled: false

# Lifecycle
backup_enabled: false
provision_vm_enabled: false

# Sample users (idempotent), optional
grommunio_users: []                          # [{username, password_var, displayname}]
```

Secrets in `group_vars/all/vault.yml`: `vault_mariadb_root_password`,
`vault_grommunio_db_password`, `vault_grommunio_admin_password`,
`vault_mta_smarthost_password`, `vault_ldap_bind_password`, sample-user
passwords.

## Error handling & idempotency

- Up-front `assert`s: static IPv4 present; FQDN resolvable and matching
  `grommunio_fqdn`; MariaDB reachable before schema init; `tls_byo_*` paths
  exist when `tls_mode=byo`; ACME email set when `tls_mode=acme`; smarthost host
  set when `mta_mode=smarthost`.
- Existence checks before `grommunio-admin domain add` / `user add` (query
  first, create only if absent); admin password set idempotently.
- `DEBIAN_FRONTEND=noninteractive` + debconf preseed for Postfix
  (`postfix/main_mailer_type`, `mailname`) and any prompting package.
- Service restarts via handlers; ACME renewal via systemd timer + nginx reload.
- DKIM keys generated once and preserved on re-run; DNS records (MX/SPF/DKIM/
  DMARC/autodiscover) emitted via a final `debug`/template summary.

## Testing

- `Vagrantfile`: single Debian 13 box, enough RAM/disk for the full stack.
- `tests/test-<role>.yml`: each role exercised in isolation against the Vagrant
  box (mirrors `ansible-samba-ad/tests/`).
- Lint gate: `.yamllint` (extends default, 120-col warn) + `ansible-lint`.
- Smoke verification matrix: nginx serves grommunio-web over TLS, admin-web
  reachable, `grommunio-admin config check` clean, a test mailbox can send/
  receive locally, EAS/DAV endpoints answer when their toggles are on.

## Open items to confirm during implementation

- Exact `grommunio-admin` subcommands for non-interactive DB schema init and
  org/domain/user creation on the current package version (verify on the
  Vagrant box; the CLI is the source of truth).
- Precise package names for the optional add-ons (chat/meet/files/office) in the
  community repo, and any extra apt repos Collabora needs for `grommunio-office`.
- gromox service unit names and `/etc/gromox` config keys for the current
  release (template against what the package ships).
