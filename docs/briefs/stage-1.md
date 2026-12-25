# Stage 1 brief: Skeleton

Agreed by Caleb 2026-12-25 ("go d6"). Written by Wintermute from `docs/spec-v1.md` at the commit
that adds this file. Read first, in full: spec sections 3, 5, 6, 8a, 8b, 11, 11a, 11b, 12, 13.
The spec is authoritative; where this brief and the spec disagree, stop that item and ask
Caleb (AGENTS.md). This brief only pins names and choices the spec leaves open, so the work
can be checked.

Branch: `stage-1-skeleton` from `main`. Never commit to `main`, never push.
Budget: about 3 hours of work. Report when `make check` is green or when blocked.

## 0. Environment (already set up for you)

- Python: the VM's `python3` (3.14). Virtualenv `/Users/dad/sara/.venv` (git-ignored; create it).
- Database: Postgres 17 on this VM, database `sara`, role `agent` (your Linux user, peer auth over
  the local socket, no password). The role may create databases (Django's test database).
  Settings read `DATABASE_URL`; default when unset: `postgres:///sara`. Never touch the
  `gbrain` database (you have no access to it anyway).
- Packages, pinned exactly (add others only if a stage item needs them, pinned `==`, and say so
  in the report):
  - `requirements.txt`: `Django==5.2.20`, `psycopg[binary]==3.3.11`, `dj-database-url==3.2.0`,
    `Markdown==3.11.5`, `openpyxl==3.1.5`
  - `requirements-dev.txt`: `-r requirements.txt`, `pytest==9.2.0`, `pytest-django==4.14.0`,
    `pytest-cov==7.1.0`, `import-linter==2.18`, `hypothesis==6.178.0`

## 1. Layout (spec 11a)

```
manage.py
sara/__init__.py  settings.py  urls.py  wsgi.py
sara/core/                       Django app, label "core"
sara/modules/__init__.py
sara/modules/<module>/           one Django app per module, label = <module>
    __init__.py apps.py models.py admin.py api.py events.py migrations/ tests/
sara/demo/                       Django app, label "demo": the demo generator (section 6)
docs/guide/<page>.md             Help Mode guide (section 4 below)
tests/golden/                    golden files (section 6)
.importlinter  Makefile  pytest.ini  .github/workflows/check.yml
requirements.txt  requirements-dev.txt
```

Modules (exact names): `class_library`, `work_order_rules`, `rounds`, `returns`, `pricing`,
`quotes`, `reports`. `reports` has no models (an empty `models.py` is fine).

## 2. Models (spec 5, 8a, 8b, 8c; placement per spec 11a.2-11a.3)

Model and field names below are exact (the grader keys on them). Add `created_at`/`updated_at`
to every model (spec 5); types are your choice unless stated. Every model is registered in the
Django admin. FKs that cross modules follow spec 11a.4 (string references).

core:
- `Client`: name, code (unique), notes
- `Contract`: client, name, number, start_date, end_date, status, parts_markup_pct,
  gst_setting, multi_frequency_rule (choices `supersede` default, `each`), require_client_ref
  (default True)
- `Site`: contract, name, code, address, access_notes
- `Location`: site, building, level, area. Unique together (site, building, level, area);
  level and area may be blank (`""`, not NULL).
- `Subsystem`: name (unique). `Frequency`: code (unique), months.
- `AssetClass`: subsystem, name, aliases (JSON list of text), requires_barcode, billable,
  rate_variant_required
- `Manufacturer`: name (unique), aliases (JSON list). `Technician`: initials (unique), name
- `Asset`: site, location, asset_class, description, manufacturer (nullable), model, serial,
  barcode, rate_variant, status (`active`, `removed`, `replaced`), replaced_by (self, nullable),
  asset_ref (unique, issued by SARA, never reused: format `A` + 6 digits, e.g. `A000001`)
- `Round`: site, period_label, frequencies (M2M Frequency), planned_start, planned_end, status
  (`planned`, `issued`, `returned`, `approved`, `closed`)
- `Defect`: asset (nullable), location (nullable), round (nullable), description, severity (FK
  SeverityLevel), status (`open`, `quoted`, `approved`, `rectified`, `closed`), needs_inspection
- `SeverityScale`: name, contract (OneToOne Contract, nullable: NULL = shipped preset),
  source_preset (FK self, nullable), is_preset
- `SeverityLevel`: scale, order, name, description, target_response_hours (nullable), colour
- `HelpTopic`: key (unique), page, anchor, title
- `AuditEntry`: user (nullable), at, action (`create`, `update`, `delete`), model (text
  `app_label.ModelName`), object_id (text), before (JSON, nullable), after (JSON, nullable)
- `UserProfile`: user (OneToOne), help_mode (default False)

class_library: `TaskList`: asset_class, frequency, tasks (JSON list of text). Unique together
(asset_class, frequency).

work_order_rules: `WorkOrderRule`: contract, site, subsystem, frequency, scope_buildings (JSON
list of building names; empty = whole site), scope_level (blank unless exactly one building),
client_wo, contractor_wo, valid_from, valid_to (nullable = open-ended), billable, billing_mode
(`per_asset`, `fixed_per_round`), fixed_amount (nullable; required only in fixed mode).

rounds: `SheetTemplate`: contract, name, version, active (at most one active per contract).
`TemplateField`: template, key (choices: exactly the 18 catalogue keys of spec 7), label, order,
hidden, required; unique together (template, key). `WorkbookCopy`: round, copy_number,
technicians (M2M Technician), allocation (JSON), version, status (`issued`, `returned`,
`imported`, `void`). `CopyAsset`: copy, asset.

returns: `Return`: copy, file, uploaded_by, uploaded_at, status (`staged`, `approved`,
`rejected`). `RoundResult`: round, asset, source_return, work_order_rule, frequency, result,
condition, notes, tech_initials, date_serviced; unique together (round, asset).

pricing: `RateLine`: contract, kind (`service`, `remedial`), asset_class, frequency (nullable),
variant (blank allowed), unit_price, description. `LabourClass`: name. `LabourRole`:
labour_class, name, default_rate, min_charge_hours, cost_rate (nullable). `WorkType`: name,
multiplier. `ContractLabourRate`: contract, role, work_type (nullable = all bands),
explicit_rate (nullable), rate_override (nullable).

quotes: `Quote`: contract, number, status (`draft`, `issued`, `approved`, `rejected`,
`expired`), client_ref, issued_on (nullable). `QuoteLine`: quote, kind (`remedial`, `labour`,
`part`), defect (nullable), rate_line (nullable), labour_role (nullable), work_type (nullable),
hours (nullable), qty, description, unit_price.

Shipped data (data migrations, not the demo generator): subsystems Intruder Detection, Access
Control, CCTV, Intercom, Fire; frequencies 1M/1, 3M/3, 6M/6, 12M/12, 60M/60; work types
Normal 1.0, After hours 1.5, Weekend/public holiday 2.0; the three severity presets of spec 8a
(`is_preset` True, `contract` NULL, at least 3 levels each); groups Admin, Coordinator, Viewer.

## 3. Rules that live in Stage 1

1. Work order rule overlap (spec 6.3): `WorkOrderRule.clean()` raises `ValidationError` when
   another rule has the same site, subsystem and frequency, intersecting date ranges (NULL
   valid_to = open) and intersecting scopes. Scopes intersect when either is empty (whole
   site), or they share a building, except that two rules scoped to the same single building
   with different non-blank `scope_level` do not intersect. Also refused by `clean()`:
   `scope_level` set without exactly one building; `fixed_per_round` without `fixed_amount`.
   Admin saves call `clean()` (Django default). Property tests (Hypothesis) for the overlap.
2. Audit (spec 2): every create, update and delete of any model in core and the modules except
   `AuditEntry` and `HelpTopic` writes one `AuditEntry` (signals), with `before` NULL on
   create, `after` NULL on delete, field values as JSON, and `user` from the request when
   there is one (middleware), else NULL.
3. Asset refs: issued on first save when blank, never reused even after a delete (a sequence or
   counter, not max()+1).

## 4. Help Mode (spec 12)

- Guide pages, exact file names in `docs/guide/` (one per feature of spec 3; the four reports
  share one page): `contract-builder.md`, `class-library.md`, `work-order-rules.md`,
  `sheet-designer.md`, `round-generator.md`, `return-review.md`, `asset-register.md`,
  `rate-card.md`, `labour-card.md`, `severity-scales.md`, `quote-builder.md`, `reports.md`,
  `help-mode.md`, `user-accounts.md`. First line `# <feature name>`. Features not built yet get
  a short stub with an `## Overview` heading saying which stage brings them. Features built in
  this stage (contract setup, class library, work order rules, severity scales, labour card,
  rate card setup screens, Help Mode itself) get real guide text for the screens you build.
- Anchors: each `## ` heading's anchor is `django.utils.text.slugify(heading text)`. Help key =
  `<page>.<anchor>` (e.g. `work-order-rules.overlapping-rules`).
- `HelpTopic` rows are rebuilt from the guide's headings by `python manage.py sync_help`
  (never edited in the admin).
- `GET /help/<page>/` (login required) renders the page as HTML with `id="<anchor>"` on each
  `h2`; unknown page 404.
- `POST /help/mode/` (login required) toggles the user's `UserProfile.help_mode` and redirects
  back (`next` or the referer).
- Template tag library `help`, tag `{% help_icon "<key>" %}`: when the user's help mode is on,
  renders `<a class="help-icon" data-help-key="<key>" href="/help/<page>/#<anchor>">?</a>`;
  when off, renders nothing. Clicking opens a side panel showing that page at that heading (JS
  loading the href; no CDN, works offline).
- `python manage.py check_help`: exit status 1 and a list of problems when any
  `help_icon` key used in any template has no matching guide heading, or any page above is
  missing; exit 0 otherwise. A pytest test calls it too.
- `GET /setup/` (login required): the setup home. One section per module from the registry
  (section 5), each with its menu links and a `help_icon` for that section; plus the core
  setup sections (clients and contracts, sites and locations, assets, severity scales). The
  profile menu on every page has the Help Mode toggle.

## 5. Module registry (spec 11a.7)

Each module's AppConfig has `sara_module = {"name": <feature name>, "menu": [(label, url
name or path), ...], "help_pages": [<guide page>, ...], "report_providers": [],
"exception_providers": []}`. `sara.core.registry.modules()` returns them in INSTALLED_APPS
order; `/setup/` and the Help Mode index are built from it. Core imports no module: the
registry discovers modules through the app registry, not imports.

## 6. Demo generator and golden files (spec 11, 11b.3)

- The generator lives in `sara/demo/` (it needs module data, and core may not import modules).
  It uses core models and the modules' `api.py` only (add the api functions it needs, each with
  an interface test per spec 11b.2). Nothing imports `sara.demo`.
- `python manage.py sara_demo --seed N` creates one fictional client and contract with:
  2 sites; at least 3 locations per site over at least 2 buildings; 3 of the shipped
  subsystems; at least 2 asset classes per subsystem, at least one with
  `rate_variant_required`; a task list for every (class, frequency) the contract uses, with
  frequencies 6M and 12M at least; at least 20 active assets per site with unique asset refs;
  a service `RateLine` for every (class, frequency, variant) in use; work order rules covering
  every (site, subsystem, frequency) in use with no overlaps and at least one `fixed_per_round`
  rule and one `per_asset` rule; one location-scoped rule; a contract severity scale copied
  from a preset; a labour class with at least 2 roles and one `ContractLabourRate`.
- Names are obviously fictional. Never a real site, company or person.
- Re-running with the same seed changes nothing (no duplicates; same counts). `--reset`
  removes the demo client and everything under it first.
- `python manage.py sara_demo_dump` prints the demo data as JSON with sorted keys and no ids
  or timestamps (natural keys: codes, asset refs, names), stable across runs and databases.
- Golden test: `tests/golden/demo_seed1.json` holds that dump for `--seed 1`; a pytest test
  regenerates and compares. `pytest --update-golden` rewrites golden files instead of failing.
  Any later change to a golden file is reported to Caleb (spec 11b.3).

## 7. Checks (spec 11b) and enforcement (spec 11a.8)

- `.importlinter` contracts implementing spec 11a.4-11a.5: core imports no module; a module
  imports another module only through its `api` or `events`, and only along the allowed
  dependencies of 11a.5 (rounds -> class_library; returns -> rounds, work_order_rules; quotes
  -> pricing; reports -> any module's api/events); rounds and returns import nothing from
  pricing, quotes or reports; `sara.demo` imports only core and modules' api/events, and core
  and the modules never import `sara.demo`.
- `make check` runs, and fails on the first failure of: `lint-imports`, `python manage.py
  check`, `python manage.py makemigrations --check --dry-run`, `python manage.py check_help`,
  `pytest` with coverage, and a per-module coverage gate (`core` and each module with code
  >= 85% line coverage; a script in the repo reads the coverage data). Uses `.venv/bin/` tools.
- A pytest test proves the boundary: it writes a throwaway module file that imports another
  module's `models` directly, runs `lint-imports`, asserts failure, and removes the file.
- `.github/workflows/check.yml`: on push and pull request, Python 3.14, a Postgres 17
  service, installs `requirements-dev.txt`, runs `make check` with `DATABASE_URL` set.

## 8. Acceptance (spec 13 stage 1)

1. `make check` green on a clean clone, with a fresh database.
2. After `python manage.py migrate` and `python manage.py sara_demo --seed 1`, a coordinator
   can see and edit the client, 2 sites, 3 subsystems, classes, task lists, rates and WO rules
   in the admin, set up without code.
3. Help Mode on, `/setup/` shows help icons whose links open the right guide heading.
4. Saving an overlapping WO rule in the admin is refused with a message naming the clash.
5. Guide pages drafted for the stage's screens (Caleb reviews them).

## 9. Report and record

- Commits on `stage-1-skeleton`, small, `stage 1: <item> - <what>`.
- Stage page `projects/sara/stage-1` (project-record): plan, decisions, deviations, questions.
- Final message to Caleb: branch and last commit; `make check` output summary (tests passed,
  per-module coverage); anything not done and why; questions with your options.
