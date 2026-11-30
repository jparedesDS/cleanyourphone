# Only ads and spam

Open this file from Step 5 of `SKILL.md` when the person says yes to "we can remove only the ads and
spam". It is the low-risk path: it works on any phone, with or without a device profile, and it is a
checklist the person reviews, never an automatic apply. Every Rule in `SKILL.md` still applies.

## Run it

```bash
cleanyourphone ads --json             # add --lang es when you speak Spanish with the person
```

The JSON is `{"brand", "sdk", "silence_supported", "rows": [...], "guides": [...]}`. Each row is
`{"package", "kind", "action", "name", "what", "breaks"}`; `name`, `what` and `breaks` are already
in the `--lang` language. The CLI has already left out protected packages, the apps that hold the
dialer, SMS, Home or emergency role, the current keyboard, alarm apps for silencing, anything the
phone's profile marks `never`, and anything `bisect` found to be needed. Do not add rows of your own.

## Relay the rows: one checklist

Send one message with every row, in plain words, then one question:

- `name`: what to call the app. The package name can go at the end in small print, or not at all.
- `what`: what the app is, in one line.
- `breaks`: what stops working. Say it as it is; "Nothing you use" is a fine answer.
- `action`: say "turn off" for `disable` and "turn off its notifications" for `silence`. On Android
  8 to 12 (`silence_supported` is false) a `silence` row is a step the person does on the phone: say
  "you do this on the phone" ("lo haces tú en el teléfono").

Then ask: "Untick anything you use. Shall I go ahead with the rest?" Wait for the answer. If they
ask about one row, answer it and ask again; do not move on with a half-reviewed list. If they are
unsure about a row, untick it: unknown means keep. Only the rows still ticked go to Step 6. No
rows: say the phone has no known ad sources from this list, then offer the brand guide below or
Private DNS (`references/dns.md`).

Example in Spanish (one message):

> Encontré estas fuentes de anuncios. Desmarca lo que uses:
> 1. Anuncios del sistema MIUI: pone anuncios dentro de las apps de Xiaomi. Deja de funcionar: nada
>    que uses. (desactivar)
> 2. Mi Video: el reproductor de vídeo de Xiaomi; envía vídeos sugeridos y ofertas. Deja de funcionar:
>    nada, los vídeos se siguen viendo sin sus avisos. (quitar sus avisos; en Android 12 o anterior lo
>    haces tú en el teléfono y yo te abro la pantalla)
>
> Si no estás seguro de alguna, desmárcala. ¿Sigo con el resto?

## Silence or disable

- `disable` rows: `cleanyourphone disable <package> ...` in Step 6, at most 5 per batch, then
  `verify`. The app is turned off; `enable` or `restore` turns it back on.
- `silence` rows keep the app working and only turn off its notifications. On Android 13 or newer
  (`silence_supported` is true): `cleanyourphone silence <package> ...`, at most 5 per batch, then
  `verify`. Undo: `cleanyourphone unsilence <package>`; `restore` turns them back on too.
- On Android 12 or older (`silence_supported` is false) there is no permission the CLI can change, and
  `silence` stops with `silence_unsupported`. Each silence row becomes an "open this screen on your
  phone" step: say "I'll open the notification settings of <name> on your phone. Switch off its
  notifications and tell me when it's done.", run `cleanyourphone ads open <package> --notifications`,
  wait for "done". Nothing is recorded and there is nothing to verify: `restore` cannot undo it. In
  the Step 7 report list these apart as "undo by hand: turn notifications back on in that app's
  settings", and never say `restore` covers them.
- `SKIP <package>: nothing to silence` means that app never asked to send notifications. Not a
  failure: note it and go on.

## The only app store

A brand app store (`kind` `store`) that can install apps comes as `disable` only when Google Play is
enabled, and as `silence` when it is not (theme stores and some others always come as `silence`).
Never change a row's action yourself. On a phone without Google Play the brand store is the only
way to install and update apps: only silence it, never disable it, even if the person asks to
"remove everything". Say why.

## Brand guides

`guides` holds what the CLI cannot change: in-app "recommendations" switches, ad-service
permissions, home screen pages. Each guide is `{"brand", "title", "steps": [...], "open": [...]}`.

- Give the steps one per message, in the person's words, and wait for "done" each time. Say the
  names may differ a little by version.
- For each `open` item, offer to open the screen for them: `cleanyourphone ads open <package>` (the
  app's info screen) or `cleanyourphone ads open <package> --notifications` (its notification
  screen) when `screen` is `notifications`. It only opens a screen on the phone; it changes nothing
  and records nothing. Tell the person what to switch off **before** you run it.
- Guides are optional. Do them after Step 6 has passed `verify`, or skip them if the person is tired.

## When an app was needed

If something stops working after this path, it is in `references/recovery.md`: re-enable the batch,
or let `cleanyourphone bisect start` find which change did it. A package found that way is never
offered again by `ads`.
