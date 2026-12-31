#!/bin/bash
# Prints the images that must be rebuilt for the current commit, separated by spaces. Used by deploy-staging.yml.
# Every image has the commit it was built from in GIT_SHA. An image is rebuilt when its files differ between that
# commit and HEAD, or when it does not exist yet. Needs crane and the full Git history.
# Usage: images-to-build.sh <ghcr-owner>
set -euo pipefail
owner=$1

for image in gateway events inventory booking payments tickets frontend; do
  if [ "$image" = frontend ]; then
    paths=(frontend)
  else
    paths=("services/$image" libs .dockerignore)
  fi

  built_from=$(crane config "ghcr.io/$owner/seatsnap-$image:staging" | grep -oE 'GIT_SHA=[0-9a-f]{40}' | head -1 | cut -d= -f2) || built_from=""
  if [ -n "$built_from" ] && git diff --quiet "$built_from" HEAD -- "${paths[@]}"; then
    echo "$image: up to date (built from ${built_from::7})" >&2
  else
    echo "$image: build (staging image is from ${built_from:-nowhere})" >&2
    echo -n "$image "
  fi
done
