#!/usr/bin/env bash
set -euo pipefail
: "${VERSION:?}" "${RUNNER_TEMP:?}" "${GITHUB_SHA:?}" "${GITHUB_REPOSITORY:?}"
python3 - "$VERSION" <<'PY'
import re
import sys
version = sys.argv[1]
if not re.fullmatch(r"v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?", version):
    sys.exit("Provide vMAJOR.MINOR.PATCH with an optional prerelease suffix.")
suffix = version.partition("-")[2]
if any(part.isdigit() and part.startswith("0") and len(part) > 1 for part in suffix.split(".")):
    sys.exit("Numeric prerelease identifiers cannot have leading zeroes.")
if len(version) > 100:
    sys.exit("Version is too long for image tags.")
PY

if [[ ${PUBLISH_IMAGES:-false} == true && ${PUBLISH:-false} != true ]]; then
  echo 'Image publishing also requires an approved release.'
  exit 1
fi
if [[ ${PUBLISH:-false} == true && ${APPROVAL:-} != "PUBLISH $VERSION" ]]; then
  echo 'Publication confirmation does not match the selected version.'
  exit 1
fi
out="$RUNNER_TEMP/shop-release"
archive="jebicksonshop-$VERSION.tar.gz"
if [[ $1 == prepare ]]; then
  read -r run_id result <<< "$(gh api --method GET "repos/$GITHUB_REPOSITORY/actions/workflows/ci.yml/runs" \
    -f head_sha="$GITHUB_SHA" -f branch="${DEFAULT_BRANCH:?}" -f event=workflow_dispatch -f per_page=30 \
    --jq '[.workflow_runs[] | select(.display_title == "Platform CI / full-stack")] | first | [.id, .conclusion] | @tsv')"
  if [[ "$result" != success ]]; then
    echo "The latest full-stack Platform CI result for this commit is not successful."
    exit 1
  fi
  integration="$(gh api --method GET "repos/$GITHUB_REPOSITORY/actions/runs/$run_id/jobs" -f per_page=100 \
    --jq '[.jobs[] | select(.name == "Frontend, Compose and integration" and .conclusion == "success")
          | .steps[] | select(.name == "Scan complete service images")] | first | .conclusion')"
  if [[ "$integration" != success ]]; then
    echo 'The selected run did not execute the required full-stack image scan.'
    exit 1
  fi
  if git show-ref --verify --quiet "refs/tags/$VERSION"; then
    echo 'That version already has a Git tag.'
    exit 1
  fi
  # git archive uses the commit timestamp and canonical path ordering.
  mkdir -p "$out"
  git -c core.autocrlf=false archive --format=tar --prefix="jebicksonshop-$VERSION/" "$GITHUB_SHA" |
    gzip -n >"$out/$archive"
  (cd "$out" && sha256sum "$archive" >SHA256SUMS)
  {
    printf '# %s\n\nCommit: %s\n\n' "$VERSION" "$GITHUB_SHA"
    previous="$(git describe --tags --match 'v[0-9]*' --abbrev=0 "$GITHUB_SHA" 2>/dev/null || true)"
    range="$GITHUB_SHA"
    if [[ -n "$previous" ]]; then range="$previous..$GITHUB_SHA"; fi
    git log --no-merges --format='- %s (%h)' -100 "$range"
  } >"$out/release-notes.md"
  exit
fi

[[ $1 == publish && ${PUBLISH:-false} == true && -f "$out/$archive" ]]
if [[ ${PUBLISH_IMAGES:-false} == true ]]; then
  printf '%s' "$GH_TOKEN" | docker login ghcr.io -u "$GITHUB_ACTOR" --password-stdin
  trap 'docker logout ghcr.io >/dev/null' EXIT
  namespace="ghcr.io/${GITHUB_REPOSITORY,,}"
  for service in user product cart order payment delivery notification support; do
    image="$namespace/$service-service:$VERSION"
    # Check all eight before pushing to avoid overwriting an existing tag.
    if result="$(docker manifest inspect "$image" 2>&1)"; then
      echo "Image version already exists for $service."
      exit 1
    fi
    if ! grep -qiE 'manifest unknown|no such manifest' <<<"$result"; then
      echo "Could not confirm that the GHCR tag for $service is available. Check package permissions."
      exit 1
    fi
  done
  for service in user product cart order payment delivery notification support; do
    image="$namespace/$service-service:$VERSION"
    docker tag "shop-ci/$service-service:local" "$image"
    docker push "$image"
    digest="$(docker inspect --format '{{index .RepoDigests 0}}' "$image")"
    [[ "$digest" == *@sha256:* ]]
    printf '%s %s\n' "$image" "$digest" >>"$out/images.txt"
  done
fi

# Create the version atomically against the verified commit. The API rejects an existing tag.
gh api --method POST "repos/$GITHUB_REPOSITORY/git/refs" \
  -f ref="refs/tags/$VERSION" -f sha="$GITHUB_SHA" --silent
assets=("$out/$archive" "$out/SHA256SUMS")
if [[ -f "$out/images.txt" ]]; then assets+=("$out/images.txt"); fi
prerelease=()
if [[ "$VERSION" == *-* ]]; then prerelease=(--prerelease); fi
gh release create "$VERSION" "${assets[@]}" --repo "$GITHUB_REPOSITORY" --verify-tag \
  --title "JebicksonShop $VERSION" --notes-file "$out/release-notes.md" "${prerelease[@]}"
