# Agent notes for docker-updater

## Mandatory release process (every feature / fix)

When adding features or fixing bugs, **always**:

1. Bump `VERSION` with `python scripts/bump_version.py patch` (or minor/major)
2. Commit including `VERSION`
3. `git push origin master` so GitHub Actions builds and pushes:
   - `ghcr.io/haoyu010/docker-updater:latest`
   - `ghcr.io/haoyu010/docker-updater:<version>`
4. Upgrade production host `192.168.10.14`:
   ```bash
   sudo docker pull ghcr.io/haoyu010/docker-updater:latest
   cd /vol1/1000/docker/dockerup
   # compose image should track latest or the new version tag
   sudo docker compose up -d --force-recreate
   ```
5. Verify Web sidebar shows the new version (port 3009 · vX.Y.Z) and `/api/version`

Never ship code to the server by local `docker compose build` alone when a versioned GHCR image is expected.
