"""Generate the Buildx matrix from the service directory names."""
import json

SERVICES = ("user", "product", "cart", "order", "payment", "delivery", "notification", "support")

if __name__ == "__main__":
    import os

    targets = {}
    for service in SERVICES:
        name = f"{service}-service"
        targets[name] = {"context": f"services/{name}", "tags": [f"shop-ci/{name}:local"],
                         "contexts": {"resilience": "infrastructure/resilience", "api_docs": "infrastructure/api-docs"}}
        if os.getenv("GITHUB_ACTIONS") == "true":
            targets[name]["labels"] = {
                "org.opencontainers.image.source": f"https://github.com/{os.environ['GITHUB_REPOSITORY']}",
                "org.opencontainers.image.revision": os.environ["GITHUB_SHA"],
            }
            targets[name]["cache-from"] = [f"type=gha,scope={name}"]
            if os.getenv("GITHUB_EVENT_NAME") != "pull_request":
                targets[name]["cache-to"] = [f"type=gha,scope={name},mode=min,ignore-error=true"]
    if os.getenv("SHOP_CI_CONTAINER_FRONTEND") == "1":
        frontend = {"context": "frontend", "dockerfile": "Dockerfile.cloud",
                    "tags": ["shop-ci/frontend:local"],
                    "args": {"CLOUD_ORIGIN": "https://localhost:13443"}}
        if os.getenv("GITHUB_ACTIONS") == "true":
            frontend["cache-from"] = ["type=gha,scope=frontend,version=2"]
            frontend["cache-to"] = ["type=gha,scope=frontend,version=2,mode=min,ignore-error=true"]
        targets["frontend"] = frontend
    print(json.dumps({"group": {"default": {"targets": list(targets)}}, "target": targets}))
