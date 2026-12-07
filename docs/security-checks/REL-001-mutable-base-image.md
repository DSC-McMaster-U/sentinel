# REL-001 · Mutable base image

## Why it matters

A registry can change which image a tag identifies. Rebuilding the same release commit can therefore introduce different base layers without a reviewed source change. [Docker build best practices](https://docs.docker.com/build/building/best-practices/#pin-base-image-versions)

## Detection and evidence

Inspect each changed `FROM [--platform=…] image [AS stage]` instruction. For a literal external image, report a finding unless the reference ends with a valid SHA-256 digest (64 hexadecimal digits after `@sha256:`). Exclude `scratch` and references to previously declared stage aliases. Use full head text to resolve stage names when patch context is insufficient. Skip unresolved build arguments and unsupported digest algorithms.

Cite the new Dockerfile path, instruction lines and image reference. Recommend a reviewed digest bump with a readable version tag. The [latest-tag fixture](../../evaluation/fixtures/risky/release-dockerfile-latest-and-curl-bash.json) and [version-tag fixture](../../evaluation/fixtures/risky/release-dockerfile-version-tag.json) point to line 1. The [safe bump](../../evaluation/fixtures/safe/release-dockerfile-digest-bump.json) keeps the digest pin.

## Severity guidance

- **Medium:** no tag, `latest`, or another floating tag such as `20`, `20-alpine` or `slim`. These references do not identify a complete version.
- **Low:** a complete numeric `major.minor.patch` tag without a digest, optionally prefixed by `v` or followed by a hyphenated suffix, such as `node:20.11.1` or `node:20.11.1-slim`. Recognize this tag shape with `v?[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9_.-]+)?` matched against the entire tag. Tags outside this definition receive medium severity. A version tag narrows the intended release but can still be reassigned.
- **No finding:** a valid SHA-256 digest pin, including a reference that also carries a tag.

## Limitations

The rule is deterministic. A registry may enforce tag immutability outside the repository. A human can document that control. A valid digest establishes a content identity without establishing the publisher's trustworthiness.
