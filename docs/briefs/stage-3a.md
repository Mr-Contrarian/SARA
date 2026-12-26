# Stage 3a brief: the app shell (navigation, look, roles, list and record screens)

Agreed by Caleb 2026-12-26 (hybrid navigation, adjustable text size, "yes to everything").
Written by Wintermute from `docs/spec-v1.md`. Read first, in full: spec sections 2, 3, 11a,
11b, 11c and 12, the Stage 2 brief section 5 (round screens), and open
`docs/design/shell-mockup.html` in a browser (it is the visual reference of 11c rule 9). Where
this brief and the spec disagree, stop that item and ask Caleb.

Branch: `stage-3a-shell` from `main` (68c3c1b). Never commit to `main`, never push. Budget: about
5 hours. Report when `make check` is green or when blocked.

Stage 3 is split in two. This stage (3a) builds the shell of 11c and moves the existing round
screens into it. Stage 3b builds Return Review (section 9) on top of it. No workbook, import or
model behaviour changes here, so the golden files must not change. The grader drives every
screen through the Django test client and reads the HTML, so the names, URLs, CSS classes,
`data-` attributes and messages below are exact.

## 1. Scope and placement

- Shell code lives in core: `sara/core/` (`registry.py`, `shell.py`, `screens.py`, `roles.py`,
  `views.py`, templates under `sara/core/templates/sara/`, `sara/core/static/core/`). The round
  screens stay in `sara/modules/rounds/` and use only core and the modules' `api.py` files, as
  today.
- No new packages. No internet-loaded scripts, fonts, images or stylesheets (11c rule 1).
- The Django admin keeps its own look and stays reachable; setup screens stay there until
  stage 4b. Shell menu entries may point into the admin until then.
- `tests/golden/*` must not change.

## 2. Roles (spec 2, feature 14)

`sara/core/roles.py` defines three Django groups, kept in step by `sync_roles()`, which runs on
every `post_migrate` (connected in `CoreConfig.ready`) and is idempotent. "SARA models" means
every model whose app label is `core` or whose module path starts with `sara.modules.`.

1. `Viewer`: the `view_<model>` permission of every SARA model except `core.AuditEntry`.
2. `Coordinator`: everything `Viewer` has, plus `add_`, `change_` and `delete_` of every SARA
   model except these admin-only models: `core.ClassGroup`, `core.AssetClass`, `core.Field`,
   `core.ValueListGroup`, `core.ValueList`, `core.ValueListItem`, `core.AuditEntry`,
   `core.HelpTopic`, `core.UserProfile`.
3. `Admin`: every permission of every SARA model except `add_`, `change_` and `delete_` of
   `core.AuditEntry` and `core.HelpTopic`; plus `auth.view_user`, `auth.add_user`,
   `auth.change_user`, `auth.view_group`.

`sync_roles()` sets each group's permissions to exactly that set (it removes extras). Users get
a role by being in the group; a superuser passes every check. The guide page `user-accounts.md`
gains `## Roles` describing the three roles in Caleb's words from spec 2.

## 3. The registry (spec 11a rule 7, 11c rule 2)

### 3.1 Menu entries

A module's `sara_module["menu"]` becomes a list of dicts:

    {"section": "rounds", "label": "Rounds", "url": "rounds:round_list", "perm": "core.view_round"}

- `section`: one of `setup`, `contracts`, `rounds`, `returns`, `quotes`, `reports`, `admin`.
- `url`: a URL name (reversed) or a path starting with `/`.
- `perm`: a Django permission string, or `"superuser"` (superusers only).
- An entry with an unknown section, a URL name that does not reverse, or a missing key is a
  Django system check error `sara.E001` with the message
  `Menu entry '<label>' of <module name>: <problem>.` where problem is one of
  `unknown section '<section>'`, `URL '<url>' does not resolve`, `missing '<key>'`.

Core declares its own entries in `sara/core/shell.py` as `CORE_MENU` (same dict form). The
`CORE_SECTIONS` of `views.py` and the `/setup/` page go; `/setup/` redirects to `/` (302).

`registry.menu(user)` returns the visible entries as a list of
`{"key", "name", "entries": [{"label", "url", "admin"}]}` in the fixed section order of 11c, one
item per section with at least one visible entry. Within a section: core's entries first, then
each module's in `INSTALLED_APPS` order, each in its declared order. `url` is the resolved path.
`admin` is true when the path starts with `/admin/`. An entry is visible when
`user.has_perm(perm)` (or `user.is_superuser` for `"superuser"`).

### 3.2 The entries for this stage (exact; order within each list as written)

- core:
  - setup: Manufacturers (`admin:core_manufacturer_changelist`, `core.view_manufacturer`);
    Severity scales (`admin:core_severityscale_changelist`, `core.view_severityscale`);
    Technicians (`admin:core_technician_changelist`, `core.view_technician`).
  - contracts: Clients (`admin:core_client_changelist`, `core.view_client`); Contracts
    (`admin:core_contract_changelist`, `core.view_contract`); Sites
    (`admin:core_site_changelist`, `core.view_site`); Locations
    (`admin:core_location_changelist`, `core.view_location`); Assets
    (`admin:core_asset_changelist`, `core.view_asset`).
  - admin: Users (`admin:auth_user_changelist`, `auth.view_user`); Audit log
    (`admin:core_auditentry_changelist`, `core.view_auditentry`); System administration
    (`admin:index`, `superuser`).
- class_library, section setup: Class tree (`admin:core_classgroup_changelist`,
  `core.view_classgroup`); Asset classes (`admin:core_assetclass_changelist`,
  `core.view_assetclass`); Fields (`admin:core_field_changelist`, `core.view_field`); Value lists
  (`admin:core_valuelist_changelist`, `core.view_valuelist`); Frequencies
  (`admin:core_frequency_changelist`, `core.view_frequency`); Task lists
  (`admin:class_library_tasklist_changelist`, `class_library.view_tasklist`).
- work_order_rules, section contracts: Work order rules
  (`admin:work_order_rules_workorderrule_changelist`, `work_order_rules.view_workorderrule`).
- rounds: section contracts: Sheet templates (`admin:rounds_sheettemplate_changelist`,
  `rounds.view_sheettemplate`); section rounds: Rounds (`rounds:round_list`, `core.view_round`),
  Workbook copies (`admin:rounds_workbookcopy_changelist`, `rounds.view_workbookcopy`).
- returns, section returns: Returns (`admin:returns_return_changelist`, `returns.view_return`);
  Round results (`admin:returns_roundresult_changelist`, `returns.view_roundresult`).
- pricing: section setup: Labour classes, Labour roles, Work types; section contracts: Rate
  lines, Contract labour rates (their admin changelists, `pricing.view_<model>`). The rule
  (Caleb, 2026-12-26): Setup holds what the company builds once (catalogues); Contracts holds
  what belongs to one customer (sites, assets, rules, templates and that contract's prices).
- quotes, section quotes: Quotes (`admin:quotes_quote_changelist`, `quotes.view_quote`).
- reports: no entries yet (so the Reports section is hidden).

### 3.3 "Needs you" providers (11c rule 5)

`sara_module["needs_you"]` is a list of dotted paths to functions `f(user) -> list[dict]`, each
dict `{"kind", "label", "url"}`, kind one of `review`, `suggest`, `due`, `draft`. Core has its own
list in `shell.CORE_NEEDS_YOU`. `registry.needs_you(user)` calls core's providers, then each
module's in `INSTALLED_APPS` order, and concatenates the results in that order. A provider that
raises is logged (logger `sara.shell`) and skipped; the page still renders.

Providers in this stage:

1. core, `suggested parents` (only if the user has `core.change_asset`): N = the number of
   active assets with no parent for which `containers.suggest_parents` returns at least one
   container. If N > 0, one item: kind `suggest`, label
   `<N> asset(s) have a suggested parent container`, url the admin asset changelist.
2. rounds, `copies out` (only with `core.view_round`): for each round with status `issued`
   that has copies with status `issued`, ordered by `planned_end` (blank last), then site code,
   then period label: kind `due`, label `<site code> <period label>: <k> of <n> copies not
   returned` (k issued copies, n copies that are not `void`), plus ` (due <planned_end ISO>)`
   when `planned_end` is set; url the round page.
3. rounds, `not allocated` (only with `core.view_round`): for each round with status `planned`
   and no copies, ordered by site code then period label: kind `draft`, label
   `<site code> <period label> is not allocated yet`, url the round page.

## 4. The layout (`sara/core/templates/sara/base.html`, 11c rules 1, 5, 6)

Every shell page extends `sara/base.html`. Exact structure (other markup is free):

- `<body>` has the classes `ts-s`, `ts-m` or `ts-l` (the user's text size) and `density-compact`
  when the user chose Compact. Anonymous pages use `ts-m`.
- `<header class="shell-header">` holds the product name `SARA`, the company name
  `settings.SARA_COMPANY_NAME` (from the environment variable `SARA_COMPANY_NAME`, default empty;
  the element is left out when empty) in `<span class="shell-company">`, and the user menu
  `<div class="shell-user">` with: the Help Mode toggle (the existing form), a preferences form
  (section 4.2), and sign out.
- `<nav class="shell-rail">` (signed-in pages only) holds a Home link `<a data-nav="home"
  href="/">` and one `<a data-section="<key>" href="/s/<key>/">` per section returned by
  `registry.menu(user)`, in that order, each with an inline SVG icon and its name as `title` and
  visually hidden text. The rail link of the section the current page belongs to has the class
  `active` (the section of a page is the section of the first menu entry whose path is a prefix
  of the request path; Home has `data-nav="home"` active instead).
- One `<div class="shell-flyout" data-section="<key>" hidden>` per rail section, holding an
  `<h2>` with the section name and one `<a>` per entry (label, `href` the entry path). An entry
  with `admin` true carries `<span class="tag">admin</span>`. A small script
  (`core/static/core/shell.js`) intercepts a click on a rail link and opens its flyout instead,
  and closes it on a second click, on Escape and on a click outside. Without the script the
  rail link simply opens the section page.
- `<main id="page">` holds the page. `<footer class="shell-footer">` shows `SARA <version>`,
  where `<version>` is `sara.__version__`, which this stage sets to `"0.3.0"`.
- The help side panel stays as it is.

### 4.1 The stylesheet (11c rule 6)

`sara/core/static/core/sara.css` is rewritten. Its `:root` block defines exactly these custom
properties with these values (more may be added):

    --accent: #0e7c7b;  --amber: #b86e00;  --red: #b3261e;  --green: #2e7d32;
    --ink: #16202a;  --muted: #6b7a88;  --line: #d9e0e6;  --bg: #f3f5f7;  --surface: #ffffff;
    --head: #1d2a35;  --rail: #17222c;

and `font-family: "Segoe UI", -apple-system, "Helvetica Neue", Arial, sans-serif`. The body
font size is 13px, 14px and 16px for `ts-s`, `ts-m` and `ts-l`, and every other size in the
stylesheet is in `em` or `rem` (or derived from them), so the whole page scales. No colour
appears anywhere outside `sara.css`: templates contain no `<style>` element and no `style=`
attribute. No file under `sara/**/templates/` or `sara/**/static/` contains `http://`,
`https://`, `//fonts.` or `@import`. The look follows the mock-up; you may copy its CSS.

Status badges: `<span class="badge badge-<tone>">`, tone one of `neutral`, `accent`,
`attention`, `done`, `error`. Round status → tone: planned neutral, issued accent, returned
attention, approved done, closed neutral. Copy status → tone: issued accent, returned attention,
imported done, void neutral.

### 4.2 Preferences (11c rule 6)

`UserProfile` gains `text_size` (`s`, `m`, `l`; default `m`) and `density` (`comfortable`,
`compact`; default `comfortable`), with a migration. `POST /prefs/` (name `prefs`) with
`text_size` and/or `density` saves them and redirects to `next` (same safe-redirect rule as the
Help Mode toggle; fallback `/`). An invalid value is ignored (the other is still saved). The user
menu's form offers both as radio buttons.

## 5. Home and section pages (11c rule 5)

- `/` (name `home`): login required. `LOGIN_REDIRECT_URL` becomes `/`. The page has
  `<h1>Home</h1>`, then `<section class="home-sections">` with one
  `<a class="section-tile" data-section="<key>" href="/s/<key>/">` per section of
  `registry.menu(user)`, each holding the section name and its purpose line, then
  `<section class="needs-you">` with `<h2>Needs you</h2>` and one
  `<a class="needs-item" data-kind="<kind>" href="<url>">` per `registry.needs_you(user)` item,
  in order, holding a badge (kind → tone: review attention, suggest attention, due accent, draft
  neutral) and the label. With no items it shows `Nothing waiting.`
- Purpose lines (exact): setup `Your asset model: class tree, fields, value lists.`; contracts
  `Clients, sites, work order rules and rates.`; rounds `Plan service rounds and issue
  workbooks.`; returns `Check returned workbooks before they update the register.`; quotes
  `Defect quotes from failed results.`; reports `Register, assurance, defects and billing.`;
  admin `Users, permissions and the audit trail.`
- `/s/<key>/` (name `section`): `<h1>` the section name, then one
  `<a class="section-entry" href="<path>">` per visible entry. A section the user cannot see, or
  an unknown key, is 404.

## 6. Screens (`sara/core/screens.py`, 11c rules 7 and 8)

Screens are declared, not hand-written:

    Column(key, label, numeric=False)
    ListScreen(key, title, help_key, columns, default_columns)
    Panel(key, title, template, required=False, help_key="")
    RecordScreen(key, panels)
    register(screen); get(key) -> screen; registered() -> list of screens in registration order

`register` refuses (ValueError) a duplicate key, a `default_columns` key that is not a column,
and a `ListScreen` whose `default_columns` does not start with its first column.

### 6.1 List screens

`screens.render_list(request, screen, rows, filters_html="", actions=[])` renders
`sara/list.html`: breadcrumb, `<h1>` title and help icon, the actions top right, the filters, the
column chooser, and `<table class="grid" data-screen="<key>">` whose `<th data-col="<key>">`
cells follow the user's columns. Each row is a dict of column key → display text (or HTML marked
safe by the view) plus `url`; each `<tr>` carries `data-href="<url>"` and its first cell links
to the url. Numeric columns have the class `num`.

The user's columns: `core.GridPreference(user, screen_key, columns)` (JSON list; unique per user
and screen), with a migration. `POST /prefs/columns/<screen_key>/` (name `grid_columns`) with
`columns` = comma-separated keys in the wanted order saves it: unknown keys and repeats are
dropped, the screen's first column is put first if missing, and an empty result deletes the
preference (back to the defaults). Unknown screen key: 404. Redirects to `next` (safe) or `/`.
The column chooser is a `<form class="column-chooser">` posting there, listing every column with
a checkbox and its position, so it works without the script; the script may add dragging.

### 6.2 Record screens

`screens.render_record(request, screen, context, title, badge=None, actions=[], crumbs=[])`
renders `sara/record.html`: breadcrumb, `<h1>` title with the badge, the actions top right, a
jump list `<nav class="record-jump">` with one `<a href="#panel-<key>">` per panel, and the
panels in declared order, each `<section class="panel" id="panel-<key>" data-panel="<key>">`
with an `<h2>` title (and help icon), rendering its template with `context`. A required panel
also carries `data-required="1"`. In v1 the layout is fixed (no personalising of panels).

An action is `{"label", "url", "method": "get"|"post", "primary": bool}`; a post action is a
form with the CSRF token.

## 7. The round screens in the shell (`sara/modules/rounds/`)

The URLs and names of Stage 2 stay (`rounds:round_list`, `rounds:round_detail`,
`rounds:allocate`, `rounds:generate`, `rounds:download`). All need login.

Permissions: list, round page and download need `core.view_round`; allocate (GET and POST) and
generate need `rounds.change_workbookcopy`. Missing permission: 403. A Viewer sees the round
page without the Allocate and Generate actions.

### 7.1 Rounds list: `ListScreen("rounds.rounds", "Rounds", "round-generator.overview", ...)`

Columns (key, label): `round` Round (`<site code> <period label>`), `site` Site (site name),
`client` Client (client name), `frequencies` Frequencies (codes by months, joined `, `),
`copies` Copies (number of copies that are not void; numeric), `assets` Assets (distinct assets
in those copies; numeric), `due` Due back (`planned_end` ISO or blank), `status` Status (badge).
Defaults: `round, site, frequencies, copies, due, status`. Rows sorted by site code, then period
label.

Filters (a GET form): `q` (case-insensitive substring of site code, site name, period label or
client name) and `status` = `open` (default: planned, issued, returned, approved), `all`, or one
round status. With no rows: `No rounds match.`

### 7.2 Round page: `RecordScreen("rounds.round", ...)`

Title `<site code> <period label>`, badge the round status, breadcrumb Home › Rounds › title.
Actions: Allocate (get, to the allocate page) and Generate workbooks (post, primary), only with
`rounds.change_workbookcopy`. Panels in this order:

1. `summary` Summary, required: a lifecycle strip `<ol class="lifecycle">` with one `<li>` per
   round status in order Planned, Issued, Returned, Approved, Closed; statuses before the
   current one have class `done`, the current one `now`. Then site, client, contract, period,
   frequencies, planned start and planned end.
2. `copies` Workbook copies: one row per copy in copy-number order: copy number, technicians
   (initials sorted, joined `, `), covers (section 7.3), assets, version, status badge, and a
   Download link when generated (`not generated` otherwise). With no copies:
   `No copies yet. Allocate the assets first.`
3. `allocation` Allocation: `Split by <how>` for the round's copies and the count of the site's
   active assets in no copy: `Unallocated: <n> asset(s)`.
4. `history` History: audit entries for this round and its workbook copies, newest first, at
   most 50: time (`YYYY-MM-DD HH:MM`, local time), user (or `system`), action, model label.
   Shown to anyone who can see the round.

Messages (success and error) from allocate and generate show above the panels, as today.

### 7.3 Covers text

From a copy's `allocation`: `all` → `All assets`; `subsystem` → `Subsystem: <values joined ", ">`;
`level1` → `<site level 1 name>: <values joined ", ">`; `assets` → `<n> asset ref(s)`. The Split
by text is the same rule without the values (`All assets`, `Subsystem`, the level 1 name,
`Asset refs`); with copies split different ways, `Mixed`.

### 7.4 Allocate page

The form of Stage 2 inside the shell (same field names and behaviour, styled with the shell's
classes), breadcrumb Home › Rounds › round › Allocate.

## 8. Login and errors

- The login page uses the shell look without the rail: header with `SARA`, a centred form.
- 403 and 404 render `sara/403.html` and `sara/404.html` in the shell (with the rail when signed
  in), with `<h1>No access</h1>` and `<h1>Not found</h1>`.

## 9. Help (spec 12)

- New guide page `docs/guide/getting-around.md` (title `# Getting around`), added to
  `GUIDE_PAGES`, at least 400 words, with exactly these `##` headings in this order: Overview,
  Menu and Home, Needs you, Lists and columns, Record screens, Text size and density, Roles.
- Help icons (keys exact): Home sections `getting-around.menu-and-home`; Needs you
  `getting-around.needs-you`; column chooser `getting-around.lists-and-columns`; preferences
  form `getting-around.text-size-and-density`; round page panels: summary
  `round-generator.overview`, copies `round-generator.copies`, allocation
  `round-generator.allocating-assets`, history `getting-around.record-screens`.
- `check_help` stays green.

## 10. Tests you must add

1. Roles: the three groups' permission sets exactly as section 2, idempotence, extras removed.
2. Registry: section order, entry order across core and modules, permission filtering,
   superuser entries, each `sara.E001` problem.
3. A test module (in the test settings only) that declares a menu entry in section `reports`
   makes the Reports section appear with its entry, without editing core or any module.
4. Needs you: each provider's items and order, a raising provider is skipped.
5. Layout: body classes for each preference, rail sections per role, active section, flyouts,
   footer version, company name present and absent.
6. Static scan: no `<style>`, `style=`, external URLs or `@import` under templates and static.
7. Screens: `register` refusals; grid preferences (save, unknown keys, repeats, first column,
   reset, unknown screen 404); record rendering order and `data-required`.
8. Round screens: list columns, filters and sort; round page panels, lifecycle, covers, split
   text, unallocated count, history; Viewer gets no actions and 403 on POST; Coordinator can
   allocate and generate; anonymous users are sent to the login page.

## 11. Acceptance

1. `make check` is green, with every module at 85% coverage or more; import-linter contracts
   unchanged; golden files unchanged.
2. Signed in as a Coordinator on the demo, Home shows five sections (setup, contracts, rounds,
   returns, quotes; admin and reports have no entry a Coordinator can see) and the demo's
   "Needs you" items; every rail link opens its flyout; Rounds → 2027-H1 shows
   the four panels; Generate works from the shell.
3. Caleb opens the shell in a browser and compares it with the mock-up. This is his manual
   check, not yours to claim.

## 12. Report and record

- Commit on `stage-3a-shell`, with messages of the form `stage 3a: <item> - <what>`.
- Stage page `projects/sara/stage-3a` (project-record): plan, decisions, deviations, questions.
- Final message:
  - the branch and its last commit
  - the `make check` summary (tests, per-module coverage)
  - confirmation that the golden files are unchanged
  - anything not done and why
  - questions, with your options
