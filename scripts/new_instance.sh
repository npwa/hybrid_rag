#!/usr/bin/env bash
# Create the directory layout for one instance (team_rag). Touches nothing outside INSTANCES_DIR/NAME.
#
# Usage:  scripts/new_instance.sh NAME MCP_PORT CONSOLE_PORT [--instances DIR]
#   NAME           letters, digits, '-' and '_' (it becomes the instance name and the systemd instance id)
#   MCP_PORT       port for this instance's MCP server (the personal instance uses 8200)
#   CONSOLE_PORT   loopback port for this instance's console (the personal instance uses 8300)
#   --instances    default ~/instances
#
# Layout:  DIR/NAME/instance.env   INSTANCE_DIR=DIR/NAME/data, ACL_FILE, CONSOLE_PORT
#                   config/        query_config.yaml, console_config.yaml, acl.yaml (empty rules), mcp_tokens.txt (mode 600, generated)
#                   data/          manifest, index, logs, extracted text (INSTANCE_DIR); ignored by git
# Then (by hand): put the source path in an ingest config, run the ingest/chunk/index steps with
#   INSTANCE_DIR=DIR/NAME/data INSTANCE_NAME=NAME .venv/bin/python run_ingest.py --config DIR/NAME/config/ingest_config.yaml
# (ingest, chunk and index read ACL_FILE from the environment; export it from instance.env first.)
# and enable the units:  scripts/install_services.sh --instances DIR   then   systemctl --user enable --now hybrid-rag-mcp@NAME
set -eu
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
INSTANCES="$HOME/instances"; POS=()
while [ $# -gt 0 ]; do
  case "$1" in
    --instances) INSTANCES="$2"; shift ;;
    -h|--help) sed -n '2,/^set /p' "$0" | sed '$d;s/^# \{0,1\}//'; exit 0 ;;
    -*) echo "unknown argument: $1 (try --help)" >&2; exit 2 ;;
    *) POS+=("$1") ;;
  esac
  shift
done
[ "${#POS[@]}" = 3 ] || { echo "usage: new_instance.sh NAME MCP_PORT CONSOLE_PORT [--instances DIR]" >&2; exit 2; }
NAME="${POS[0]}"; MCP_PORT="${POS[1]}"; CONSOLE_PORT="${POS[2]}"
[[ "$NAME" =~ ^[A-Za-z0-9_-]+$ ]] || { echo "bad instance name: $NAME" >&2; exit 2; }
[[ "$MCP_PORT" =~ ^[0-9]+$ && "$CONSOLE_PORT" =~ ^[0-9]+$ ]] || { echo "ports must be numbers" >&2; exit 2; }
[ "$NAME" != default ] || { echo "'default' is the name of the original single-user instance" >&2; exit 2; }
ROOT="$INSTANCES/$NAME"
[ ! -e "$ROOT" ] || { echo "$ROOT already exists; refusing to overwrite" >&2; exit 1; }
mkdir -p "$ROOT/config" "$ROOT/data/logs"
chmod 700 "$ROOT"
printf 'INSTANCE_DIR=%s\nACL_FILE=%s\nCONSOLE_PORT=%s\n' "$ROOT/data" "$ROOT/config/acl.yaml" "$CONSOLE_PORT" > "$ROOT/instance.env"
# working_dir is a placeholder: INSTANCE_DIR overrides it, so it can never point at another instance's data.
sed -e "s#^working_dir:.*#working_dir: $ROOT/data#" \
    -e "s#^mcp_host:.*#mcp_host: 0.0.0.0#" -e "s#^mcp_port:.*#mcp_port: $MCP_PORT#" \
    "$PROJECT_DIR/config/query_config.yaml" > "$ROOT/config/query_config.yaml"
printf '\n# How the MCP tool text names the collection (shown to the model).\nmcp_collection: "the team'"'"'s business documents (what each caller can see depends on their role)"\n' >> "$ROOT/config/query_config.yaml"
sed -e "s#^working_dir:.*#working_dir: $ROOT/data#" -e "s#^port:.*#port: $CONSOLE_PORT#" \
    -e "s#^mcp_port:.*#mcp_port: $MCP_PORT#" -e "s#^query_config:.*#query_config: $ROOT/config/query_config.yaml#" \
    "$PROJECT_DIR/config/console_config.example.yaml" > "$ROOT/config/console_config.yaml"
# access labels: nothing is visible until the admin lists rules (no rule = nobody, not even director)
cat > "$ROOT/config/acl.yaml" <<'YAML'
# Admin-owned. Path rules relative to the source root; the most specific rule wins; no matching rule = nobody.
# See common/acl.py and Doc/secondary_rag.md section 3.
roles: [director]
rules: []
default: []
YAML
# console accounts: empty until the admin adds people with run_users.py (the console refuses to start on a team instance without this file)
( umask 077; printf '# Admin-owned. Made and changed with run_users.py; passwords are stored only as hashes.\nusers: []\n' > "$ROOT/config/users.yaml" )
chmod 600 "$ROOT/config/users.yaml"
printf '\n# Login: accounts and roles come from users.yaml (add people with run_users.py).\nusers_file: users.yaml\n' >> "$ROOT/config/console_config.yaml"
# one token per role set: '<name> <token> roles=a,b'. Start with one for the director; add lines as roles are agreed.
( umask 077; python3 -c "import secrets;print('director-set', secrets.token_urlsafe(32), 'roles=director')" > "$ROOT/config/mcp_tokens.txt" )
chmod 600 "$ROOT/config/mcp_tokens.txt"
echo "created $ROOT"
echo "add the first console user: ./run_users.py --file $ROOT/config/users.yaml add NAME --roles director"
echo "token for the gateway's MCP entry (one line per role set; roles are enforced by the server) (headers.Authorization = \"Bearer <token>\"): $ROOT/config/mcp_tokens.txt"
