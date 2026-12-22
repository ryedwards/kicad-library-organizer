# Working as a team

A KiLO library is a git repository, so a team shares it the way it shares code: everyone has a clone,
changes go in as pull requests, and GitHub checks each one before it merges.

## Put the library on GitHub

KiLO's GitHub buttons use the [GitHub CLI](https://cli.github.com/). Install it and sign in once:

```sh
winget install GitHub.cli      # or see cli.github.com for macOS/Linux
gh auth login
```

Then in **Git & sharing**:

1. **Commit all** (a new library already has a first commit).
2. **Create private repo & push** makes a private GitHub repository named after the library folder and pushes to it.
   Keep it private if it holds parts converted from LCSC (see [Concepts](concepts.md#where-the-cad-comes-from)).
3. **Invite** a teammate by GitHub username. They install KiLO, choose **Clone my team's library** with the
   repository's URL, and click **Connect KiCad**.

## Day to day

- **Pull** gets everyone else's changes. New parts show up in KiCad straight away; no restart needed.
- Work on a **branch** (**Git & sharing → Create**), commit, **Push**, then **Open PR**.
- **Pull requests** lists open PRs. **Check out & review** switches your library to that PR's branch, so you can
  look at its parts in KiLO (and in KiCad) before approving it on GitHub.
- The change list shows each part that changed, with before/after views of its symbol, so a reviewer sees what a PR does to a part, not just a diff of a `.kicad_sym` file.

## The Library rules check

A library made with **Start a new library** includes `.github/workflows/library-rules.yml` (unless you turned it off).
On GitHub it runs KiLO's rules (`kilo lint`) on every push and pull request:

- **Pull requests:** fails if any part, footprint or 3D model the PR *adds or changes* breaks a rule: no footprint,
  3D model or MPN, pins that don't match the footprint's pads, no courtyard, a duplicate part, a reused IPN…
  Parts the PR doesn't touch don't count, so an old problem doesn't block new work.
- **Pushes:** a health report for the whole library. Never blocks anything.

It only *stops* a merge once it's required. In the repository on GitHub: **Settings → Rules → Rulesets → New branch ruleset**,
target the default branch, then:

- **Require a pull request before merging** (and, if you like, one approval),
- **Require status checks to pass** → add **Library rules**.

Run the same check yourself before pushing: `uv run kilo lint --strict` from `app/backend` (see [Command line](cli.md)).

To add the check to an existing library, copy [`library-rules.yml`](library-rules.yml) into its
`.github/workflows/` folder and commit it.

## Who owns what

- The **library repo** holds the parts. Anyone with write access can propose changes; your ruleset decides what merges.
- **KiLO** is separate. Each person updates their own copy (**Settings → Update and restart**). The Library rules check
  always uses the latest KiLO from GitHub.
- **Supplier API keys** are per person. Never put them in the library repo (see [Supplier API keys](suppliers.md)).
