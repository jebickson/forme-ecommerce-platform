"""Stage repository runbooks, customer contracts, and locally bundled assets."""
import json
from pathlib import Path
import sys

from mkdocs.structure.files import File

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
from generate import PUBLIC, ROOT, SERVICES
from reference import collection, database_page, environment, operation_page

GUIDES = ("ARCHITECTURE.md", "CONTRIBUTING.md", "SECURITY.md", "CICD.md", "PERFORMANCE.md", "MONITORING.md",
          "BACKUP.md", "DISASTER_RECOVERY.md", "LOAD_TESTING.md", "RESILIENCE.md", "CLOUD_DEPLOYMENT.md", "frontend/tests/security-e2e.md")


def on_files(files, *, config):
    def content(name, data):
        files.append(File.generated(config, name, content=data))

    for name in GUIDES:
        content(name, (ROOT / name).read_text(encoding="utf-8").replace("](docs/", "]("))
    for name in SERVICES:
        content(f"api/{name}.md", operation_page(name))
        content(f"database/{name}.md", database_page(name))
        content(f"api/specs/{name}.json", (PUBLIC / "openapi" / f"{name}.json").read_text(encoding="utf-8"))
        content(f"api/collections/{name}.postman_collection.json", json.dumps(collection(name), indent=2))
    content("api/collections/isolated.postman_environment.json", json.dumps(environment(), indent=2))
    mermaid = TOOLS / "node_modules/mermaid/dist/mermaid.min.js"
    files.append(File.generated(config, "assets/mermaid.min.js", abs_src_path=str(mermaid)))
    files.append(File.generated(config, "assets/mermaid-LICENSE.txt", abs_src_path=str(mermaid.parents[1] / "LICENSE")))
    return files
