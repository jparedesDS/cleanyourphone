# Optional: ad-blocking Private DNS

Open this file from Step 7 of `SKILL.md`, only if the person wants fewer ads and only after the
debloat is stable and verified. It changes one phone setting and is fully reversible.

## Ask first (one question per message)

- Do they use a VPN? Private DNS can coexist with some VPNs, but not all.
- Does their router already block ads (Pi-hole, AdGuard Home, NextDNS)? Private DNS goes around the
  router's DNS, so those rules stop applying. In that case keep the router and skip this.
- Do they use captive portals (hotels, airports)? A strict resolver can break the login page.

Tell them plainly: an ad-blocking resolver blocks many in-app ads and trackers, **not YouTube ads**
(same domain), and it is not a VPN. It does not stop an app from tracking them once it has their
data. The OEM ad-settings checklist is in `docs/ADS.md`.

## With the CLI

```bash
cleanyourphone dns status
cleanyourphone dns providers
cleanyourphone dns set adguard
cleanyourphone dns check
```

`dns set` records the original value before the first change. `dns check` resolves a fresh, random
ad subdomain and a control domain (`--json` returns the result). `cleanyourphone dns restore` puts
back the recorded value; `cleanyourphone dns off` returns to `opportunistic`.

Presets: `adguard` (`dns.adguard-dns.com`), `adguard-family` (`family.adguard-dns.com`),
`controld` (`p2.freedns.controld.com`), `mullvad` (`adblock.dns.mullvad.net`).

## Raw ADB

Record the original values first:

```bash
adb shell settings get global private_dns_mode
adb shell settings get global private_dns_specifier
```

Set:

```bash
adb shell settings put global private_dns_specifier dns.adguard-dns.com
adb shell settings put global private_dns_mode hostname
```

Verify with a fresh ad subdomain and a control domain:

```bash
adb shell settings get global private_dns_mode
adb shell ping -c 1 -W 3 cyp-check.adnxs.com
adb shell ping -c 1 -W 3 wikipedia.org
```

Use a new label on every check (`cyp-check2`, `cyp-check3`…). Reusing a name can read the resolver
cache and show the IP from before the change. `adnxs.com` has a real wildcard, so an unblocked
resolver returns a public IP instead of NXDOMAIN.

- The ad name resolves to a sinkhole (`0.0.0.0`, `::`, `127.0.0.1`, `::1`): the resolver is active.
- It still resolves to a public IP: it is not active.
- The control domain does not resolve: the phone is offline or DNS is misconfigured. Do **not**
  claim ads are blocked. Say "cannot test" and fix the network first.

## Check and undo

Ask the person to open a browser and an app that uses the network. If they fail, restore the exact
values you recorded:

```bash
adb shell settings put global private_dns_specifier <original-specifier>
adb shell settings put global private_dns_mode <original-mode>
```

If the original mode was `opportunistic`, `adb shell settings put global private_dns_mode opportunistic`
is enough. The CLI does this with `cleanyourphone dns restore`. Put the final DNS state in the report.
