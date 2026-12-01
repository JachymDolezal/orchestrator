#!/bin/sh
# Trust extra certificate authorities mounted at $EXTRA_CA_DIR (Bailey mounts
# its local CAs there, as it does for apps), so the orchestrator can fetch
# its issuer's key set over TLS from a server with a private CA.
#
# The image runs unprivileged, so the system store is not updated. Instead the
# public roots (certifi) and the extra CAs are joined into one bundle, and
# SSL_CERT_FILE points both httpx and urllib (PyJWT's JWKS fetch) at it.
set -eu

ca_dir="${EXTRA_CA_DIR:-/usr/local/share/ca-certificates/custom}"
extra=""
for f in "$ca_dir"/*.crt "$ca_dir"/*.pem; do
    [ -f "$f" ] && extra="$extra $f"
done

if [ -n "$extra" ]; then
    bundle=/tmp/ca-bundle.pem
    cat "$(/app/.venv/bin/python -c 'import certifi; print(certifi.where())')" > "$bundle"
    for f in $extra; do
        { cat "$f"; echo; } >> "$bundle"
    done
    export SSL_CERT_FILE="$bundle"
    echo "trusting extra certificate authorities from $ca_dir:$extra"
fi

exec "$@"
