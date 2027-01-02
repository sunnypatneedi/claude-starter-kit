# Domains

Domains group decisions, prompts, loop cards and receipts by the kind of work they are about. The list lives in [domains.json](domains.json).

Each item gets one **primary** domain and any number of **secondary** domains. An item that does not clearly fit any domain goes to **Other**.

## Built-in domains

| Domain | Parent | What it covers |
| --- | --- | --- |
| Design |  | Visual and interaction design: layout, type, color, motion, mocks and UI polish. |
| Brand |  | Brand identity and consistency: logo, brand icons, voice, positioning and brand assets. |
| Marketing |  | Reaching and converting users: launch, content, channels, growth and campaigns. |
| SEO | Marketing | Search engine optimization: ranking in web search results. |
| GEO | Marketing | Generative engine optimization: being surfaced and cited by AI answer engines. |
| AEO | Marketing | Answer engine optimization: being the cited answer, including AI citations and structured answers. |
| Security |  | Protecting systems and data: secrets, permissions, vulnerabilities, privacy and hardening. |
| Authentication |  | Sign-in, sessions, accounts, identity providers and access control. |
| Performance |  | Speed, latency, memory, bundle size and resource use. |
| Caching |  | Caching and invalidation: caches, TTLs, CDN and stale data. |
| Evals |  | Evaluating model or agent output quality: eval sets, graders, benchmarks and scoring. |
| Tests |  | Automated and manual testing: unit, UI, integration tests, checks and verification. |
| Onboarding |  | First-run and setup experiences: getting started, trials, tutorials and activation. |
| Naming |  | Names for products, repos, features and folders, plus domains and addresses. |
| Pricing |  | Prices, plans, offers, trials as commercial terms, licensing and business model. |
| Release |  | Shipping: merges, deploys, publishing, republishing, App Store and TestFlight releases. |
| Accessibility |  | Making products usable by everyone: contrast, screen readers, keyboard and motion settings. |
| Data |  | Data models, schemas, databases, storage, labeling and data pipelines. |
| Infrastructure |  | Hosting, deploys plumbing, DNS, CI, cloud environments, routines and developer tooling. |
| Copy |  | Written words in products and posts: headlines, taglines, microcopy and wording. |
| Product |  | Product direction and scope: what to build, priorities, plans, features and roadmap. |
| Other |  | Anything that does not clearly fit another domain. |

Marketing has three subdomains: SEO (search engines), GEO (generative engines) and AEO (answer engines). A subdomain item can list Marketing as a secondary domain.

## Your own domains

Add domains in `.loops-with-receipts/profile/domains.local.json`, in the same shape as `domains.json`:

```json
{"domains": [{"id": "research", "name": "Research", "parent": null, "definition": "Reading and comparing sources.", "keywords": ["research", "sources", "compare"]}]}
```

That file is inside the profile folder, so it stays local and out of git. A user domain with the same id as a built-in one replaces its keywords and definition.

## Loop cards

Every loop card has a required `## Domain` section. The first line names the primary domain. An optional second line lists secondary domains:

```
## Domain

Tests
Secondary: Security
```

`python3 scripts/lint_loop_cards.py` fails a card whose Domain section is missing, empty, or names a domain that is not in the taxonomy.

## How items are tagged

The classifier in `scripts/decision_profile.py` counts keyword hits from `domains.json` in the item text. The domain with the most hits is primary. Other domains with at least half as many hits become secondary. A subdomain also adds its parent as secondary. No hits means Other. Confidence is high when the top domain has 3 or more hits and leads the next by 2, medium when it has 2 or more, and low otherwise.
