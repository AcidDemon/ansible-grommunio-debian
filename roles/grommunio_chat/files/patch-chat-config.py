#!/usr/bin/env python3
"""
Patch /etc/grommunio-chat/config.json with Ansible-managed settings.
Only updates the specific keys we own; leaves all other Mattermost runtime state intact.
Prints CHANGED if the file was modified, UNCHANGED otherwise.
Usage: patch-chat-config.py <config_path> <db_user> <db_host> <db_name> <site_url> <listen_address>
Password is read from the CHAT_DB_PASSWORD environment variable (never on the command line).
"""
import json
import os
import sys
import tempfile

config_path = sys.argv[1]
db_user = sys.argv[2]
db_password = os.environ["CHAT_DB_PASSWORD"]
db_host = sys.argv[3]
db_name = sys.argv[4]
site_url = sys.argv[5]
listen_address = sys.argv[6]

dsn = (
    f"{db_user}:{db_password}@tcp({db_host}:3306)"
    f"/{db_name}?charset=utf8mb4,utf8&readTimeout=30s&writeTimeout=30s"
)

with open(config_path, "r") as f:
    config = json.load(f)

# Check only the specific values we manage (value-level comparison, not JSON serialization).
sql = config.get("SqlSettings", {})
svc = config.get("ServiceSettings", {})

needs_change = (
    sql.get("DriverName") != "mysql"
    or sql.get("DataSource") != dsn
    or svc.get("SiteURL") != site_url
    or svc.get("ListenAddress") != listen_address
)

if not needs_change:
    print("UNCHANGED")
    sys.exit(0)

# Apply patches
config.setdefault("SqlSettings", {})
config["SqlSettings"]["DriverName"] = "mysql"
config["SqlSettings"]["DataSource"] = dsn

config.setdefault("ServiceSettings", {})
config["ServiceSettings"]["SiteURL"] = site_url
config["ServiceSettings"]["ListenAddress"] = listen_address

# Write atomically, preserving Mattermost's own JSON formatting
config_dir = os.path.dirname(os.path.abspath(config_path))
fd, tmp_path = tempfile.mkstemp(dir=config_dir)
try:
    with os.fdopen(fd, "w") as f:
        json.dump(config, f, indent=4)
        f.write("\n")
    # Preserve ownership/permissions
    st = os.stat(config_path)
    os.chmod(tmp_path, st.st_mode)
    os.chown(tmp_path, st.st_uid, st.st_gid)
    os.replace(tmp_path, config_path)
except Exception:
    try:
        os.unlink(tmp_path)
    except OSError:
        pass
    raise

print("CHANGED")
