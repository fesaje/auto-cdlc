Release notes, one file per version: `vX.Y.Z.md`, with `X.Y.Z` = `VERSION` in `auto_cdlc.py`.

Adding the file to `main` publishes the release (see `.github/workflows/release.yml`). An optional first line
`<!-- title: Batch screen -->` makes the release title "vX.Y.Z – Batch screen" (it helps people find it). Format:
"**English** | [Español](#español)", "### Changes", "### Install / update", then "## Español"
(two hashes: the updater looks for it), "### Cambios", "### Instalar / actualizar".

It builds one zip per system (windows, linux, mac) with that system's cdlc-pack from the `cdlc-pack-bin`
pre-release (`.github/workflows/cdlc-pack.yml` keeps it up to date).

Publish outside LaLiga match times: Cloudflare IPs get blocked in Spain and the results server stops answering.
