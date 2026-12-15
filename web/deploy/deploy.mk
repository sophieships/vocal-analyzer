# Publishing the browser version (docs/deploy/browser-site.md). Included by the Makefile.

.PHONY: web-e2e-rehearsal
web-e2e-rehearsal: ## Check v6 upgrades and a throttled Save against E2E_RELEASE
	$(if $(E2E_RELEASE),,$(error Set E2E_RELEASE to the assembled Pages release directory))
	VOCAL_ANALYZER_RUN_UPGRADE=1 $(MAKE) web-e2e E2E_ARGS="offline-upgrade.spec.mjs --project=chromium --project=webkit --workers=1"
	VOCAL_ANALYZER_RUN_THROTTLE=1 $(MAKE) web-e2e E2E_ARGS="practice-throttled.spec.mjs --project=chromium --workers=1 -g 'immediate Save'"

.PHONY: browser-release
browser-release: ## Package origin/main on CI and deploy it to the browser preview (docs/deploy/browser-site.md)
	scripts/browser_release.sh package

.PHONY: browser-release-promote
browser-release-promote: ## Deploy the package the browser preview serves to the live site
	scripts/browser_release.sh promote

.PHONY: browser-release-publish browser-release-checks browser-release-notes
browser-release-publish: ## Publish an approved RELEASE_SHA, RELEASE_TAG and RELEASE_NOTES to Pages and GitHub
	scripts/browser_release.sh publish

browser-release-checks: ## Qualify the release checkout while CI builds the browser package
	$(MAKE) verify
	$(MAKE) check-openapi rust-check rust-wasm-check rust-parity
	$(MAKE) web-test
	$(MAKE) test PYTEST_WORKERS=4
	$(MAKE) web-e2e E2E_ARGS="--workers=3"

browser-release-notes: ## Check the frozen release notes before any deployment
	$(REPO_GATES) public-text --file "$$RELEASE_NOTES"

.PHONY: browser-release-preflight
browser-release-preflight: ## Check the live predecessor with the candidate release reader
	@work=$$(mktemp -d) || exit 1; trap 'rm -rf "$$work"' EXIT; \
		node web/deploy/check.mjs --url https://app.vocal-analyzer.com --save "$$work/previous"
