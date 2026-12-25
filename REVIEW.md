# Review instructions

Read by Claude's `/code-review` from `main`, on top of [CLAUDE.md](CLAUDE.md), which holds the architecture and the reasons behind it. This is a public Home Assistant integration that other people install through HACS. It writes settings to real heat pumps, and controllers differ in firmware, pages and enabled circuits.

## Important

- A write that can reach the wrong register, page or circuit, or carry the wrong scale. Writes go by the register and page the value was read from, never by keywords in the prop name.
- A write that fails without an error to the user.
- A change of `entity_id`, `unique_id` or device for entities people already have, without a migration. Their history and automations hang on those.
- Two pages that publish the same prop and collide on one entity. Circuits above 0 and all room zones are namespaced; circuit 0 stays bare.
- Something that works only on one controller: a hardcoded register NAME, a page taken for granted, or a login that handles only the old XML page or only the new HTML form.
- More than one connection to the controller at a time, or requests without the pause between them.
- Blocking work in the event loop, a task or session left open after unload, or `async_config_entry_first_refresh()` called from a platform.
- An owner's name, town, address, password or token in the diff. In captured pages blank `SNAZEV2`, `POCASI-NAZEVMESTA` and `POCASICONFIG-LOKALITA`.

Everything else is a nit. Report at most five.

## Check every time

- Entity id, name or device logic changed: it is changed in both places, `XCCEntity` (`sensor`, `binary_sensor`, `button`) and the platforms that extend `CoordinatorEntity` themselves.
- Walk the change through: the first poll at setup, a poll that loses one page, an expired session, a refused password, a reload, and an upgrade from the last release.
- A page answers 404, a block is hidden, or a value is empty: the entity is absent or unknown, never wrong.
- A dict, set or page order decides who owns a prop: the order is the same after every restart.
- A new setting, entity type or write path has an end-to-end test in `tests/test_e2e_*.py` that checks the entity state, the registry or the request that left. A test that holds a pasted copy of the logic, or searches source text, proves nothing: report it.
- `strings.json` changed: `translations/en.json` matches it, and the other languages have the key.
- Something users notice changed: `INTEGRATION_CHANGELOG.md` says so (`CHANGELOG.md` is for the command line tool).
- CLAUDE.md still tells the truth after the change.

## Easy to get wrong here

- Log lines per poll, per entity or per write are DEBUG. INFO is for once per setup.
- Refused credentials are `XCCAuthError`, never recognised by the message text.
- A login page arrives with HTTP 200. Only `_is_login_page` decides what is one.
- Descriptor `min` and `max` are in displayed units; the register may be in W.
- `_BOOL_i` registers become writable switches unless they are pinned as read-only.
- The `name` field in the entity registry belongs to the user.
- `custom_components/xcc/` on `sys.path` hides Python's own `select` module.
- Older supported Home Assistant versions still need the legacy `via_device` link.

If a finding rests on a Home Assistant API being changed or removed, name the release. If you can't, leave the finding out.

## Do not report

- What CI already checks: formatting, lint, syntax, failing tests, hassfest, HACS.
- Copied code in the root tools (`xcc_cli.py`, `xcc_client.py`, `xcc_scraper.py`), and their broken parts listed in CLAUDE.md.
- Captured pages in `tests/sample_data/` and `fresh_tuv_data/`, except for private data.
- A changed version in `manifest.json`, or a missing version bump: releases are a separate step.
- Style or wording.

## Writing a finding

One or two plain sentences: what the user of the integration sees and when, then the fix. The repository is public, so keep anything about the owner's home out of it.
