#!/bin/sh
# Link every .feature under specs/truth/features into the runner of its endpoint.
set -eu
cd "$(dirname "$0")"
for endpoint in backend frontend; do
  find "$endpoint/features" -maxdepth 1 -type l -name '*.feature' -delete
  (cd "$endpoint/features" && find ../../../../specs/truth/features/"$endpoint" -name '*.feature' -exec ln -s {} . \;)
done
