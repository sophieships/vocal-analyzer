#!/usr/bin/env bash
# Publish the browser version from origin/main to Cloudflare Pages.
#
#   make browser-release            build the release package of origin/main on CI, keep
#                                   a copy, deploy it to the preview and check it there
#   make browser-release-promote    deploy the package the preview serves to production
#                                   and check the live site
#
#   make browser-release-publish    verify and publish an approved revision and GitHub release
#
# These can be run again after a failure or an interruption: a finished CI run, a kept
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

say() { printf '\n== [%ss] %s\n' "$SECONDS" "$*"; }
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
    gh run list --workflow "$1" --branch main --event workflow_dispatch --commit "$2" --limit 1 \
        --json databaseId,status,conclusion \
        --jq '.[0] | select(.) | "\(.databaseId) \(.status) \(.conclusion)"'
}

wait_for_run() {
    local workflow="$1" id="$2"
    say "$workflow run $id" >&2
    gh run watch "$id" --exit-status --compact --interval 10 > /dev/null \
        || die "$workflow run $id failed: gh run view $id --log-failed"
}

# An experimental package, expired artifacts or missing worker evidence cannot be published.
reusable_run() {
    local workflow="$1" sha="$2" run id status conclusion artifacts name
    shift 2
    run="$(manual_run "$workflow" "$sha")" || return 1
    [[ -n "$run" ]] || return 0
    read -r id status conclusion <<< "$run"
    if [[ "$status" != completed ]]; then
        wait_for_run "$workflow" "$id"
    elif [[ "$conclusion" != success ]]; then
        return 0
    fi
    artifacts="$(gh api "repos/{owner}/{repo}/actions/runs/$id/artifacts" \
        --jq '.artifacts[] | select(.expired == false) | .name')" || return 1
    for name in "$@"; do
        grep -Fxq "$name-$sha" <<< "$artifacts" || return 0
    done
    say "Reusing $workflow run $id" >&2
    printf '%s\n' "$id"
}

start_run() {
    local workflow="$1" sha="$2" previous run id status conclusion waited=0
    shift 2
    git fetch --quiet origin main || return 1
    [[ "$(git rev-parse origin/main)" == "$sha" ]] || die "origin/main moved; run again."
    previous="$(manual_run "$workflow" "$sha")" || return 1
    gh workflow run "$workflow" --ref main "$@" >&2 || return 1
    # Dispatch returns before the run is listed. Never attach to the previous attempt.
    while :; do
        ((waited < 120)) || die "$workflow did not start a run for $sha (did main move?)."
        sleep 5
        waited=$((waited + 5))
        run="$(manual_run "$workflow" "$sha")" || return 1
        read -r id status conclusion <<< "$run"
        [[ -n "$id" && "$id" != "${previous%% *}" ]] && break
    done
    if [[ "$status" != completed || "$conclusion" != success ]]; then
        wait_for_run "$workflow" "$id"
    fi
    printf '%s\n' "$id"
}

served_revision() { # of an origin; empty when it serves no release
    curl --silent --fail --max-time 30 "$1/release.json" \
        | node -e 'let s = ""; process.stdin.on("data", (d) => (s += d)).on("end", () => { try { process.stdout.write(JSON.parse(s).applicationSourceRevision ?? ""); } catch { } })' \
        || true
}

# Pages can expose a new release descriptor before the corresponding delivery inventory.
matches_origin() {
    local dir="$1" origin="$2" deadline="${3:-$((SECONDS + 45))}" file remaining
    for file in release.json delivery.json shell-manifest.json; do
        remaining=$((deadline - SECONDS))
        ((remaining > 0)) || return 1
        curl --silent --fail --max-time "$((remaining < 15 ? remaining : 15))" "$origin/$file" \
            | cmp -s - "$dir/$file" || return 1
    done
}

check_origin() {
    local dir="$1" sha="$2" origin="$3" deadline=$((SECONDS + 300))
    until matches_origin "$dir" "$origin" "$deadline"; do
        ((SECONDS < deadline)) || die "$origin did not converge on $sha within five minutes."
        sleep "$((deadline - SECONDS < 10 ? deadline - SECONDS : 10))"
    done
    node web/deploy/check.mjs --url "$origin" --evidence "$dir.evidence" --commit "$sha"
}

deploy() { # <package directory> <commit> <Pages branch> <origin>
    local dir="$1" sha="$2" branch="$3" origin="$4"
    node web/deploy/check.mjs --dir "$dir" --evidence "$dir.evidence" --commit "$sha"
    local current
    current="$(served_revision "$origin")"
    if [[ "$branch" == "$PRODUCTION_BRANCH" && "${FIRST_RELEASE:-}" != 1 && -z "$current" ]]; then
        die "Cannot confirm the current production revision."
    fi
    if [[ "$current" != "$sha" ]]; then
        CI=1 WRANGLER_SEND_METRICS=false npx --yes "$WRANGLER" pages deploy "$dir" \
            --project-name "$PAGES_PROJECT" --branch "$branch" \
            --commit-hash "$sha" --commit-message "Browser release ${sha:0:9}" --commit-dirty=true
    fi
    check_origin "$dir" "$sha" "$origin"
}

prepare_package() {
    local sha="$1" runtime_run pages_run dir="$RELEASES/$1" download live
    if [[ ! -f "$dir/release.json" ]]; then
        pages_run="$(reusable_run "$PAGES_WORKFLOW" "$sha" browser-pages browser-worker-evidence)"
        if [[ -z "$pages_run" ]]; then
            runtime_run="$(reusable_run "$RUNTIME_WORKFLOW" "$sha" browser-runtime)"
            if [[ -z "$runtime_run" ]]; then
                runtime_run="$(start_run "$RUNTIME_WORKFLOW" "$sha")"
            fi
            if [[ "${FIRST_RELEASE:-}" == 1 ]]; then
                live=(-f first_release=true)
            else
                live=(-f "live_origin=$PRODUCTION_ORIGIN")
            fi
            pages_run="$(start_run "$PAGES_WORKFLOW" "$sha" \
                -f package_purpose=release -f "runtime_run_id=$runtime_run" "${live[@]}")"
        fi
        mkdir -p "$RELEASES"
        download="$(mktemp -d "$RELEASES/.download.XXXXXX")"
        gh run download "$pages_run" --name "browser-pages-$sha" --dir "$download/pages"
        gh run download "$pages_run" --name "browser-worker-evidence-$sha" --dir "$download/evidence"
        node web/deploy/check.mjs --dir "$download/pages" --evidence "$download/evidence" --commit "$sha"
        mkdir -p "$dir.evidence"
        cp "$download/evidence/"*.json "$dir.evidence/"
        mv "$download/pages" "$dir"
        rm -r "$download"
    fi
    say "Package $dir"
}

package() {
    local sha dir
    git fetch --quiet origin main
    sha="$(git rev-parse origin/main)"
    dir="$RELEASES/$sha"
    prepare_package "$sha"
    git fetch --quiet origin main
    [[ "$(git rev-parse origin/main)" == "$sha" ]] || die "origin/main moved; run again."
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
    check_origin "$dir" "$sha" "$PREVIEW_ORIGIN"
    say "Production $PRODUCTION_ORIGIN, commit ${sha:0:9} (was: $(served_revision "$PRODUCTION_ORIGIN"))"
    deploy "$dir" "$sha" "$PRODUCTION_BRANCH" "$PRODUCTION_ORIGIN"
    say "Live: $PRODUCTION_ORIGIN serves ${sha:0:9}. The package is kept in $dir."
}

check_revision() {
    git fetch --quiet origin main
    [[ "$(git rev-parse origin/main)" == "$RELEASE_SHA" && "$(git rev-parse HEAD)" == "$RELEASE_SHA" ]] \
        || die "The approved revision must match HEAD and origin/main."
    local changes
    changes="$(git status --porcelain)"
    [[ -z "$changes" ]] || die "Use a clean release checkout."
}

# A retry may find an annotated tag from a successful push followed by a failed publication.
check_tag() {
    local refs
    refs="$(git ls-remote --tags origin "refs/tags/$RELEASE_TAG" "refs/tags/$RELEASE_TAG^{}")"
    remote_commit="$(awk 'NR == 1 || /\^\{\}$/ {print $1}' <<< "$refs" | tail -1)"
    [[ -z "$remote_commit" || "$remote_commit" == "$RELEASE_SHA" ]] || die "$RELEASE_TAG already names another commit."
    if git show-ref --verify --quiet "refs/tags/$RELEASE_TAG"; then
        [[ "$(git rev-parse "refs/tags/$RELEASE_TAG^{commit}")" == "$RELEASE_SHA" ]] || die "Local tag mismatch."
    fi
}

publish_github() {
    check_revision
    check_tag
    matches_origin "$dir" "$PRODUCTION_ORIGIN" || die "Production changed after verification."
    if [[ -z "$remote_commit" ]]; then
        if ! git show-ref --verify --quiet "refs/tags/$RELEASE_TAG"; then
            git tag -a "$RELEASE_TAG" "$RELEASE_SHA" -m "vocal-analyzer $RELEASE_TAG"
        fi
        git push origin "refs/tags/$RELEASE_TAG"
        check_tag
        [[ "$remote_commit" == "$RELEASE_SHA" ]] || die "Could not verify the published tag."
    fi
    if ! gh release view "$RELEASE_TAG" --json url > /dev/null; then
        gh release create "$RELEASE_TAG" --verify-tag --title "$RELEASE_TAG" --notes-file "$work/notes.md" --latest
    fi
    local url
    url="$(gh release view "$RELEASE_TAG" --json isDraft,isPrerelease,url \
        --jq 'select(.isDraft == false and .isPrerelease == false) | .url')"
    [[ -n "$url" ]] || die "The GitHub release is not public and final."
    say "Published $RELEASE_TAG at $PRODUCTION_ORIGIN and $url"
}

finish() {
    local rc=$? message
    if [[ -n "$checks" ]]; then wait "$checks" || true; fi
    if [[ -n "$work" ]]; then
        rm -rf "$work"
        rmdir "$RELEASES/.publishing"
    fi
    if ((rc)); then
        message="Stopped at $stage for ${RELEASE_TAG:-browser release} (exit $rc)"
        printf '%s\n' "$message" >&2
    else
        message="$RELEASE_TAG is live on Pages and GitHub."
    fi
    # A queued chat message may sit unread while the operator's session is idle.
    if command -v osascript > /dev/null; then
        osascript -e 'on run argv' \
            -e 'display notification (item 1 of argv) with title "Vocal Analyzer"' \
            -e 'end run' "$message" || printf 'Desktop notification failed.\n' >&2
    fi
    exit "$rc"
}

publish() {
    stage="preflight"
    work=""
    checks=""
    trap finish EXIT
    require
    [[ "${RELEASE_SHA:-}" =~ ^[0-9a-f]{40}$ ]] || die "Set RELEASE_SHA to the approved main commit."
    [[ "${RELEASE_TAG:-}" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "Set RELEASE_TAG to vMAJOR.MINOR.PATCH."
    [[ -s "${RELEASE_NOTES:-}" ]] || die "Provide a nonempty RELEASE_NOTES file."
    check_revision
    [[ "$RELEASE_TAG" == "v$(.venv/bin/python -c 'import tomllib; print(tomllib.load(open("pyproject.toml", "rb"))["project"]["version"])')" ]] \
        || die "Release tag disagrees with project version."
    check_tag
    dir="$RELEASES/$RELEASE_SHA"
    mkdir -p "$RELEASES"
    mkdir "$RELEASES/.publishing" || die "Another publication may be in progress."
    work="$(mktemp -d "$RELEASES/.publishing/run.XXXXXX")"
    export VOCAL_ANALYZER_DATA_DIR="$work/data" VOCAL_ANALYZER_CONFIG_DIR="$work/config"
    cp "$RELEASE_NOTES" "$work/notes.md"
    make browser-release-notes RELEASE_NOTES="$work/notes.md"

    stage="build and local verification"
    say "$stage"
    make browser-release-checks &
    checks=$!
    prepare_package "$RELEASE_SHA"
    wait "$checks"
    checks=""

    stage="preview and package tests"
    say "$stage"
    check_revision
    make web-e2e-runtime E2E_RELEASE="$dir" E2E_ARGS="--workers=2" &
    checks=$!
    deploy "$dir" "$RELEASE_SHA" "$PREVIEW_BRANCH" "$PREVIEW_ORIGIN"
    node tests/e2e/release-smoke.mjs "$dir" "$PREVIEW_ORIGIN" preview
    wait "$checks"
    checks=""

    stage="production"
    say "$stage"
    check_revision
    check_tag
    matches_origin "$dir" "$PREVIEW_ORIGIN" || die "Preview changed after verification."
    deploy "$dir" "$RELEASE_SHA" "$PRODUCTION_BRANCH" "$PRODUCTION_ORIGIN"
    node tests/e2e/release-smoke.mjs "$dir" "$PRODUCTION_ORIGIN" live

    stage="GitHub publication"
    say "$stage"
    publish_github
}

main() {
    cd "$(git rev-parse --show-toplevel)"
    case "${1:-}" in
        package) require; package ;;
        promote) require; promote ;;
        publish) publish ;;
        *) die "usage: scripts/browser_release.sh package|promote|publish" ;;
    esac
}

main "$@"
