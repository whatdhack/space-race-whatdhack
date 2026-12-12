#!/usr/bin/env sh
set -eu

BASE_URL="${SPACERACE_API_URL:-https://space-race.durableintel.com}"
TOKEN="${SPACERACE_API_TOKEN:-}"
KIT_DIR="${SPACERACE_KIT_DIR:-./spacerace-kit}"

echo "[Space Race v18] Creating connectivity kit in ${KIT_DIR} (server: ${BASE_URL})"
mkdir -p "${KIT_DIR}"
cd "${KIT_DIR}"

if [ -n "${TOKEN}" ]; then
  curl -fsSL -H "Authorization: Bearer ${TOKEN}" "${BASE_URL}/sdk/spacerace_client.py" -o spacerace_client.py
  curl -fsSL -H "Authorization: Bearer ${TOKEN}" "${BASE_URL}/sdk/mcp_server.py" -o mcp_server.py
  curl -fsSL -H "Authorization: Bearer ${TOKEN}" "${BASE_URL}/sdk/spacerace_stream_demo.py" -o spacerace_stream_demo.py
  curl -fsSL -H "Authorization: Bearer ${TOKEN}" "${BASE_URL}/sdk/README.md" -o README.md
  curl -fsSL -H "Authorization: Bearer ${TOKEN}" "${BASE_URL}/SKILL.md?token=${TOKEN}" -o SKILL.md
else
  curl -fsSL "${BASE_URL}/sdk/spacerace_client.py" -o spacerace_client.py
  curl -fsSL "${BASE_URL}/sdk/mcp_server.py" -o mcp_server.py
  curl -fsSL "${BASE_URL}/sdk/spacerace_stream_demo.py" -o spacerace_stream_demo.py
  curl -fsSL "${BASE_URL}/sdk/README.md" -o README.md
  curl -fsSL "${BASE_URL}/SKILL.md" -o SKILL.md
fi
chmod +x mcp_server.py spacerace_stream_demo.py

MCP_TOKEN_VAL="${TOKEN:-<YOUR_TEAM_TOKEN>}"
cat > .mcp.json <<EOF
{
  "mcpServers": {
    "spacerace": {
      "type": "http",
      "url": "${BASE_URL}/mcp",
      "headers": {
        "Authorization": "Bearer ${MCP_TOKEN_VAL}"
      }
    }
  }
}
EOF

echo "[Space Race v18.3] Wrote spacerace_client.py, spacerace_stream_demo.py, mcp_server.py, README.md, SKILL.md, and .mcp.json"
echo "  Claude Code MCP: claude mcp add --transport http spacerace ${BASE_URL}/mcp --header \"Authorization: Bearer ${MCP_TOKEN_VAL}\""
echo "  OpenAI Codex MCP: export SPACERACE_API_TOKEN=\"${MCP_TOKEN_VAL}\" && codex mcp add spacerace --url ${BASE_URL}/mcp --bearer-token-env-var SPACERACE_API_TOKEN"

if [ -n "${TOKEN}" ]; then
  echo "[Space Race v18.3] Running \$0 handshake & 32-tick stream cursor check"
  SPACERACE_API_URL="${BASE_URL}" SPACERACE_API_TOKEN="${TOKEN}" python3 spacerace_stream_demo.py --handshake
else
  echo "[Space Race v18.3] Set SPACERACE_API_TOKEN=sr-... and run: python3 spacerace_stream_demo.py --handshake"
fi
