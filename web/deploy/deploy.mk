# Publishing the browser version (docs/deploy/browser-site.md). Included by the Makefile.

.PHONY: browser-release
browser-release: ## Package origin/main on CI and deploy it to the browser preview (docs/deploy/browser-site.md)
	scripts/browser_release.sh package

.PHONY: browser-release-promote
browser-release-promote: ## Deploy the package the browser preview serves to the live site
	scripts/browser_release.sh promote
