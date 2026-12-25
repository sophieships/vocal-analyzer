# Security policy

## Reporting a vulnerability

Report a vulnerability privately through GitHub:
<https://github.com/sophieships/vocal-analyzer/security/advisories/new> (the **Report a
vulnerability** button on the repository's Security tab). Do not open a public issue or
pull request for it.

Include the version or commit, which part is affected (the browser version, the installed
app's server, the command line), the steps to reproduce it and what an attacker gains. Do
not attach real voice recordings; a generated or public clip is enough to show a problem.

## Supported versions

Fixes go to the `main` branch and to the browser version at
<https://app.vocal-analyzer.com>, which is released from `main`. Older commits and
releases do not receive fixes.

## Scope

- **Browser version.** Analysis and storage run in the browser (IndexedDB and OPFS);
  recordings are not uploaded. Reports about code that sends data off the device, or
  about the release and its integrity checks, are in scope.
- **Installed app.** The server listens on `127.0.0.1:8642` by default. It keeps
  recordings and results in the user's data folder and settings in the config folder,
  which is a separate folder on Linux. Reports about requests that read or change that
  data from another origin or another machine are in scope.
- **Dependencies.** A vulnerability in a dependency is in scope when Vocal Analyzer uses
  the affected code.
