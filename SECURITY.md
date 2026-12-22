# Security Policy

This repository is content — package categories, guides, and templates —
that SimpleArch turns into a shell script users run. A malicious or unsafe
command in this content is a security issue, not a regular content fix.

## Reporting a vulnerability

- Preferred: use GitHub's private vulnerability reporting for this repository
  (Security tab -> "Report a vulnerability").
- Do not open a public PR or issue quoting the unsafe command until it is
  fixed; a public fix diff advertises the payload to everyone who already
  generated a script containing it.

## Scope

In scope: commands, package names, and service definitions in categories/
and guides/ in snowfox-rubait/simplearch-content. Generator/API issues
belong to snowfox-rubait/simplearch, but reporting them here is fine too.
