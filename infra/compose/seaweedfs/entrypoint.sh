#!/bin/sh
# Writes the S3 identities file from the environment, then starts SeaweedFS (master, volume, filer, S3).
# Fails if a key is missing: without -s3.config the gateway would accept any credentials (ADR-0007).
# Keys are pasted into JSON unescaped, so use hex values (see .env.example).
set -eu

: "${RAINDEER_S3_ACCESS_KEY:?RAINDEER_S3_ACCESS_KEY is not set}"
: "${RAINDEER_S3_SECRET_KEY:?RAINDEER_S3_SECRET_KEY is not set}"

umask 077
cat > /tmp/s3.json <<EOF
{
  "identities": [
    {
      "name": "raindeer",
      "credentials": [
        {"accessKey": "${RAINDEER_S3_ACCESS_KEY}", "secretKey": "${RAINDEER_S3_SECRET_KEY}"}
      ],
      "actions": ["Admin", "Read", "List", "Tagging", "Write"]
    }
  ]
}
EOF

# Master, volume and filer have no authentication, so they listen on loopback only; the S3 gateway
# is the one component reachable from the network. Iceberg and Lance endpoints are not used.
exec weed server -dir=/data -ip=127.0.0.1 -ip.bind=127.0.0.1 \
  -s3 -s3.ip.bind=0.0.0.0 -s3.port=8333 -s3.config=/tmp/s3.json \
  -s3.port.iceberg=0 -s3.port.lance=0
