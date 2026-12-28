"""Your open pull requests, read through GitHub's own command `gh` when it is installed and signed in."""
import json
import shutil
from datetime import datetime

from cockpit.connectors.run import RunError, run
from cockpit.model import HUB

NOT_SIGNED_IN = 4      # the exit code of gh for it
WORDS = ["gh", "search", "prs", "--author=@me", "--state=open", "--limit=30", "--json=number,title,repository,isDraft,updatedAt"]


def read(settings):
    if not shutil.which("gh"):
        return {"nodes": []}
    try:
        rows = json.loads(run(WORDS, 20))
    except RunError as error:
        if error.code == NOT_SIGNED_IN:
            return {"nodes": []}
        raise
    nodes = [{"id": "pull:all", "kind": "gate", "name": "Pull requests", "state": "waiting" if rows else "idle", "detail": f"{len(rows)} open on GitHub"}]
    for row in rows:
        repo = row["repository"]["nameWithOwner"]
        nodes.append({"id": f"pull:{repo}#{row['number']}", "parent": "pull:all", "kind": "gate", "state": "idle" if row["isDraft"] else "waiting",
                      "name": row["title"] if settings.show_titles else f"Pull request {row['number']}",
                      "detail": f"{repo} {row['number']}" + (", draft" if row["isDraft"] else ""),
                      "at": datetime.fromisoformat(row["updatedAt"].replace("Z", "+00:00")).timestamp()})
    return {"nodes": nodes, "links": [{"from": HUB, "to": "pull:all", "label": "sends changes"}]}
