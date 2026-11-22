#!/usr/bin/env bash
# Publish the browser version from origin/main to Cloudflare Pages.
#
#   make browser-release            build the release package of origin/main on CI, keep
#                                   a copy, deploy it to the preview and check it there
#   make browser-release-promote    deploy the package the preview serves to production
#                                   and check the live site
#
# Both can be run again after a failure or an interruption: a finished CI run, a kept
# package and an existing deployment of the same commit are reused. Procedure, hosts and
# rollback: docs/deploy/browser-site.md.
#
# Environment:
#   CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID   Pages write access (required)
#   FIRST_RELEASE=1          the production origin serves no release yet
#   PRODUCTION_ORIGIN        default https://app.vocal-analyzer.com
#   PREVIEW_ORIGIN           default https://browser-preview.vocal-analyzer-2by.pages.dev
#   PAGES_PROJECT            default vocal-analyzer
#   BROWSER_RELEASE_DIR      where packages are kept, one directory per commit;
#                            default ~/.local/share/vocal-analyzer/browser-releases
set -euo pipefail

PRODUCTION_ORIGIN="${PRODUCTION_ORIGIN:-https://app.vocal-analyzer.com}"
PREVIEW_ORIGIN="${PREVIEW_ORIGIN:-https://browser-preview.vocal-analyzer-2by.pages.dev}"
PREVIEW_BRANCH="browser-preview"
PRODUCTION_BRANCH="main"
PAGES_PROJECT="${PAGES_PROJECT:-vocal-analyzer}"
RELEASES="${BROWSER_RELEASE_DIR:-$HOME/.local/share/vocal-analyzer/browser-releases}"
WRANGLER="wrangler@4.136.1"
RUNTIME_WORKFLOW="browser-runtime.yml"
PAGES_WORKFLOW="browser-pages.yml"

say() { printf '\n== %s\n' "$*"; }
die() {
    printf 'browser-release: %s\n' "$*" >&2
    exit 1
}

require() {
    command -v gh > /dev/null || die "gh is not installed."
    command -v node > /dev/null || die "node is not installed."
    command -v npx > /dev/null || die "npx is not installed."
    [[ -n "${CLOUDFLARE_API_TOKEN:-}" && -n "${CLOUDFLARE_ACCOUNT_ID:-}" ]] \
        || die "CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID must be set."
}

# The newest manual run of a workflow for a commit, as "<id> <status> <conclusion>".
manual_run() {
    gh run list --workflow "$1" --event workflow_dispatch --commit "$2" --limit 1 \
        --json databaseId,status,conclusion \
        --jq '.[0] | select(.) | "\(.databaseId) \(.status) \(.conclusion)"'
}

# Print the id of a successful manual run of workflow $1 for commit $2, starting one
# with the remaining arguments when the commit has none that passed or is running.
successful_run() {
    local workflow="$1" sha="$2" run id status conclusion waited=0
    shift 2
    run="$(manual_run "$workflow" "$sha")"
    read -r id status conclusion <<< "$run" || true
    if [[ -z "$run" || ("$status" == completed && "$conclusion" != success) ]]; then
        git fetch --quiet origin main
        [[ "$(git rev-parse origin/main)" == "$sha" ]] || die "origin/main moved; run again."
        gh workflow run "$workflow" --ref main "$@" >&2
        id=""
        # A dispatched run takes a few seconds to be listed. It runs main's head, so a
        # run for another commit means main moved between the fetch and the dispatch.
        while [[ -z "$id" || "$status" == completed ]]; do
            ((waited < 120)) || die "$workflow did not start a run for $sha (did main move?); run again."
            sleep 5
            waited=$((waited + 5))
            read -r id status conclusion <<< "$(manual_run "$workflow" "$sha")" || true
        done
    fi
    if [[ "$status" != completed ]]; then
        gh run watch "$id" --exit-status --interval 30 >&2 \
            || die "$workflow run $id failed: gh run view $id --log-failed"
    fi
    printf '%s\n' "$id"
}

release_revision() { # of a package directory
    node -e 'process.stdout.write(JSON.parse(require("fs").readFileSync(process.argv[1] + "/release.json")).applicationSourceRevision)' "$1"
}

served_revision() { # of an origin; empty when it serves no release
    curl --silent --fail --max-time 30 "$1/release.json" \
        | node -e 'let s = ""; process.stdin.on("data", (d) => (s += d)).on("end", () => { try { process.stdout.write(JSON.parse(s).applicationSourceRevision ?? ""); } catch { } })' \
        || true
}

deploy() { # <package directory> <commit> <Pages branch> <origin>
    local dir="$1" sha="$2" branch="$3" origin="$4" waited=0
    CI=1 WRANGLER_SEND_METRICS=false npx --yes "$WRANGLER" pages deploy "$dir" \
        --project-name "$PAGES_PROJECT" --branch "$branch" \
        --commit-hash "$sha" --commit-message "Browser release ${sha:0:9}" --commit-dirty=true
    until [[ "$(served_revision "$origin")" == "$sha" ]]; do
        ((waited < 300)) || die "$origin does not serve $sha five minutes after the deployment."
        sleep 10
        waited=$((waited + 10))
    done
    node web/deploy/check.mjs --url "$origin"
}

package() {
    local sha runtime_run pages_run dir download live
    git fetch --quiet origin main
    sha="$(git rev-parse origin/main)"
    dir="$RELEASES/$sha"
    if [[ ! -f "$dir/release.json" ]]; then
        say "Runtime build from source for ${sha:0:9} (Browser acoustic runtime)"
        runtime_run="$(successful_run "$RUNTIME_WORKFLOW" "$sha")"
        say "Release package for ${sha:0:9} (Browser Pages release package)"
        if [[ "${FIRST_RELEASE:-}" == 1 ]]; then
            live=(-f first_release=true)
        else
            live=(-f "live_origin=$PRODUCTION_ORIGIN")
        fi
        pages_run="$(successful_run "$PAGES_WORKFLOW" "$sha" \
            -f package_purpose=release -f "runtime_run_id=$runtime_run" "${live[@]}")"
        mkdir -p "$RELEASES"
        download="$(mktemp -d "$RELEASES/.download.XXXXXX")"
        gh run download "$pages_run" --name "browser-pages-$sha" --dir "$download"
        mv "$download" "$dir"
    fi
    say "Package $dir"
    node web/deploy/check.mjs --dir "$dir"
    [[ "$(release_revision "$dir")" == "$sha" ]] || die "$dir is not built from $sha."
    say "Preview $PREVIEW_ORIGIN"
    deploy "$dir" "$sha" "$PREVIEW_BRANCH" "$PREVIEW_ORIGIN"
    say "Preview is up: $PREVIEW_ORIGIN (commit ${sha:0:9}). Publish it with: make browser-release-promote"
}

promote() {
    local sha dir
    sha="$(served_revision "$PREVIEW_ORIGIN")"
    [[ -n "$sha" ]] || die "$PREVIEW_ORIGIN serves no release; run make browser-release first."
    dir="$RELEASES/$sha"
    [[ -f "$dir/release.json" ]] || die "No kept package for $sha in $RELEASES; run make browser-release first."
    [[ "$(release_revision "$dir")" == "$sha" ]] || die "$dir is not built from $sha."
    say "Production $PRODUCTION_ORIGIN, commit ${sha:0:9} (was: $(served_revision "$PRODUCTION_ORIGIN"))"
    deploy "$dir" "$sha" "$PRODUCTION_BRANCH" "$PRODUCTION_ORIGIN"
    say "Live: $PRODUCTION_ORIGIN serves ${sha:0:9}. The package is kept in $dir."
}

main() {
    require
    cd "$(git rev-parse --show-toplevel)"
    case "${1:-}" in
        package) package ;;
        promote) promote ;;
        *) die "usage: scripts/browser_release.sh package|promote" ;;
    esac
}

main "$@"
