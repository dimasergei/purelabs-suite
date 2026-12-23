# Native Companion service (scopes v1 and v2)

The primary PureStudio workspace can grant the paired Mac Native Companion a separate, loopback-only service credential. It is not a browser cookie, staff account, remote endpoint, or permission to access arbitrary local routes.

From the same trusted Mac OS owner account, run:

```sh
python -m dashboard.governance native-enable --confirm
```

This rotates a random 32-byte token, writes only its SHA-256 digest to the existing protected team-access database, and writes the local token to `~/.pure-studio/suite-auth.json` (owner-only mode 0600; parent directory 0700). The token is never printed. Restart the dashboard if it was already running old code. The Companion must attach the token solely to its fixed loopback PureStudio requests and preserve the existing origin requirement on POST.

Revoke it with `python -m dashboard.governance native-disable`. Browser sessions and their role permissions are unaffected. A disabled owner, missing/invalid credential, cross-site origin, non-loopback source, encoded route alias, or out-of-scope method/path fails closed. The current owner is recorded in the existing tamper-evident activity log, marked Native, without headers, URLs from request input, query strings, bodies or token values.

The reviewed allowlist is in `dashboard/native_scope.py`. Further user-facing capabilities require review and explicit scope additions. Authentication, governance, private audit, raw credential and arbitrary file/URL routes are excluded.

## Reviewed workflow scope (v2)

Existing v1 grants are unchanged on update. The trusted OS owner must explicitly upgrade the local grant after installing the matching Companion release:

```sh
python -m dashboard.governance native-enable --confirm --scope 2
```

The upgrade rotates the token and revokes v1. `native-disable` revokes both versions; running `native-enable --confirm --scope 1` replaces v2 with the narrow grant. V2 includes exactly the 140 reviewed named API operations from PURE's companion manifest (31c5b498) plus the existing report/audit routes and schema request. Authentication, governance, credential configuration, arbitrary file transfer, private audit, and unreviewed operations stay excluded. Consequential requests continue to require the Companion's one-use exact-payload owner review, local VPN and existing provider checks; granting v2 alone does not approve an action.
