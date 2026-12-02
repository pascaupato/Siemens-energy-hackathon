# Team workflow (final day)

Step-by-step git commands (Spanish): [GUIA_GIT.md](GUIA_GIT.md)

1. **One source of truth:** `master` on GitHub. No more zips over WhatsApp.
2. **Before you start:** run `git pull`, create a branch `name/what` (e.g. `luis/hide-caution`), and post in the group: *Part / What I change / What it may affect*.
3. **Before you open a PR:** `./run_tests.sh` must be green, and every bug fix gets a test.
4. **Merge:** Alberto or Adrián merges into `main`. Keep PRs small.
5. **Freeze:** from **22:00 on 2 Dec** only demo fixes go in. The demo build is tagged.
6. **3 Dec:** after the 9:45 mentoring, apply only unit fixes (`tp`, `lpi`), regenerate packs with `python3 build_pack.py --scenarios`, run the tests and tag `submission`. Submission is at 15:15.
7. **Secrets:** never commit `keys.local.json` or API keys, or the organisers' PDFs/CSV (the repository is private, but per the T&C).
8. **Coding agents:** follow [AGENTS.md](../AGENTS.md) (branches, contracts in docs/INTERFACES.md, required tests, PR rules).
