#!/bin/sh
# Writes the S3 identities file from the environment, starts SeaweedFS (master, volume, filer, S3),
# then creates missing buckets. The health check passes only once the buckets exist.
# Fails if a key is missing: without -s3.config the gateway would accept any credentials (ADR-0007).
# Keys are pasted into JSON unescaped, so use the generator from .env.example (letters, digits, - and _).
set -eu

: "${RAINDEER_S3_ACCESS_KEY:?RAINDEER_S3_ACCESS_KEY is not set}"
: "${RAINDEER_S3_SECRET_KEY:?RAINDEER_S3_SECRET_KEY is not set}"
: "${LANGFUSE_S3_ACCESS_KEY:?LANGFUSE_S3_ACCESS_KEY is not set}"
: "${LANGFUSE_S3_SECRET_KEY:?LANGFUSE_S3_SECRET_KEY is not set}"

rm -f /tmp/buckets-ready
umask 077
# The langfuse identity may only use its own bucket; the bucket must also be owned by it (see below).
cat > /tmp/s3.json <<EOF
{
  "identities": [
    {
      "name": "raindeer",
      "credentials": [
        {"accessKey": "${RAINDEER_S3_ACCESS_KEY}", "secretKey": "${RAINDEER_S3_SECRET_KEY}"}
      ],
      "actions": ["Admin", "Read", "List", "Tagging", "Write"]
    },
    {
      "name": "langfuse",
      "credentials": [
        {"accessKey": "${LANGFUSE_S3_ACCESS_KEY}", "secretKey": "${LANGFUSE_S3_SECRET_KEY}"}
      ],
      "actions": ["Read:langfuse", "Write:langfuse", "List:langfuse"]
    }
  ]
}
EOF

# Master, volume and filer have no authentication, so they listen on loopback only; the S3 gateway
# is the one component reachable from the network. Iceberg and Lance endpoints are not used.
# Each bucket is a collection that grabs several volumes on its first write; the default of 8
# volumes left none for `documents` once Langfuse had written. Volumes aren't preallocated, so
# unused slots cost no disk.
weed server -dir=/data -ip=127.0.0.1 -ip.bind=127.0.0.1 -volume.max=64 \
  -s3 -s3.ip.bind=0.0.0.0 -s3.port=8333 -s3.config=/tmp/s3.json \
  -s3.port.iceberg=0 -s3.port.lance=0 &
server=$!
trap 'kill -TERM "$server" 2>/dev/null' TERM INT

# ensure_bucket NAME OWNER: creates the bucket unless it exists. Non-admin identities can only use
# buckets they own, so OWNER is the identity that works with it.
ensure_bucket() {
  if wget -q -O /dev/null "http://127.0.0.1:8888/buckets/$1/"; then
    return 0
  fi
  echo "s3.bucket.create -name $1 -owner $2" | weed shell -master=127.0.0.1:9333 -filer=127.0.0.1:8888
  # Check the result instead of relying on weed shell's exit status.
  wget -q -O /dev/null "http://127.0.0.1:8888/buckets/$1/" || {
    echo "entrypoint: bucket $1 was not created" >&2
    exit 1
  }
}

until wget -q -O /dev/null http://127.0.0.1:8333/healthz; do
  kill -0 "$server" 2>/dev/null || exit 1
  sleep 1
done
ensure_bucket langfuse langfuse
# Encrypted document files (ADR-0015); only the raindeer identity (Admin) uses it.
ensure_bucket documents raindeer
# Raw Finlex XML of the legal corpus (ADR-0020); public data, also used only by raindeer.
ensure_bucket corpus raindeer
touch /tmp/buckets-ready

# wait returns early when the trap fires; then wait again until the server has exited.
status=0
wait "$server" || status=$?
if kill -0 "$server" 2>/dev/null; then
  wait "$server" || status=$?
fi
exit "$status"
