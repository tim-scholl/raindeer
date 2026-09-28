# ADR-0007: SeaweedFS as local S3-compatible object storage

- Status: Accepted
- Date: 2026-09-28

## Context

The stack needs S3-compatible storage for encrypted documents and raw corpus snapshots
(phase 3), and Langfuse needs S3 storage for events and media (task 0.4). The plan left the
choice between MinIO, Garage and SeaweedFS open until it was clear which one ships maintained
Docker images. Production uses managed object storage, so this choice covers local development
and a possible shared dev server.

State as of 2026-09-28:

- **MinIO:** The Community Edition went source-only in October 2025 and into maintenance in
  December 2025, and the repository was archived on 2026-04-25. Reports say the Docker Hub images
  were removed in September 2026. It gets no security fixes.
- **Garage:** maintained, AGPLv3, `dxflrs/garage` v2.4.1 (2026-09-08). A single node needs an init
  step to assign a layout and create keys and buckets. Langfuse's documentation doesn't list it.
- **SeaweedFS:** maintained, Apache 2.0, `chrislusf/seaweedfs` 4.47 (4.48 was released on
  2026-09-28, before its image was published). Langfuse lists it as
  officially supported, and its Helm chart bundles it by default from v2.0.0. `weed server -s3` runs
  as one container.

## Decision

- Use SeaweedFS, image `chrislusf/seaweedfs` pinned to a release tag, as one `weed server -s3`
  container. The S3 API is published on host port 9000 (container port 8333).
- Always start it with `-s3.config`. Without a config, the S3 gateway accepts requests with any
  credentials. The entrypoint writes the identities file from `RAINDEER_S3_ACCESS_KEY` and
  `RAINDEER_S3_SECRET_KEY` and refuses to start if either is missing.
- Only the S3 gateway listens on the network. The master, volume server and filer have no
  authentication, and anything that reaches them bypasses S3 auth. So they bind to loopback
  (`-ip=127.0.0.1 -ip.bind=127.0.0.1`, S3 with `-s3.ip.bind=0.0.0.0`). The Iceberg and Lance
  endpoints are switched off.
- The S3 gateway's gRPC port (8333 + 10000) binds with the HTTP port and serves an IAM API
  (`PutIdentity`, `PutPolicy`, and so on) without authentication, unless gRPC mTLS is configured.
  It cannot be switched off in 4.47. SeaweedFS therefore sits on its own compose network
  (`storage`), which only services that need S3 join. Only the HTTP port is published to the host.
  Before SeaweedFS runs on a shared server, configure gRPC mTLS or keep this isolation.
- Clients use path-style addressing.
- Buckets are created by the tasks that need them: Langfuse in 0.4, documents and corpus in
  phase 3.

## Consequences

One small container serves the app and Langfuse. Langfuse's defaults assume MinIO, so task 0.4
sets its S3 endpoint variables explicitly. The object store stays behind the S3 API, so the
managed store in production is a configuration change.

## Alternatives considered

- **MinIO:** unmaintained upstream with no security fixes. The remaining images are third-party
  rebuilds or the last community image.
- **Garage:** maintained and light, but it needs a layout and key init step, and Langfuse doesn't
  list it as supported.
