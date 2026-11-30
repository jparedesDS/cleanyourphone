# Optional: feedback or a profile request

Only if the person asks. Never send anything automatically.

1. Build a short checklist from `cleanyourphone probe`: brand/model/device, Android and SDK, build,
   fingerprint, profile id, packages touched and the result.
2. Remove serial numbers, IP addresses, IMEI, MAC addresses, account emails and pairing codes.
3. Show the checklist and ask for explicit permission to send it.
4. Save it as `feedback.txt` and preview it (this needs the repository checkout; it sends nothing):

   ```bash
   python scripts/feedback.py --kind profile --checklist-file feedback.txt
   ```

5. If the preview is correct and the person approves, send it:

   ```bash
   python scripts/feedback.py --yes --kind profile --checklist-file feedback.txt
   ```

Without `--yes`, the script prints the payload and sends nothing. It redacts common identifiers
before the preview. Without the repository, the person can post in GitHub Discussions at
<https://github.com/jparedesDS/cleanyourphone/discussions>. The feedback helper is separate from the CLI, which stays
local and makes no network calls. Details: `docs/FEEDBACK.md`.
