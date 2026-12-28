# Maintenance guide

This page is for the owner of this profile repository. It explains how the automation works, what must be true before it runs, how to check that it is healthy, and what to do when it is not. Every command can be pasted as written. Replace `<run-id>` and `<sha>` where shown.

## Where to run these commands

Run them from a clone of `main`, or from anywhere if you keep the `--repo gitchrisqueen/gitchrisqueen` flag that every `gh` command here carries. A `git` command that needs a clone is written for the clone's own folder; from another folder use `git -C <clone>` instead. Run `gh auth setup-git` once before any `git push`, so that `git` uses the same credential as `gh`. The `git` commands assume a clone whose `origin` remote is `gitchrisqueen/gitchrisqueen` (check with `git remote get-url origin`). The seed step in the first-run checklist works in a scratch clone of its own and ends with `cd ..` to get back out of it.

## How it works

Four workflows live in `.github/workflows/`.

| Workflow | Runs | What it does | Writes to |
| --- | --- | --- | --- |
| `ci.yml` | every pull request and every push except a push to the `output` branch, no path filter | offline tests, `actionlint`, SVG lint, colour-contrast check, supply-chain and wording checks, a read-only dry run of the generator and of the snake | nothing (uploads artifacts only) |
| `profile.yml` | daily at 06:23 UTC, on manual dispatch, and on a push to `main` that touches `scripts/**`, `data/**` or the workflow file | checks the two generated blocks in `README.md`; opens the failure issue when the merged list is behind GitHub | nothing (uploads an artifact and opens or updates an issue) |
| `snake.yml` | daily at 05:37 UTC, on manual dispatch, and on a push to `main` that touches `scripts/**`, `data/**` or the workflow file | draws the contribution-calendar snake (it grows as it eats active days) and its still-image twins | four SVG files on the `output` branch |
| `metrics.yml` | weekly on Monday at 07:17 UTC (cron `17 7 * * 1`) and on manual dispatch | saves a snapshot of this repository's GitHub traffic (see "Weekly traffic snapshot" below) | one dated JSON file per run on the `metrics-data` branch |

The two scheduled profile workflows share one shape. `snake.yml` writes to `output`, and the `store` job of `metrics.yml` writes to `metrics-data`; `profile.yml` never writes to `main`, and nothing pushes to `main`, so `main` can require pull requests:

1. `generate-text` (profile) or `generate-snake` (snake) has read-only access. It builds the new content, checks it, and uploads it as an artifact. The snake generator is this repo's own `scripts/make_growing_snake.py` (standard library only); it reads the contribution calendar with the read-only token and fails the run on any malformed value. No third-party action is used.
2. In `snake.yml`, `publish` is the only job that can write. It runs only on `main`, downloads the artifact, checks it again with the scripts that are on `main`, copies only the named files, and commits as `github-actions[bot]` to `output`. In `profile.yml` the matching job is `drift`: read-only, it downloads the artifact, runs the guard, and fails when the merged list on `main` differs from the generated one. When it fails, `report` opens the issue; download the `profile-text` artifact from that run, copy its `README.md` over `README.md`, and land it through a pull request. The flagship badges are drawn live by shields.io, so a status change needs no commit.
3. `report` runs only when the run failed. It opens one issue for its own workflow, or updates the one that is already open. The body is fixed text: workflow, stage, which generated block failed, run link.
4. `close` runs only after a fully clean run and closes that workflow's open issue.

Rules that hold everywhere:

- Every workflow starts with `permissions: {}`. Each job asks for the least it needs: `contents: read` to generate, `contents: write` to publish to `output` (`snake.yml`) or to `metrics-data` (the `store` job of `metrics.yml`), `issues: write` to report or close. The `snapshot` job of `metrics.yml` is read-only (`contents: read`). No job holds both write scopes.
- The writers are serialised: `snake.yml` uses the group `output-branch` for `output`, and `metrics.yml` uses the group `metrics-main`; both set `cancel-in-progress: false`. Nothing force-pushes and nothing pushes to `main`.
- On any ref other than `main`, `profile.yml` and `snake.yml` are dry runs: they build and upload, and write nothing. `metrics.yml` skips both of its jobs (`snapshot` and `store`) on any ref other than `main`.
- The README keeps two generated blocks, between `<!-- MERGED-UPSTREAM:START -->` and `<!-- MERGED-UPSTREAM:END -->`, and between `<!-- FLAGSHIPS:START -->` and `<!-- FLAGSHIPS:END -->`. The guard (`scripts/guard_publish.py`) rejects any change outside those markers, any row that does not match the exact row format, any link that is not on `github.com` (the one exception is the two fixed shields.io badge URLs that a flagship row in the exact row format may carry: a status badge, and a version badge when `release` is true), and any repository that is not in `data/allowlist.json`.
- A hand edit inside the markers is overwritten when you land the generated README, and the `drift` job compares the merged list on `main` against it, so land that list through a pull request. Change the data files (`data/allowlist.json`, `data/pr-notes.json`, `data/flagships.json`; the formats are in `docs/DATA-FILES.md`) or the text outside the markers instead.
- No daily timestamp is written to `main`, so the history only moves when the data does.
- The status badge's colour comes from shields.io and is the live answer; the word in the badge's alt text is what this script saw at its last run, so the two can differ for a few hours. If shields.io is down the Status column shows broken images and nothing alerts, because the run itself is green.
- A green row in the status table means the named check ran and passed, nothing more. For `panthera` the check reads `Daily pipeline run`: green means the pipeline ran, not that the data is healthy. That repository has its own health-check workflow, which files an issue there when a day's data is dead; read that, not this table, for data health. Details are in `docs/DATA-FILES.md`.

Two things about `ci` that are not obvious:

- Its dry run of the generator reads the live GitHub API, the same way the daily run does. An API outage or a rate limit can therefore turn `ci` red on a change that is correct. Re-run the failed job once the API answers; a re-run fixes it. A red `ci` that stays red on a re-run is a real problem.
- It skips pushes to the `output` branch, because that branch holds only the four SVG files and has none of the repository's code, so a run there could only fail. Every other push and every pull request runs `ci`, with no path filter.

Cost: the repository is public and every job uses a standard GitHub-hosted runner, which costs nothing. If the repository were ever made private, the minutes would count against the account's Actions quota, and the schedule and the timeouts would need a second look.

To run the offline tests locally:

```
python -m pip install --require-hashes --only-binary=:all: -r requirements-ci.txt
python -m pytest tests -q
```

## Prerequisites, with a check for each

Run these once before the first run, and again after any settings change. The expected result is in the last column.

| Prerequisite | Check | Expect |
| --- | --- | --- |
| Actions are enabled | `gh api repos/gitchrisqueen/gitchrisqueen/actions/permissions --jq '{enabled, allowed_actions}'` | `enabled` is `true` |
| Allowed actions include what the workflows use | `gh api repos/gitchrisqueen/gitchrisqueen/actions/permissions/selected-actions` (only meaningful when `allowed_actions` is `selected`) | `github_owned_allowed` is `true`, which covers every `actions/*` action the workflows use, and `patterns_allowed` is `[]` because no third-party action is used. The same call without the `selected-actions` ending also shows `sha_pinning_required`, which is `true`; every `uses:` line is pinned by full commit SHA |
| Issues are enabled | `gh repo view gitchrisqueen/gitchrisqueen --json hasIssuesEnabled --jq .hasIssuesEnabled` | `true` (if `false`, the report and close jobs do nothing, so failures raise no issue) |
| You are watching Issues for this repository | `gh api repos/gitchrisqueen/gitchrisqueen/subscription --jq '{subscribed, ignored}'` | `subscribed` is `true` and `ignored` is `false`. A 404 means you are not watching. The command cannot show which events you get, so open the Watch menu on the repository page and choose All activity, or Custom with Issues ticked. A failure issue notifies only people who watch Issues; if nobody does, a failed run is silent |
| Labels exist | `gh label list --repo gitchrisqueen/gitchrisqueen --search profile-automation` | both labels below are listed |
| The push credential holds the right scopes | `gh auth status` | account `gitchrisqueen`; scopes include `repo` and `workflow` (a fine-grained token needs Contents, Workflows, Issues and Actions write) |
| That credential can push | `gh api repos/gitchrisqueen/gitchrisqueen --jq .permissions.push` | `true` |
| No ruleset blocks the snake publish job (it pushes to `output`) or the metrics store job (it pushes to `metrics-data`); neither pushes to `main` | `gh api repos/gitchrisqueen/gitchrisqueen/rulesets --jq '.[] \| [.name, .enforcement] \| @tsv'` and `gh api repos/gitchrisqueen/gitchrisqueen/branches/main/protection` | no ruleset or protection that covers the `output` or `metrics-data` branch (a ruleset that targets all branches would). Requiring pull requests on `main` is fine (a 404 from the second command means no classic protection) |
| The rollback tag exists | `git ls-remote --tags origin profile-v1-pre` | one line whose SHA starts with `0eb9533` |

Create the labels (the report job also tries to create its own label, but do it once by hand so the check above passes):

```
gh label create "profile-automation:profile" --repo gitchrisqueen/gitchrisqueen --color B60205 --description "Automated profile maintenance failures"
gh label create "profile-automation:snake" --repo gitchrisqueen/gitchrisqueen --color B60205 --description "Automated profile maintenance failures"
```

Notes on the credential:

- It is the owner's own credential on the machine that pushes the branch, the tag and `output`. There is no fork, so no first-time-contributor approval step applies. If a fork were ever used, the owner approves the first run.
- `git push --dry-run origin HEAD:refs/heads/scope-check` from a branch that changes a workflow file shows that the remote is reachable, but it does not test the `workflow` scope. The real proof is the first push of the branch that adds the workflow files: without the scope, GitHub refuses it with a message that names the workflow files.
- The `gh` commands in this page need these permissions on the credential that runs them, as GitHub documents them for the API calls behind them: `gh secret list --repo gitchrisqueen/gitchrisqueen` needs the Secrets read permission for a fine-grained token, or the `repo` scope for a classic token, plus collaborator access to the repository; `gh secret set METRICS_PAT --repo gitchrisqueen/gitchrisqueen` needs the same with Secrets write; `gh workflow run --repo gitchrisqueen/gitchrisqueen`, `gh workflow enable --repo gitchrisqueen/gitchrisqueen`, `gh workflow disable --repo gitchrisqueen/gitchrisqueen`, `gh run rerun --repo gitchrisqueen/gitchrisqueen` and `gh run cancel --repo gitchrisqueen/gitchrisqueen` need Actions write.
- The weekly check under Monitoring uses a separate read-only token (set through `GH_TOKEN` for that block only), never this one.

Note: `profile.yml` never writes to `main`, `snake.yml` writes only to `output`, and `metrics.yml` writes only to `metrics-data`, so a ruleset that requires pull requests on `main` is fine. Do not add a ruleset to `output` or `metrics-data` that requires pull requests or status checks: the snake publish job and the metrics store job push straight to those branches, and a rule on all branches (not only the default branch) would make the weekly metrics push fail, and `metrics.yml` opens no issue when a run fails. A ruleset that blocks force-pushes and branch deletion is fine and recommended. Separately, in the repository's Actions settings it is sensible to restrict actions to the selected list, require full-SHA pinning, and require approval for outside collaborators. Update the selected list only when a change adds an action from outside GitHub (see Dependabot below); a bump of an `actions/*` pin needs no change to it.

## Colour pairs and ratios

Every colour pair is declared in `assets/colors.json`: the text and background of the header and footer, the three badges in each state, and the contribution-calendar cells against their own opaque background. That file owns the values, so they are not copied here. To see the ratios:

```
python scripts/check_contrast.py assets/colors.json
```

The script fails below 4.5:1 for text pairs and below 3:1 for graphics pairs. The empty-day level of the calendar is exempt from the 3:1 rule because it carries no information. CI runs the same command on every push.

The calendar colours live only in `assets/colors.json`; `scripts/make_growing_snake.py` reads them from there. If you change a colour, edit that file, then run `python scripts/check_contrast.py assets/colors.json`.

The card, tool-logo and graph and terminal graphics (`assets/card-*.svg`, `assets/skills-*.svg`, `assets/graph-*.svg`, `docs/graph/index.html`, `assets/terminal-*.svg`) are built by `python scripts/build_assets.py` from the text inside that script and `data/icons.json` (logo paths from simple-icons, CC0). Edit the script, rebuild, commit the SVGs; CI fails with `out of date` if a committed SVG differs from the build. The tools panels are one small image per tool so each can carry its own link. Each tile is drawn at five widths (the 80 px base and the four `SK_TIERS` widths) and the README block picks one with `<picture><source media=...>` from the screen width, because GitHub allows no CSS: where the README column is 640 px or wider a panel is one row of eight, below that it is four rows of two. The README block is generated (`python scripts/build_assets.py --tools-block`), and `tests/test_skill_tiles.py` models the column width measured on the live profile page to check the wrapping at every screen width, so re-measure it there before you change a tier. the tool, its label and its link are one entry in `SKILL_PANELS` in the script, and the `## Tools` block in `README.md` repeats the link, so change both (`tests/test_skill_tiles.py` fails if they disagree). To add a logo, copy its path from the simple-icons package into `data/icons.json`.

The animated headshot under the header (`assets/profile-loop.webp`, with `assets/profile-loop-still.webp` for viewers who set reduce motion) is made by hand outside this repository. No script here builds it, and CI does not lint it or check its size, so `python scripts/build_assets.py --check` ignores it. To change it, commit a new file of the same name and keep it under 1 MB. To remove it, delete the centred `<picture>` block under the header in `README.md` and the two files, or revert the pull request that added them. No workflow or generated block depends on them.

## First-run checklist

### Before the pull request is merged

0. Switch on GitHub Pages (Settings, Pages, source `main`, folder `/docs`) once the pull request is merged, then fetch `https://gitchrisqueen.github.io/gitchrisqueen/graph/` and expect `200` and the title `What Christopher Queen works with`. Until then the graph image in the README links to a 404.
1. Confirm the rollback tag: `git rev-parse profile-v1-pre` prints a SHA that starts with `0eb9533`, and `git ls-remote --tags origin profile-v1-pre` shows the same SHA.
2. Wait for the `ci` check on the draft pull request to go green. In its run, open the `ci-dry-run` artifact and read `README.diff`: it is what the generator would change today. Open the four files in the `snake-artifacts` artifact in a browser once: the two `snake-static-*` files are the still-image twins and should show the full calendar with the snake at its start.
3. Seed the `output` branch so that no image is broken at merge time. The steps work in a scratch clone and keep the seed files outside it. Start in an empty working folder, not inside any clone. The first command writes `seed/` there, the clone is made beside it, and the last line, `cd ..`, returns you to the working folder:

```
gh auth setup-git
run_id=$(gh run list --repo gitchrisqueen/gitchrisqueen --workflow ci.yml --branch feat/profile-overhaul --status success --limit 1 --json databaseId --jq '.[0].databaseId')
gh run download "${run_id}" --repo gitchrisqueen/gitchrisqueen -n snake-artifacts -D seed/
git clone https://github.com/gitchrisqueen/gitchrisqueen.git profile-seed
cd profile-seed
git checkout feat/profile-overhaul
python scripts/lint_svg.py --profile chart --require-opaque-background --min-bytes 5000 --max-bytes 1500000 --expect rect=100 ../seed/*.svg
wc -c ../seed/*.svg
sha256sum ../seed/*.svg
git checkout --orphan output
git rm -rf .
cp ../seed/*.svg .
git add *.svg
git commit -m "chore: seed snake assets"
git push origin HEAD:refs/heads/output
cd ..
```

   Record the `sha256sum` output in the pull request body.

4. Check that every raw URL answers:

```
for f in snake.svg snake-dark.svg snake-static-light.svg snake-static-dark.svg; do
  echo "== ${f}"
  curl -sI "https://raw.githubusercontent.com/gitchrisqueen/gitchrisqueen/output/${f}" | grep -iE '^(HTTP|content-type|content-length)'
done
```

   Expect `200` and an image content type for each of the four. Write down what you actually see. Do not merge if any file is not `200`.

### After the pull request is merged

Every drill below dispatches a run, and dispatching returns before the run exists. So each one waits, finds the run it started, watches it to the end, and only then checks results. Read results only after the watch has returned. Before reading any result, confirm that the run you watched is the one you started: its `event` must be `workflow_dispatch`, and its `createdAt` must not be earlier than the time you noted before dispatching (allow a few seconds of difference between your clock and GitHub's). The merge itself also starts runs on `main`, so the newest run is not always yours; the `--event workflow_dispatch` filter in each command leaves those out. If the event or the time is wrong, the dispatch did not register yet: wait 15 seconds and run the lookup again.

5. `profile.yml` and `snake.yml` also fire once on the merge push, if the merge changed `scripts/**`, `data/**` or their own workflow file. `metrics.yml` does not: it has only a schedule and manual dispatch, and its first run is the one in "Verify after merge" under "Weekly traffic snapshot". Start one run each of `profile.yml` and `snake.yml` by hand as well, so the result does not depend on that trigger:

```
started=$(date -u +%Y-%m-%dT%H:%M:%SZ)
gh workflow run profile.yml --ref main --repo gitchrisqueen/gitchrisqueen
sleep 15; id=$(gh run list --repo gitchrisqueen/gitchrisqueen --workflow profile.yml --event workflow_dispatch --limit 1 --json databaseId --jq '.[0].databaseId'); gh run watch "${id}" --repo gitchrisqueen/gitchrisqueen --exit-status || true
gh run view "${id}" --repo gitchrisqueen/gitchrisqueen --json event,createdAt,status,conclusion --jq '[.event, .createdAt, .status, .conclusion] | @tsv'; echo "dispatched after ${started}"
gh workflow run snake.yml --ref main --repo gitchrisqueen/gitchrisqueen
sleep 15; id=$(gh run list --repo gitchrisqueen/gitchrisqueen --workflow snake.yml --event workflow_dispatch --limit 1 --json databaseId --jq '.[0].databaseId'); gh run watch "${id}" --repo gitchrisqueen/gitchrisqueen --exit-status || true
gh run view "${id}" --repo gitchrisqueen/gitchrisqueen --json event,createdAt,status,conclusion --jq '[.event, .createdAt, .status, .conclusion] | @tsv'
gh run list --repo gitchrisqueen/gitchrisqueen --limit 6 --json workflowName,event,status,conclusion,databaseId
```

   Expect each line printed after a watch to show `workflow_dispatch`, a time after the one printed, `completed` and `success`. A new commit appears on `output` (`gh api repos/gitchrisqueen/gitchrisqueen/commits/output --jq .commit.message` prints `chore: refresh snake assets`), the four raw URLs from step 4 still answer `200`, and the profile page renders the images. If the snake files did not change since the seed, the run is green and adds no commit; the publish log then says so.

6. Fault-injection drill for the text workflow. Dispatch, wait, watch, then check:

```
started=$(date -u +%Y-%m-%dT%H:%M:%SZ)
gh workflow run profile.yml --ref main -f inject_fault=bad-allowlist --repo gitchrisqueen/gitchrisqueen
sleep 15; id=$(gh run list --repo gitchrisqueen/gitchrisqueen --workflow profile.yml --event workflow_dispatch --limit 1 --json databaseId --jq '.[0].databaseId'); gh run watch "${id}" --repo gitchrisqueen/gitchrisqueen --exit-status || true
gh run view "${id}" --repo gitchrisqueen/gitchrisqueen --json event,createdAt,status,conclusion --jq '[.event, .createdAt, .status, .conclusion] | @tsv'; echo "dispatched after ${started}"
gh run view "${id}" --repo gitchrisqueen/gitchrisqueen --json jobs --jq '.jobs[] | [.name, .conclusion] | @tsv'
gh issue list --repo gitchrisqueen/gitchrisqueen --label "profile-automation:profile" --state open --json number,title
```

   Expect: the run ends `failure`; `generate-text` is `failure`, `drift` is `failure` (its last step fails on purpose), `report` is `success`, `close` is `skipped`; exactly one open issue. Nothing was written to `main`.

   Run the same block again. Expect the same single issue, with a new "Last update" line and no second issue.

   Cross-check that the labels are independent. With the profile issue still open, dispatch a clean snake run, wait for it to finish, and only then confirm the profile issue is still open:

```
started=$(date -u +%Y-%m-%dT%H:%M:%SZ)
gh workflow run snake.yml --ref main -f inject_fault=none --repo gitchrisqueen/gitchrisqueen
sleep 15; id=$(gh run list --repo gitchrisqueen/gitchrisqueen --workflow snake.yml --event workflow_dispatch --limit 1 --json databaseId --jq '.[0].databaseId'); gh run watch "${id}" --repo gitchrisqueen/gitchrisqueen --exit-status || true
gh run view "${id}" --repo gitchrisqueen/gitchrisqueen --json event,createdAt,status,conclusion --jq '[.event, .createdAt, .status, .conclusion] | @tsv'; echo "dispatched after ${started}"
gh issue list --repo gitchrisqueen/gitchrisqueen --label "profile-automation:profile" --state open --json number,title
```

   Expect a green snake run and the profile issue still listed. Then dispatch a clean text run and confirm the run is green and the issue is closed:

```
started=$(date -u +%Y-%m-%dT%H:%M:%SZ)
gh workflow run profile.yml --ref main -f inject_fault=none --repo gitchrisqueen/gitchrisqueen
sleep 15; id=$(gh run list --repo gitchrisqueen/gitchrisqueen --workflow profile.yml --event workflow_dispatch --limit 1 --json databaseId --jq '.[0].databaseId'); gh run watch "${id}" --repo gitchrisqueen/gitchrisqueen --exit-status || true
gh run view "${id}" --repo gitchrisqueen/gitchrisqueen --json event,createdAt,status,conclusion --jq '[.event, .createdAt, .status, .conclusion] | @tsv'; echo "dispatched after ${started}"
gh issue list --repo gitchrisqueen/gitchrisqueen --label "profile-automation:profile" --state open --json number,title
```

   Expect `success` and an empty list.

7. Fault-injection drill for the snake workflow. Record the branch tip first, before dispatching, then inject, wait, watch, and compare:

```
before=$(git ls-remote https://github.com/gitchrisqueen/gitchrisqueen.git refs/heads/output | cut -f1)
started=$(date -u +%Y-%m-%dT%H:%M:%SZ)
gh workflow run snake.yml --ref main -f inject_fault=bad-svg --repo gitchrisqueen/gitchrisqueen
sleep 15; id=$(gh run list --repo gitchrisqueen/gitchrisqueen --workflow snake.yml --event workflow_dispatch --limit 1 --json databaseId --jq '.[0].databaseId'); gh run watch "${id}" --repo gitchrisqueen/gitchrisqueen --exit-status || true
gh run view "${id}" --repo gitchrisqueen/gitchrisqueen --json event,createdAt,status,conclusion --jq '[.event, .createdAt, .status, .conclusion] | @tsv'; echo "dispatched after ${started}"
gh issue list --repo gitchrisqueen/gitchrisqueen --label "profile-automation:snake" --state open --json number,title
after=$(git ls-remote https://github.com/gitchrisqueen/gitchrisqueen.git refs/heads/output | cut -f1)
test "${before}" = "${after}" && echo "output unchanged"
```

   Expect: a red run that stops at the lint step, one open snake issue, and `output unchanged`. Then run the same dispatch, wait and watch with `inject_fault=none` in place of `bad-svg`, and expect a green run and, once it has finished, a closed issue.

8. Rehearse a purge of the image cache on one snake URL. GitHub serves images in a profile through a cache, and a bad image can outlive a fix until the cache is told to refetch. Read the cache URLs from the rendered page, then purge one:

```
curl -s https://github.com/gitchrisqueen | grep -oE 'https://camo\.githubusercontent\.com/[0-9a-f]+/[0-9a-f]+' | sort -u
curl -sS -X PURGE "<one of the URLs printed above>"
```

   Write down the reply. If the purge is refused, note that too; the cache then refreshes on its own schedule.

9. Check that the workflows are active: `gh api repos/gitchrisqueen/gitchrisqueen/actions/workflows --jq '.workflows[] | [.name, .state] | @tsv'`. Expect `active` for each.

10. Whether a push made by the workflow's own token counts as repository activity for the 60-day rule below is not verified. Do not rely on it.

### If the first run after the merge is red

Roll back in the order given under Rollback, in the same sitting. Do not leave a red first run in place.

## Monitoring and the 60-day rule

Nothing in this repository watches the workflows: it has no scheduled monitor and raises no alert for a workflow that stops running. The only automatic signal it produces is the failure issue of `profile.yml` and `snake.yml`, which is opened when a run starts and then fails, and which reaches you only if you watch Issues for this repository (see the prerequisites). `metrics.yml` has no report job, so this repository raises no alert and opens no issue for it; it is covered by the "Health and recovery" check under "Weekly traffic snapshot". GitHub's own Actions notification for a failed run may reach the account that created or last edited the schedule if that account has it enabled; this is not verified for this account, so do not rely on it. A workflow that never starts opens no issue either: that covers `startup_failure`, a disabled workflow and a schedule that has stopped. So the weekly check below is a manual task owned by the repository owner. Put a recurring reminder of your own choosing in whatever calendar you already read, and do the check from it.

GitHub disables scheduled workflows in a public repository after 60 days without repository activity. The state then shows as `disabled_inactivity`. Whether a push by the workflow's own token counts as activity is not verified, so the weekly check looks for it. A problem can go unnoticed for up to 7 days by design.

The weekly check is read-only and runs on the owner's own machine. Use a separate read-only credential, never the push credential: a fine-grained personal access token limited to this one repository with Actions: read, Contents: read, Issues: read and Metadata: read, and no write permission. Keep it in an environment variable on that machine (for example in the shell profile or the system keychain), never in this repository. The block sets it once and then proves it cannot write:

```
export GH_TOKEN="${PROFILE_CHECK_TOKEN}"   # the read-only token, kept outside this repository
gh api repos/gitchrisqueen/gitchrisqueen --jq .permissions.push   # must print false; empty output also means stop
gh run list --repo gitchrisqueen/gitchrisqueen --workflow profile.yml --status success --limit 1 --json createdAt --jq '.[0].createdAt'
gh run list --repo gitchrisqueen/gitchrisqueen --workflow snake.yml --status success --limit 1 --json createdAt --jq '.[0].createdAt'
gh api repos/gitchrisqueen/gitchrisqueen/actions/workflows --jq '.workflows[] | [.name, .state] | @tsv'
gh api repos/gitchrisqueen/gitchrisqueen/commits/output --jq .commit.committer.date
gh issue list --repo gitchrisqueen/gitchrisqueen --state open --label "profile-automation:profile"
gh issue list --repo gitchrisqueen/gitchrisqueen --state open --label "profile-automation:snake"
date -u +%Y-%m-%dT%H:%M:%SZ
unset GH_TOKEN
```

If the first command prints `true` or nothing, stop: that token can write or is not in use, so check that `PROFILE_CHECK_TOKEN` is set (an unset variable makes `gh` fall back to the stored push credential) and replace the token before continuing. A fine-grained token expires, so note its expiry date in your reminder; an authentication error in this block usually means it lapsed. An open failure issue means a run failed and nobody has seen a clean run since, even if the Watch settings hid the notification.

Compare each time with the date printed on the last line. Act when:

- the last success of either workflow is older than 3 days (the schedules run daily);
- any workflow state is not `active`;
- the newest commit on `output` is older than 3 days and the last snake success is also old or missing. The publish job commits only when a snake file changed, so a quiet stretch with no new contributions can leave `output` untouched while everything is healthy.

To re-enable after a disable (this needs the owner's write credential, not the read-only token):

```
gh workflow enable profile.yml --repo gitchrisqueen/gitchrisqueen
gh workflow enable snake.yml --repo gitchrisqueen/gitchrisqueen
gh workflow run profile.yml --repo gitchrisqueen/gitchrisqueen --ref main
gh workflow run snake.yml --repo gitchrisqueen/gitchrisqueen --ref main
```

## Detection table

List recent runs with `gh run list --repo gitchrisqueen/gitchrisqueen --workflow profile.yml --limit 10 --json databaseId,event,conclusion,createdAt` (use `snake.yml` for the other one).

| What you see | What it means | Issue raised? | What to do |
| --- | --- | --- | --- |
| Run `failure`, `generate-text` or `generate-snake` red | the API, a block, or a check failed; nothing was published for the failed part | yes, one per workflow, updated on repeat (it notifies you only if you watch Issues) | open the run link in the issue; fix, then run the workflow by hand |
| Run `failure`, `drift` red | the guard refused the artifact, or the merged list on `main` is behind GitHub | yes | read the guard message (rule names and line numbers only); a diff outside the markers is an incident, see below; for plain drift, land the generated README through a pull request |
| `startup_failure` | the workflow file is invalid, or Actions settings block a pinned action (for example a newly added third-party action that the selected-actions list does not yet name) | no: no job started, so the report job cannot run; only the weekly manual check or a look at the Actions tab finds it | `gh run view <run-id> --repo gitchrisqueen/gitchrisqueen` and read the annotation; compare `selected-actions` with the actions the workflows use |
| `cancelled` | someone cancelled the run, or a newer `ci` run replaced it (the writer workflows never cancel each other) | no | confirm it was intended; run the workflow again if not |
| A run that timed out (a job passed its `timeout-minutes`; the run may show `timed_out` or `cancelled`, so read the annotation) | a job hung | not reliably | run again; if it repeats, investigate the step that hung |
| Workflow state not `active` | disabled by inactivity or by hand | no: nothing runs, so no job can open an issue; only the weekly manual check finds it | re-enable with the commands above |
| Newest `output` commit older than 3 days while the last snake run is green | either a quiet stretch (the publish job commits only when a file changed) or the publish job is not reaching the push | no | read the latest `publish` job log; "nothing to commit" is normal on a quiet stretch |
| Issues disabled in the repository settings | report and close do nothing | no | enable Issues, see the prerequisites |
| Not watching Issues | the issue is opened but nobody is told | yes, but silent | set the Watch level, see the prerequisites |
| `metrics` run with `snapshot` green and `store` red | the snapshot exists only in a one-day artifact and was not stored; this repository raises no alert and opens no issue for `metrics.yml` (GitHub's own Actions notification may reach the account that created or last edited the schedule if it has that enabled; not verified for this account) | no | see "Health and recovery" under "Weekly traffic snapshot": re-run the failed job within 24 hours |
| Dependabot pull request | a pin has a newer version | n/a | see Dependabot below |

## Rollback, in this order

1. Stop the writers so nothing races the repair. Disabling a workflow does not stop a run that has already started, so cancel those too:

```
gh workflow disable profile.yml --repo gitchrisqueen/gitchrisqueen
gh workflow disable snake.yml --repo gitchrisqueen/gitchrisqueen
gh run list --repo gitchrisqueen/gitchrisqueen --status in_progress --json databaseId,workflowName
gh run cancel <run-id> --repo gitchrisqueen/gitchrisqueen
```

   Run the cancel command once for each in-progress run listed, then run the list command again and expect an empty result.

2. Restore the README by a normal commit that puts the old content back. History is kept and nothing is force-pushed:

```
git fetch origin --tags
git checkout -b rollback/readme origin/main
git checkout profile-v1-pre -- README.md
git commit -m "revert: restore the previous profile README"
git push origin HEAD:refs/heads/main
```

   If a rule requires a pull request for `main`, push the branch and open one instead.

3. Fix the `output` branch by reverting the bad commit, so history stays intact:

```
git fetch origin output
git checkout -b fix/output origin/output
git log --oneline -5
git revert --no-edit <sha>
git push origin HEAD:refs/heads/output
```

   You can instead put known-good SVGs in a new commit on top. Delete `output` only if neither works, and only after steps 1 and 2. The image URLs never change, so the README needs no edit after `output` is fixed. Purge the image cache afterwards (checklist step 8).

4. When the cause is fixed, re-enable the workflows and run each once by hand.

## Incident runbook

An incident is any of: a change on `main` outside the generated blocks, text in a generated block that does not look like a plain row, an image that is not the expected snake, or a job log that shows an unexpected download or command.

1. Contain: disable both workflows and cancel their in-progress runs (Rollback step 1).
2. Assess: `git log -p -5 -- README.md` for text, `git log --stat -5 origin/output` for images, and the failing run's log. The guard output names the rule and line number, never the content.
3. Repair: Rollback steps 2 and 3, then purge the image cache.
4. Check the pins: `grep -rn "uses:" .github/workflows` must show only 40-character SHAs. If the snake generator is suspect, leave `snake.yml` disabled and drop the snake block from the README; the rest of the page does not depend on it.
5. Find the cause, fix it with a test, and re-enable.
6. Write what happened in the open issue before closing it.

Secrets: the repository has one secret, `METRICS_PAT`, which only two steps of the `snapshot` job in `metrics.yml` read. Every other job uses only the short-lived token GitHub issues to each run. To rotate `METRICS_PAT`, follow "The token `METRICS_PAT`" under "Weekly traffic snapshot"; if it is suspected of exposure, revoke the token in GitHub settings first, then replace the secret. If the owner's own login credential is ever suspected of exposure, revoke it in GitHub settings and sign in again with `gh auth login`. Owner: the repository owner. Target: the same day.

## Dependabot

`.github/dependabot.yml` opens weekly pull requests for the action pins and for `requirements-ci.txt`. Dependabot pull requests never merge on their own: there is no auto-merge, and `.github/CODEOWNERS` requests the owner's review. Before merging a bump, read the upstream change between the old and new commit. Every action the workflows use is under `actions/*`, which the selected-actions setting allows through `github_owned_allowed` (read live on 2026-12-04: `true`, with `patterns_allowed` `[]`), so a bump of an `actions/*` pin needs no change to that list. `sha_pinning_required` is `true`, so a bump must stay pinned by full commit SHA. If a change ever adds an action from outside GitHub, add a pattern for it in the repository's Actions settings first, then run `gh api repos/gitchrisqueen/gitchrisqueen/actions/permissions/selected-actions` to confirm it is listed. Otherwise the next run ends in `startup_failure`.

## Changing what the workflows do

- Edit `.github/workflows/*.yml` through a pull request. `ci` runs `actionlint` and the structural tests in `tests/test_workflows.py`, which fail if a rule above is loosened: unpinned action, a new trigger, an expression inside a shell step, a missing timeout, a write job without the `main` gate.
- A change to `scripts/**`, `data/**` or its own workflow file that lands on `main` triggers `profile.yml` and `snake.yml` once each. `metrics.yml` has only a schedule and manual dispatch, so a merge does not start it.
- The generator can only link to repositories listed in `data/allowlist.json`. A new merge into an unlisted repository is ignored until a person adds it there.

## Remove a row from the merged block

Taking a pull request out of the merged block (an `excluded_prs` entry in `data/allowlist.json`, or a repository dropped from `merged_upstream`) makes the block shorter. That is blocked in two places on purpose, so a partial or broken answer from the API can never quietly delete rows:

- the generator ends the block with `shrunken result` and keeps the old content, and
- the guard fails with `fewer rows than the base`.

Both fail closed, so the daily run goes red and opens an issue until the README and the allowlist agree again. The one safe way through is a single reviewed commit that changes `data/allowlist.json` and the README block together. Both scripts have an explicit flag for this, `--allow-shrink`. It switches off only the fewer-rows check: an empty block, a bad row, a link off `github.com`, a repository outside the allowlist and any change outside the markers still fail. The scheduled workflows never pass the flag, and `tests/test_workflows.py` fails if the word appears in a workflow file.

1. In a clone of `main`, start a branch for the change. Edit `data/allowlist.json`: add `owner/repo#N` to `excluded_prs`, or remove the repository from `merged_upstream`.
2. Regenerate the README locally with the flag. The token is only used for read requests, and `--allow-non-ghs` is needed because a personal token does not start with `ghs_`:

```
GITHUB_TOKEN="$(gh auth token)" python scripts/update_profile.py --readme README.md --allow-shrink --allow-non-ghs
```

   Expect the line `shrink allowed by --allow-shrink` and `result: ok`. Run `git diff README.md` and confirm that only the rows you meant to remove are gone.

3. Run the guard on the same change, with the flag, against the README as it is on `main`:

```
git show origin/main:README.md > "${TMPDIR:-/tmp}/README.base.md"
python scripts/guard_publish.py --base "${TMPDIR:-/tmp}/README.base.md" --new README.md --allowlist data/allowlist.json --allow-shrink
```

   Expect `guard: ok`.

4. Commit `data/allowlist.json` and `README.md` together and open a pull request. `ci` runs the generator without the flag, against the README in the pull request, which already has the row removed, so it passes. After the merge the next scheduled run starts from the shorter block and also passes.

If only one of the two files is changed, the next run fails closed and opens an issue. That is the check working: put the two files back in step.

## Links in the README

The Connect list in the README points to the owner's own for-agents page. The page is owned and edited by the owner. Review its text each time it changes: it should state facts and links only, and must not contain instructions addressed to a model.

## The interactive graph page

`docs/graph/index.html` is built by `scripts/build_assets.py` from `data/graph.json` (one script, no libraries, no network). It is meant to be served by GitHub Pages: Settings, Pages, source `main`, folder `/docs`. The README graph image links to `https://gitchrisqueen.github.io/gitchrisqueen/graph/`, so that link returns 404 until Pages is switched on. To change the graph, edit `data/graph.json`, run `python scripts/build_assets.py`, and commit the regenerated SVGs and page.

### Counting visits to the graph page (off by default)

The graph page can count page views with PostHog. It is off: `data/analytics.json` ships with an empty `posthog_key`, and while the key is empty the page has no external script, no network call and no mention of PostHog. To turn it on:

1. In PostHog, copy the project key (it starts with `phc_`). It is a public project key, not a secret: it ships in the page's source by design. A personal API key (it starts with `phx_`) must never go in this file; the build refuses one.
2. Put the key in `data/analytics.json` as `posthog_key`. Leave the two host fields as they are for PostHog US Cloud; for EU Cloud use `https://eu.i.posthog.com` and `https://eu-assets.i.posthog.com`. Only those four PostHog Cloud addresses are accepted.
3. Run `python scripts/build_assets.py`. A malformed key makes the build fail with a message.
4. Commit `data/analytics.json` and `docs/graph/index.html`, open a pull request, and merge it. CI runs `python scripts/build_assets.py --check`, so the page and the settings file cannot drift apart.
5. In PostHog, open Project settings, General, "IP data capture configuration", and set it to discard IP data. The page cannot do this itself: the `ip` option of the browser library is documented as having no effect, so the server setting is what stops IP storage.

What the page then does: it loads `/static/array.js` from the PostHog assets host, sends one page view per visit, and sends one `graph_interact` event (with an `action` of `drag` or `text_list`) the first time a visitor drags a node or opens the text list. The settings are `persistence: 'memory'` (no cookie or browser storage), `autocapture: false`, `disable_session_recording: true`, `disable_surveys: true`, `respect_dnt: true`, `person_profiles: 'never'` and `capture_pageleave: false`. The footer shows "Anonymous page-view counts, no cookies." Do-Not-Track is honoured only by browsers that still send it. The loader file has no version in its address, so it cannot be pinned or given an integrity hash; it is always the current PostHog release.

To turn it off again, set `posthog_key` back to an empty string, run the build, commit and merge.

### Campaign tags on README links

Links in `README.md` that point at the owner's own sites (`christopherqueenconsulting.com` and its subdomains, `chrisqueen.com`, and the graph page) carry `utm_source=github&utm_medium=profile&utm_campaign=readme`, so visits show up in the owner's analytics. Two links keep older, more specific tags (`utm_campaign=resume` and `utm_campaign=cpcc-task-automation`). Links to other sites, repositories, badges and images are never tagged. A test checks both rules.

### Campaign tag scheme for every outbound link

The README tags above are one case of a wider scheme used on every link the owner sends out, so a visit can be traced to the place the link was posted.

- `utm_source`: where the link lives. One of `linkedin`, `github`, `email`, `onepager`, `resume`.
- `utm_medium`: the kind of placement. One of `post`, `readme`, `touch2`, `profile`, `signature`.
- `utm_campaign`: a short slug for the page or purpose, such as `readme` or `cpcc-task-automation`.

Example: `https://example.com/work/some-case-study/?utm_source=linkedin&utm_medium=post&utm_campaign=some-case-study`

### Events on the owner's site

When site analytics are on, PostHog receives these events: `$pageview`, `work_evidence_click`, `demo_play`, `resume_download` and `cta_click`. The PostHog project key for the site comes from the repository secret `POSTHOG_SITE_KEY`, which is not set yet. This is separate from the graph page above, which reads its key from `data/analytics.json` and sends only a page view and `graph_interact`.

### Weekly traffic snapshot

`.github/workflows/metrics.yml` runs `scripts/metrics_snapshot.py` every Monday at 07:17 UTC and on manual dispatch. The script writes one file per run, named `github-YYYY-MM-DD.json` (the run date in UTC), into the `metrics` folder under `data`, with views, clones, referrers and popular paths exactly as the GitHub traffic API reports them. The API keeps only 14 days, so the weekly file is the only long-term record. Both jobs run only on `main`; a dispatch on any other ref skips them.

#### Where the snapshots live

They will be stored on the branch `metrics-data`, not on `main`. The branch does not exist until the first `metrics` run on `main` creates it (see "Verify after merge"). Until then the web URL and the raw URL below return 404, and `git fetch origin metrics-data` fails. The ruleset on `main` requires a pull request and required status checks, so the workflow cannot push there (the earlier version that tried failed with GH013 for both reasons), and a weekly pull request for a data file would only add noise. `metrics-data` is not covered by that ruleset. It is created as an orphan branch that holds only the `metrics` folder under `data` and a short `README.md`, so `main` never has that folder.

- Web (404 until the branch exists): https://github.com/gitchrisqueen/gitchrisqueen/tree/metrics-data/data/metrics
- Raw file (404 until the branch exists): `https://raw.githubusercontent.com/gitchrisqueen/gitchrisqueen/metrics-data/data/metrics/github-YYYY-MM-DD.json`
- Read one file: `git fetch origin metrics-data && git show origin/metrics-data:data/metrics/github-YYYY-MM-DD.json`
- List them: `git fetch origin metrics-data && git ls-tree --name-only origin/metrics-data:data/metrics`

#### How the two jobs work

- `snapshot` has `contents: read`. It is the only job that holds `METRICS_PAT`, and only in two steps (the check that the secret is set, and the step that runs the script). It checks that the script left exactly one `github-YYYY-MM-DD.json` file in the `metrics` folder under `data`, and uploads that one file as the artifact `metrics-snapshot` (kept 1 day).
- `store` has `contents: write` and no `METRICS_PAT`. It checks out `main`, downloads the artifact, checks that it holds exactly one regular file with the expected name, and commits it to `metrics-data` in that checkout (a throwaway runner). It pushes `<sha>:refs/heads/metrics-data`, with up to five attempts, rebasing between them. It retries only when git reports a lost race (another run moved the branch); a rule block, a permission error or an auth failure stops it at once. Before each push it checks that the commit adds or changes only the branch `README.md` or that one dated file, and never deletes. It never pushes to `main` and never forces a push. If the same file with the same content is already stored, it pushes nothing.
- The workflow uses the concurrency group `metrics-main` with `cancel-in-progress: false`, so a newer run waits instead of cancelling a run that is writing.
- If the branch does not exist yet, the first run creates it. A same-day re-run replaces that day's file with the new content as a new commit; git history keeps the earlier version.
- Two error messages end with "see docs/MAINTENANCE.md": a push that failed for a reason other than a lost race, and a failed rebase onto an existing `metrics-data`. This section, "Weekly traffic snapshot", is the one they mean, in particular "Health and recovery" and "Rollback of the snapshot design" below. Two do not carry that pointer: the failed rebase after this run created the branch as an orphan says to re-run the workflow (`metrics-data` was created concurrently), and "could not push after 5 attempts" says nothing more. For those, read the `store` job log and see "Health and recovery".

#### The token `METRICS_PAT`

The repository secret `METRICS_PAT` was created on 2026-12-04 (the repository's secrets API lists it with its name and its `created_at` and `updated_at` times only: both 2026-12-04T18:49:10Z). The owner reports that it is a fine-grained personal access token limited to this repository, with a one-year expiry. This is not verifiable from the repository: nothing readable in the repository or through its API shows a secret's token type, permission or expiry. Per GitHub's REST documentation, the traffic endpoints need Administration read permission on the repository, so the token must carry at least that. What the manual run on 2026-12-04 of the earlier single-job workflow shows (https://github.com/gitchrisqueen/gitchrisqueen/actions/runs/47401812046): the snapshot call succeeded with the token, then the push to `main` was rejected by the ruleset on `main` (GH013), so that run is red. Its page annotations read "could not push after 5 attempts" and "Process completed with exit code 1"; the GH013 rejection itself is in the job log, which GitHub shows only to signed-in users. It is not proof that the current design works; a green run after the merge (see "Verify after merge") is. Without the secret the `snapshot` job fails at its first step with a message that names it.

This repository does not record the token's expiry, so read the real date in GitHub's token settings. GitHub never shows a token value again, so the owner regenerates it (or creates a new one with the same permission on the same repository) under GitHub Settings, Developer settings, Personal access tokens, Fine-grained tokens, then stores the new value as the repository secret `METRICS_PAT`: Settings, Secrets and variables, Actions, Repository secrets on this repository, or `gh secret set METRICS_PAT --repo gitchrisqueen/gitchrisqueen` (it prompts for the value, so the value is not in the command or the shell history). A lapsed token would show as a red `snapshot` job with an API error.

#### Verify after merge

The new `store` job has run only against a local stand-in for origin until it runs on GitHub. After the pull request is merged:

1. The secret is present: `gh secret list --repo gitchrisqueen/gitchrisqueen` lists `METRICS_PAT` (needs the Secrets read permission for a fine-grained token, or the `repo` scope for a classic token, plus collaborator access).
2. Note main's SHA first (`git ls-remote origin refs/heads/main`) and the time (`date -u +%Y-%m-%dT%H:%M:%SZ`). Then run the workflow: `gh workflow run metrics.yml --ref main --repo gitchrisqueen/gitchrisqueen`. Dispatch is asynchronous, so wait a few seconds, then find the run: `gh run list --repo gitchrisqueen/gitchrisqueen --workflow metrics.yml --event workflow_dispatch --limit 1 --json databaseId,status,conclusion,headSha,createdAt`. If `headSha` is not main's SHA, or `createdAt` is before your dispatch, the dispatch has not registered yet: wait 10 seconds and list again. Wait for it with `gh run watch <run-id> --exit-status --repo gitchrisqueen/gitchrisqueen`, which exits 0 only when the run succeeds. The `store` job log must say it created the orphan branch ("creating it as an orphan branch") or "Pushed on attempt N" (read it with `gh run view <run-id> --log --repo gitchrisqueen/gitchrisqueen`).
3. `git ls-remote --heads origin refs/heads/metrics-data` returns a SHA. Empty output means the branch is absent and the `store` job did not push; read its log with `gh run view <run-id> --log --repo gitchrisqueen/gitchrisqueen`. With a SHA returned, `git fetch origin metrics-data && git ls-tree -r --name-only origin/metrics-data` lists `README.md` and one dated file, `github-<UTC date>.json`, in the `metrics` folder under `data`.
4. Main's SHA is unchanged: `git ls-remote origin refs/heads/main` prints the same SHA as before step 2. A changed SHA is fine when another pull request merged in between (`git fetch origin main && git log --oneline <old-sha>..origin/main` lists what arrived); the workflow itself never pushes to `main`.
5. After the first scheduled run (the next Monday at 07:17 UTC), a second dated file exists in `git fetch origin metrics-data && git ls-tree --name-only origin/metrics-data:data/metrics`. No second file appears if your verification run was itself on a Monday (UTC): the scheduled run of that Monday writes the same dated file, or already did, so look again after the following Monday's run.

The test dispatch in step 2 leaves one extra dated file for a day that is not a Monday. That is expected and harmless. If you dispatch again on the same day, the file for that day is replaced and git history keeps the earlier one.

#### Health and recovery

The owner of the repository owns this workflow. This repository raises no alert and opens no issue for it, whether a run fails or the workflow never starts. GitHub's own Actions notification may reach the account that created or last edited the schedule if that account has it enabled; this is not verified for this account. Run the checks below every Tuesday, after the Monday 07:17 UTC run. GitHub's documented rule is that scheduled workflows in a public repository are disabled after 60 days with no repository activity. It is not confirmed whether the workflow's own pushes to `metrics-data` count as activity, so check instead of assuming.

- Check the state: `gh workflow list --all --repo gitchrisqueen/gitchrisqueen` must not show `metrics` as `disabled_inactivity` (the workflows line in the monitoring block above prints the same state).
- Check recent runs: `gh run list --repo gitchrisqueen/gitchrisqueen --workflow metrics.yml --limit 5 --json databaseId,event,status,conclusion,createdAt`. A red run raises no alert from this repository.
- Check freshness: `git fetch origin metrics-data && git ls-tree --name-only origin/metrics-data:data/metrics | tail -1` names the newest file. Its date must be less than 8 days before `date -u +%Y-%m-%d`.
- If it is disabled: `gh workflow enable metrics.yml --repo gitchrisqueen/gitchrisqueen`, then `gh workflow run metrics.yml --ref main --repo gitchrisqueen/gitchrisqueen`.
- If `snapshot` is green and `store` is red: the snapshot file exists only in the artifact `metrics-snapshot`, which is kept 1 day (`retention-days: 1`), and this repository opens no issue and raises no alert for it, so only the checks above find it. Within 24 hours of the run, re-run only the failed job: `gh run rerun <run-id> --failed --repo gitchrisqueen/gitchrisqueen`. A weekly check will usually be past that 24-hour window, so the usual recovery is a fresh run: start it with `gh workflow run metrics.yml --ref main --repo gitchrisqueen/gitchrisqueen` (the artifact is gone by then). That works only while the missing days are still inside the traffic API's 14-day window; older gaps cannot be backfilled.
- If the `snapshot` job is red (the token is missing, lapsed or lacks the permission): regenerate the token as described under "The token `METRICS_PAT`", store it with `gh secret set METRICS_PAT --repo gitchrisqueen/gitchrisqueen` (needs Secrets write for a fine-grained token, or the `repo` scope for a classic token), then dispatch a fresh run with `gh workflow run metrics.yml --ref main --repo gitchrisqueen/gitchrisqueen`.
- If weeks are missing: the traffic API keeps only 14 days, so a gap older than 14 days cannot be backfilled. Run the workflow as soon as the problem is fixed.
- If the branch `metrics-data` was deleted by accident: restore it from any clone or mirror that still has the old tip, with `git push origin <sha>:refs/heads/metrics-data` where `<sha>` is that tip (or `git push origin backup-metrics-data:refs/heads/metrics-data` if you made the backup branch in the rollback steps). Deleting the branch with `git push origin --delete metrics-data` also removes your local `origin/metrics-data` ref, so a clone that ran that command no longer has the ref; use the recorded SHA or the backup branch. If nobody restores it, the next run recreates the branch with one file, and the older files are lost.

#### Optional owner follow-ups

These are repository settings changes for the owner. They are not part of this pull request, and none of them is needed for the workflow to run.

- A ruleset on `metrics-data` that blocks deletion and non-fast-forward pushes only (no pull request and no status checks required) would protect the data branch.
- An environment limited to the `main` branch, holding `METRICS_PAT`, would keep the token from any other ref. The `snapshot` job would then need a matching `environment:` line, which is a separate workflow change.
- Suggested: a reminder, set by the owner, to renew the token shortly before its expiry. If the one-year expiry the owner reports is right, that is about 2027-12-04 (one year after the secret was created on 2026-12-04). Nothing in the repository sets or records this reminder or the expiry; the token's real expiry is in GitHub's token settings.

#### Rollback of the snapshot design

In this order:

1. Record the tip and copy the data out first. `git fetch origin metrics-data`, then either write down `git rev-parse origin/metrics-data` or keep a local backup branch with `git branch backup-metrics-data origin/metrics-data` (step 3 removes the local `origin/metrics-data` ref). Then `mkdir -p <backup dir>` and `git archive origin/metrics-data | tar -x -C <backup dir>` (the whole branch: `README.md` and the `metrics` folder under `data`).
2. Stop the workflow. Prefer `gh workflow disable metrics.yml --repo gitchrisqueen/gitchrisqueen` (and cancel a run in progress: `gh run list --workflow metrics.yml --status in_progress --repo gitchrisqueen/gitchrisqueen`, then `gh run cancel <run-id> --repo gitchrisqueen/gitchrisqueen`, which needs Actions write). Reverting the pull request is the other option, but it restores the old direct push to `main`, which the ruleset on `main` rejects (GH013), so the weekly job would fail again. Revert only if that ruleset has changed to allow the push.
3. Then delete the branch: `git push origin --delete metrics-data`. This also removes your local `origin/metrics-data` ref, which is why step 1 recorded the tip. To undo it, run `git push origin <recorded-sha>:refs/heads/metrics-data` (or `git push origin backup-metrics-data:refs/heads/metrics-data`). The order matters: if you delete the branch while the new workflow is still enabled on `main`, the next run recreates it.
