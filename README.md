<div align="center">

# OshO-Skillz

**One command to set up a Claude Code workspace on macOS: toolchain, plugins, skills and hooks.**

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Platform: macOS](https://img.shields.io/badge/platform-macOS-lightgrey.svg)
![Claude Code plugin](https://img.shields.io/badge/Claude%20Code-plugin%20marketplace-d97757.svg)

</div>

---

## Quick start

```bash
curl -fsSL https://raw.githubusercontent.com/OshOEz/OshO-Skillz/main/bootstrap/install.sh | bash
```

Then restart your terminal and Claude Code. Re-run the same command any time to update everything: it is idempotent and takes about 15 s once installed.

Only want the plugin, without the toolchain?

```bash
claude plugin marketplace add OshOEz/OshO-Skillz
claude plugin install osho-core@osho-skillz
claude plugin install osho-mantis@osho-skillz
claude plugin install osho-geo@osho-skillz
```

## What you get

| Tool | Installed via | What it does for you |
|---|---|---|
| [rtk](https://github.com/rtk-ai/rtk) | Homebrew | Compresses Bash output before it reaches the context |
| [code-review-graph](https://github.com/tirth8205/code-review-graph) | `uv tool` + user MCP | Code knowledge graph for reviews and impact analysis |
| [ponytail](https://github.com/DietrichGebert/ponytail) | its marketplace | Writes only the code a task needs |
| [i-have-adhd](https://github.com/ayghri/i-have-adhd) | its marketplace + `OSHO.md` | Action-first answers, always on |
| [superpowers](https://github.com/obra/superpowers) | official marketplace | Planning, TDD and debugging skills, offered per session |
| **osho-core** | this repo | Our own skills and hooks (below) |
| **osho-whats-up** | this repo | What's up ? release notes for any app (below) |
| **osho-mantis** | this repo | Security audits with google/mantis on your subscription (below) |
| **osho-geo** | this repo | GEO audits: is a site understood and cited by AI answer engines (below) |

Third-party plugins are **referenced, never copied**: they auto-update from upstream. One exception: osho-geo copies the grids and scripts it builds on, with attribution ([why](docs/decisions.md)).

## How the installer works

`bootstrap/install.sh` runs each script in `bootstrap/steps/` in order. Run through `curl | bash`, it first clones this repo to `~/.local/share/osho-skillz`.

| Step | Does |
|---|---|
| `10-brew` | Installs Homebrew if missing, then the [Brewfile](bootstrap/Brewfile) (git, gh, jq, node, python, uv, rtk, poppler) |
| `20-path` | Puts Homebrew, its Python and `~/.local/bin` first on `PATH` (`~/.zprofile`) |
| `30-claude-code` | Installs the Claude Code CLI if missing |
| `40-rtk` | Registers rtk's global hook (`rtk init -g`) |
| `50-code-review-graph` | Installs/upgrades the CLI, adds the MCP server, refreshes its skills, ignores `.code-review-graph/` globally |
| `60-plugins` | Adds the marketplaces, installs the plugins, turns on auto-update |
| `70-claude-md` | Installs [`OSHO.md`](bootstrap/claude/OSHO.md) and imports it from `~/.claude/CLAUDE.md` |

## osho-core

Our own skills, agent and hooks: repo setup on Nobori's Git & CI process, invented test data from confidential documents, the audit loop, and reviews as an artifact page. Every component is listed in [docs/skills.md](docs/skills.md).

### Activate a repo

In Claude Code, just say *"init this repo"*, or run the script directly:

```bash
bash plugins/osho-core/skills/repo-init-nobori/scripts/repo-init.sh path/to/repo
```

```
graph: built
pre-commit: installed (.git/hooks/pre-commit)
```

From then on the graph stays up to date on every edit and every commit.

## osho-whats-up

What's up ? shows a short « What's new » window in any web app (React, Svelte, Tauri, HTML) after each release, and asks for it before production. Its scenes are captures of the real app, taken in an atelier (the app in a browser on invented data), then animated. In a repo, say *"installe What's up"* once, then *"/whats-up"* before each release. The window and the guard are copied into the app's repo, so the app needs nothing from Claude.

Share it with another developer without the rest of this setup:

```bash
claude plugin marketplace add OshOEz/OshO-Skillz
claude plugin install osho-whats-up@osho-skillz
```

In a repo where the guard lives in `.githooks/pre-push`, each developer runs `git config core.hooksPath .githooks` once.

## osho-mantis

Security audits with [google/mantis](https://github.com/google/mantis), run on your Claude Code subscription (no Google or API key needed). Installed by the bootstrap; Mantis itself is cloned to `~/.local/share/mantis` on first use, pinned to the commit in `plugins/osho-mantis/mantis.lock`. Every skill and script is listed in [docs/skills.md](docs/skills.md).

In a repo, say *"mantis triage"*: a short pass recommends a level with a quota estimate for your subscription. Then *"mantis run"* runs the audit. If it is interrupted (quota, error), say *"mantis run"* again to resume where it stopped.

| Level | Adds | Needs |
|---|---|---|
| **Light** | Static only: architecture, threat model, plan, research, review, unverified patch diffs | — |
| **Sharp** | + critic, reproduction of High/Critical findings, patches verified by re-attack, risk scoring | Docker |
| **Savage** | + git history, reproduction of every viable finding, exploit chains | Docker |
| **Overkill** | + one investigation per source file, up to 3 rounds of replanning | Docker |

Without Docker, reproduction is skipped and noted in the report. Reproduction runs in `docker run --network=none` on a temporary copy; your repo is never modified.

Each audit writes to `osho-mantis/audit-<date>/` in the target repo:

```
bilan.html        French synthesis for the developers: verdict, worst findings, how to apply the patches
README.md         French report, one section per finding
dashboard.html    standalone dashboard (open it locally, works offline)
patches/<id>.diff one suggested fix per finding: git apply osho-mantis/audit-<date>/patches/<id>.diff
cost.json         estimated cost (public API prices) and active time, from the Claude Code transcripts
RESUME.md         checklist to resume after a quota cut
```

The live dashboard does everything without the terminal: launch the audit, answer, pause, retry, fix, enter the cost, and export for the developers (the bilan as HTML, or a zip of the whole audit without the session files). The zip is raw: it lists the secrets found in the findings, to rotate, and must travel through a private channel. When no Claude session is listening, the page queues the request and shows the `/mantis-run` command to type.

The folder is meant to be committed (the skill prints the command, never commits itself); on a public repo it asks first, since it contains exploits. Run it only on code you are allowed to test, and have a human check every finding before reporting it.

## osho-geo

GEO audits (will AI answer engines understand, trust and cite a website?) run on your Claude Code subscription, with no API key. Installed by the bootstrap. Its grids, scripts and report style come from [aaron-marketing-skills](https://github.com/aaron-he-zhu/aaron-marketing-skills), [geo-seo-claude](https://github.com/zubair-trabzada/geo-seo-claude) and [ayrank-skills](https://github.com/ay-automate/ayrank-skills), copied with attribution in [`NOTICE`](plugins/osho-geo/NOTICE). Every skill and script is listed in [docs/skills.md](docs/skills.md).

Say *"audit GEO"* with one or more URLs, or a site: the skill samples its sitemap by page type (home, services, articles, about, contact, other), shows the time for the sample and for the whole site, and lets you choose. All the questions that do not depend on the pages come in that first message. A local dashboard then follows the audit live in your browser, with the client's logo: the steps, a stream of what just happened, the score and the citations as they build up. It tells you, at the top and in the tab title, when a browser tab waits for you. If the audit is interrupted, say it again the same day to resume where it stopped: progress is read from the files of the audit folder.

The audit runs in steps, each a skill you can also call alone: *"note ces pages"* (`geo-pages`: facts, judgement, scores), *"est-ce que ChatGPT nous cite"* or *"relance les moteurs"* (`geo-moteurs`: the citation test), *"refais le rapport"* (`geo-rapport`). Page judging and the engines run at the same time.

| | What | How |
|---|---|---|
| **Measured** | Tags and headings, JSON-LD, robots meta, text before the first H2, FAQPage and tables, AI bots in robots.txt, llms.txt, Wikidata | Standard-library Python scripts |
| **Judged** | The 80 CORE-EEAT criteria of each home, service, article or other page, each with a quote from the page as evidence; domain authority findings | One `geo-page-auditor` agent (Opus) per page; `score.py` computes the score |
| **Citation test** | Is an audited page, or the domain, among the sources for 10 to 20 customer questions (no brand name, no URL), checked by you first | One pass per engine: Claude's web search (from the US), then ChatGPT, Google AI Overviews and Google AI Mode; Perplexity (two questions without an account), DuckDuckGo and Meta AI on request. `engines.py` drives one visible Chrome window, a tab per engine, without an account; you solve the human checks and accept the terms in the tab that comes to the front |
| **API keys** (optional) | Gemini, Grok and Mistral, and an API instead of the browser for Perplexity (and for ChatGPT with `--api chatgpt`), each with its own key or one OpenRouter key (not Mistral); **untested** so far with a real key | You type each key yourself in a Terminal (`keys.py set gemini`); it goes to the macOS keychain, which asks you at each audit. No key goes through the model |
| **Behind ChatGPT's answers** | The pages ChatGPT reads, the ones it keeps, the pages of the site it reads and never cites, and with a signed-in profile (**untested**) the searches it runs | `chatgpt.py` drives a visible Chrome with Playwright (`uv run`), signed out by default. OpenAI's terms forbid extracting output by program: with `--signed-in`, the account is at risk |
| **Not measured** | Copilot and DeepSeek (they need an account); backlinks and traffic without a connector; pages rendered by JavaScript | A page with no text in its served HTML is flagged, not scored |

The cover score is the mean of the page scores. A page score shows its coverage: criteria nothing could observe are left out and listed as not measured, and a page with too few observed criteria gets no score. About and contact pages are not scored; they serve as evidence for the trust criteria. Passage citability and domain authority are shown apart and never enter the score. With an Ahrefs or Semrush MCP connector, domain authority is scored on aaron's CITE grid; that part is **untested** so far with a real account. Without one, authority gets findings, no score.

Each audit writes to `osho-geo/audit-<domain>-<date>/` in the current folder:

```
rapport.html      French client report with a PDF download button, published as a private artifact when the session can
rapport.pdf       the same, printed by headless Chrome (without Chrome: print rapport.html from the browser)
report.json       everything the report shows, assembled by assemble.py from the files below and editorial.json
editorial.json    the parts Claude writes: summary, action plan, limits
claude.json       questions asked to Claude's web search, and their sources
questions.txt     the citation test questions you checked
limites.txt       limits noted along the way, for the report
chatgpt.json      pages ChatGPT read and cited per question
moteurs/          the same for each other engine (engines.py)
domain.json       AI bots in robots.txt, llms.txt, Search for Agents, Wikidata (collect.py domain)
logo.*            the site's logo, shown by the dashboard and the report's cover (collect.py domain)
pages/<slug>/     page.html, page.json (script facts, collect.py pages), run.json (80 criteria), findings.json, score.json
```

Audited URLs go nowhere but the audited site, except the brand name to Wikidata, the domain to a connector you chose, the questions (never the URLs) to the engines you keep, and the report to your private artifact. The folder holds a client's pages and findings: keep it out of public repos.

## Repository layout

```
.claude-plugin/marketplace.json   plugin catalogue
plugins/<plugin>/                 one plugin: .claude-plugin/plugin.json, skills/, agents/, hooks/
bootstrap/install.sh              global setup entry point, runs steps/ in order
bootstrap/steps/                  one script per install step
bootstrap/Brewfile                CLI tools
bootstrap/claude/OSHO.md          global instructions, imported from ~/.claude/CLAUDE.md
docs/                             skills catalogue and design decisions
```

Contributing: run `make hooks` once per clone, so every `git push` first runs `make ci` (the repo's own tests and checks).

## Learn more

- [docs/skills.md](docs/skills.md): every skill and hook, and how to add a new skill
- [docs/decisions.md](docs/decisions.md): why things are built the way they are

## License

[MIT](LICENSE)
