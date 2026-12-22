# Security policy

## Reporting a vulnerability

Please **don't open a public issue**. Report it privately through GitHub:
**Security → Report a vulnerability** on this repository
([direct link](https://github.com/ryedwards/kicad-library-organizer/security/advisories/new)).

Include what you found, how to reproduce it, and what it could affect. The maintainer will reply as soon
as possible. Once it's fixed, the advisory is published with credit to you, unless you'd rather stay
anonymous.

## Supported versions

Fixes go into the latest release. KiLO updates itself from **KiCad & Settings → Check for updates**.

## What's in scope

KiLO is a local app: its server listens only on `127.0.0.1`. Things we especially want to hear about:

- Ways another website or local program could make KiLO's API read or change files.
- Supplier API keys leaking: they're stored in the OS keychain and must never reach the UI, logs or files.
- Library or project files that make KiLO write outside the library, or run code, when opened.
