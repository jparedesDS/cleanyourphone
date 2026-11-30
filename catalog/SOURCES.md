# How `packages.json` is sourced

`catalog/packages.json` lists preinstalled Android packages across brands, with plain en/es text and
a risk word. `cleanyourphone common` shows only `low` entries to a person; `care` and `expert` are for
an agent, which must ask about each one.

## Where entries come from

1. **Our profiles.** `python scripts/seed_packages.py` lists every package in a profile's `ask` or
   `disable` list, with the profiles that mention it. That list is a starting point only.
   - A `verification: device` profile is our own test on a real phone. It counts as evidence for
     `low`.
   - A `verification: documented` profile proves that a package exists on that firmware. It is
     **not** evidence that turning it off is harmless.
   - The generic reference profile is never cited.
2. **Vendor and store pages.** A Google Play listing or a phone maker's help page that describes the
   app. These show what the app is; we decide the risk.
3. **Press articles** that describe a preload, for example Xataka on Xiaomi preloads or 9to5Google
   on the Meta preloads.
4. **The BAYTON system app database** (`sysapps.bayton.org`) device pages, which show that a package
   ships on a given Tecno, Infinix, itel, Oppo, Honor or vivo phone. A device page alone is
   existence evidence, like a documented profile; entries backed only by it are `care` or `expert`.

Every `https://` source was opened and returned HTTP 200 when the entry was written. Do not add a URL
you have not opened.

## Licence and wording

Every name, `what`, `breaks` and `alternative` is written from scratch for this project (MIT).
Do **not** copy text or risk ratings from UAD-ng (GPL-3.0), android-debloat-list (AGPL-3.0) or Canta
(LGPL); do not open their lists while writing entries. No CleanYourTV text is used at present; if
some is, credit CleanYourTV (MIT) here.

Spanish text is neutral Spanish with correct accents, written for a non-technical reader.

## Risk rules

- **`low`**: a typical person loses nothing they use, or loses only that app; turning it back on
  fixes everything. It needs both:
  - a source that describes it as a separate app or service (a vendor, store or press page, or one
    of our `device` profiles); and
  - no profile `never` hit and no other entry's `depends_on` hit (`validate` checks both).
- **`care`**: a feature the person may use stops working, such as backup, alarms, a gallery, find my
  phone, a carrier feature or an accessibility tool.
- **`expert`**: it can break something non-obvious, such as a system service, a vendor framework,
  updates, location or sync.
- **When unsure, choose `care`.** The evidence bar wins over the size of the catalog.
- `breaks` always says what the person loses.

## Brands

`brands` uses `catalog.BRANDS` (xiaomi, samsung, oplus, motorola, transsion, huawei, vivo, google,
other) or `any`.

- `any` is only for cross-vendor preloads: Google apps, carrier apps and third-party apps such as
  Facebook, Netflix or Spotify. A vendor framework (`com.miui.`, `com.samsung.`, `com.oplus.`,
  `com.hihonor.` and so on) is never `any`; the tests enforce this.
- `low` applies only to the entry's own brands.
- Honor packages (`com.hihonor.*`) use the `huawei` key, as `catalog.brand_key` maps Honor there.

## Overlap with `ads.json`

A package may appear in both files only when it is `low` here; the `ads.json` name wins for display.
An `ads.json` package without `low` evidence is left out of `packages.json`.
