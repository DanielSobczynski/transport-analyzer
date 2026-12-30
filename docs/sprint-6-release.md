# Static release

Start at the repository root with the Sprint 6.11 environment and the same
temporal, dense and OSM paths. Use a fresh site build. Earlier copies of
data-reader.mjs cannot decode the compressed assets.

```powershell
python -m transport_analyzer.accessibility.site --temporal "$temporal" --dense "$dense" --pbf "$osm"
if ($LASTEXITCODE -ne 0) { throw "Site build failed" }
$site = (Get-ChildItem data/reports/site -Directory -Filter '2*' | Sort-Object Name -Descending | Select-Object -First 1).FullName
python -m transport_analyzer.accessibility.pages --site "$site"
if ($LASTEXITCODE -ne 0) { throw "Staging failed" }
python -m http.server 8004 --bind 127.0.0.1 --directory pages
```

Open http://127.0.0.1:8004/. A modern browser with WebGL 2 and DecompressionStream
is required. The packer refuses to replace an existing pages directory.
Move an earlier build aside before repeating. The report compares unique
geometry and time bytes with their gzip payloads and reports total site bytes.
Only approved application paths and catalogue assets are copied. Hosting uses
ordinary binary files. The browser decompresses locally before checking hashes.

## Acceptance checks

- Inspect the Vistula near Wawel and Tyniec, including islands. Counts printed
  during extraction describe water polygon parts from relations and named
  Vistula line parts. They do not prove continuous riverbank coverage.
  Incomplete relations in regional extracts can leave gaps.
- Check the 45-minute Pychowice holiday scenario at 07:30 against 215,698 residents
  and 2,078 POIs. Test Compare, Analytics, reset view, legend, mobile and CSV.
- Run `node web/verify.mjs pages/data` if Node is available. The manual workflow
  also checks every scenario. The pilot has 60 maps and 12 checks per map.
- Verify source attribution and redistribution permission for the grid, POIs,
  OSM layers and derived files before pushing any data to a public repository.

## Publication

Stop the preview with Ctrl+C. Configure the repository's Pages source as
GitHub Actions. The deployment workflow runs only on manual dispatch from main.
Review the complete pages directory first. The existing ignore rule covers
nested data directories, so explicitly stage only the generated site data.

```powershell
git add pages
git add -f -- pages/data
git diff --cached --stat
```

After reviewing, commit and push the staged site alongside the source update.
Run **Actions → Deploy Transport Analyzer → Run workflow** on main. Check the
deployment URL and repeat acceptance checks on the hosted site. A push alone
does not deploy this workflow.

For v0.1.0, leave the release checkbox off for the first deployment.
Check the hosted version, then run the same workflow on the same main commit
with the release checkbox enabled. That job deploys again before creating the
tag and public release. The job refuses to replace an existing tag.
