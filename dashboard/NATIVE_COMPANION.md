# Native Companion service (scope v1)

The primary PureStudio workspace can grant the paired Mac Native Companion a separate, loopback-only service credential. It is not a browser cookie, staff account, remote endpoint, or permission to access arbitrary local routes.

From the same trusted Mac OS owner account, run:

```sh
python -m dashboard.governance native-enable --confirm
```

This rotates a random 32-byte token, writes only its SHA-256 digest to the existing protected team-access database, and writes the local token to `~/.pure-studio/suite-auth.json` (owner-only mode 0600; parent directory 0700). The token is never printed. Restart the dashboard if it was already running old code. The Companion must attach the token solely to its fixed loopback PureStudio requests and preserve the existing origin requirement on POST.

Revoke it with `python -m dashboard.governance native-disable`. Browser sessions and their role permissions are unaffected. A disabled owner, missing/invalid credential, cross-site origin, non-loopback source, encoded route alias, or out-of-scope method/path fails closed. The current owner is recorded in the existing tamper-evident activity log, marked Native, without headers, URLs from request input, query strings, bodies or token values.

The reviewed allowlist is in `dashboard/native_scope.py`. Further user-facing capabilities require review and explicit scope additions. Authentication, governance, private audit, raw credential and arbitrary file/URL routes are excluded.
