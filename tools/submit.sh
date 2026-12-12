#!/usr/bin/env bash
# Usage: tools/submit.sh "https://www.loom.com/share/..."   (video URL optional)
set -euo pipefail
cd "$(dirname "$0")/.." && source .env
python3 -c "
import json, sys
d = {'github_repo_url': 'https://github.com/whatdhack/space-race-whatdhack',
     'architecture_notes': open('docs/architecture_notes.txt').read().strip()}
if len(sys.argv) > 1 and sys.argv[1]: d['video_url'] = sys.argv[1]
print(json.dumps(d))" "${1:-}" > /tmp/sr_submission.json
curl -sS -X POST -H "Authorization: Bearer $SPACERACE_TOKEN" -H "Content-Type: application/json" \
  --data-binary @/tmp/sr_submission.json "$SPACERACE_API_URL/v1/company/submission"
echo
