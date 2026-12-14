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
