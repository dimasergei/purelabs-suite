# Team access and separate workspaces

The default dashboard keeps its single-user behavior until you create an owner. Use Terminal in the repository, on the same Mac that serves the dashboard. Keep the dashboard on loopback. All examples use placeholders.

## Start with the owner

```sh
./venv/bin/python -m dashboard.governance setup owner
./venv/bin/python -m dashboard.governance add alex analyst
```

Enter a 15–256 character passphrase at each hidden prompt. Open [Team access](http://localhost:8000/governance). Use `reset alex` from Terminal for a forgotten local passphrase. The owner always signs in locally.

- **People** lets the owner change roles and suspend accounts. An admin can manage analysts and reviewers. Role, password and restriction changes close the affected sessions. A signed-in user can revoke their own other sessions.
- **Permissions** lets the owner block specific capabilities per person, including team administration, SEO decisions, imports, report scheduling, saved downloads and site-audit reads. Blocks persist through role changes. They only narrow the role. These checks govern dashboard requests. Someone able to read reports can still copy the visible data.
- **Identity services** shows the status of each optional integration, directory suspension and subject links. The browser never receives the provisioning credential or the subject identifiers.

## Optional OpenID Connect

Use a trusted provider such as a self-hosted Keycloak realm. Register a public client with the authorization code flow, S256 PKCE, RS256 ID tokens, the `openid` scope and support for `response_mode=fragment`. This implementation requires HTTPS discovery, authorization, token and JWKS endpoints on the issuer's host and port. Register the exact callback `http://localhost:8000/api/governance/oidc/callback` without a wildcard. Enter the same origin when using another port.

```sh
./venv/bin/python -m pip install 'PyJWT[crypto]>=2.13,<3'
./venv/bin/python -m dashboard.governance oidc https://id.example.org/realms/studio studio-public --origin http://localhost:8000
./venv/bin/python -m dashboard.governance link alex SUBJECT_FROM_PROVIDER
```

Obtain the stable subject for this issuer and client directly from your administrator. An existing enabled non-owner member and a one-to-one subject link are required. The provider cannot select the user's role. Locally provisioned accounts retain their local passwords. SCIM accounts have no local passwords.

1. Sign out and choose **Sign in with OpenID Connect** at the configured origin.
2. The browser sends the code to the callback in a same-origin POST. A browser-bound challenge expires in five minutes and can be used once. The server verifies the provider signature, issuer, single audience, authorized party when supplied, time claims and nonce. It discards provider tokens after sign-in.
3. Use `unlink alex` to remove a link or `oidc-off` to disable the integration. Reconfiguring or disabling the issuer clears every subject link and closes linked sessions. Changing a link closes that member's sessions. Local logout ends only the PureStudio session. Suspend a local account or send a SCIM suspension to revoke access immediately.

## Optional directory provisioning

Use a trusted local directory agent. Run `./venv/bin/python -m dashboard.governance scim` and enter a random base64url credential with at least 32 random bytes, 43–128 characters and no padding. Configure that same secret in the agent's protected credential store. PureStudio stores its digest. Run the command again to rotate it or use `scim-off` to revoke it. Revoking the agent leaves existing user accounts in place.

Use the loopback base `http://localhost:8000/scim/v2`, `Authorization: Bearer …` and `Content-Type: application/scim+json`. Browser cookies and Origin headers are rejected. Keep traffic on the trusted host. A remote cloud directory cannot directly reach this service.

| Request | Supported behavior |
|---|---|
| GET /ServiceProviderConfig | Discover the implemented subset |
| GET /Users | List directory accounts. Optional `userName eq "alex"` or `externalId eq "123"` filter, one-based startIndex and count up to 100 |
| POST /Users | Create an analyst with userName, optional externalId and optional boolean active |
| GET /Users/{id} | Retrieve one directory account |
| PATCH /Users/{id} | Apply SCIM PatchOp add or replace for boolean active |
| PUT /Users/{id} | Replace active while retaining the same userName and externalId |
| DELETE /Users/{id} | Remove a directory account, subject link, policy and sessions |

Example creation body

```json
{"schemas":["urn:ietf:params:scim:schemas:core:2.0:User"],"userName":"casey","externalId":"123","active":true}
```

Use a local username beginning with a letter, 2–40 characters, with lowercase letters, digits, dots, underscores or dashes. After provisioning, link the OIDC subject from Terminal. The directory cannot take over a local account, change roles, link subjects or provision administrators. Directory accounts can be analysts or reviewers. Either local or directory suspension blocks login. Groups, profile fields, password sync and bulk operations are outside this Users subset.

## Audit integrity

Run `./venv/bin/python -m dashboard.governance audit` or choose **Access log → Verify and download retained events** as owner. The browser shows the last 250 events. The verified JSON download covers up to 20,000 retained records and includes sequence numbers and HMAC tags. The server logs account actions, access denials, mutations and selected report reads using route templates. It excludes submitted credentials, provider tokens and request bodies.

On first access after upgrade, the existing log establishes a baseline. Subsequent records form an HMAC-SHA256 chain with a sealed head and a private key in `data/team-access/audit.key`. Back up the protected directory together with the database. If verification fails, preserve the files for investigation. Anyone with access to the OS account, signing key or full backups remains trusted. An attacker able to restore an entire older valid store can roll back the chain. Keep dated exports separately for comparison.

## Separate workspaces

```sh
./venv/bin/python -m dashboard.workspace init acme --port 8001
./venv/bin/python -m dashboard.workspace team acme add alex analyst
./venv/bin/python -m dashboard.workspace serve acme
```

Enter the new workspace owner's local password during initialization. If interrupted, finish with `./venv/bin/python -m dashboard.workspace team acme setup owner`. Open [the example workspace](http://localhost:8001/governance). Use a different name and unused port for each process. Run any team command through `dashboard.workspace team acme`, with the correct loopback origin for OIDC. Stop the foreground process with Control-C.

Each instance has a source snapshot, data folder, home, temporary files, configuration, session store, signing key, cookie name and background workers under `~/Library/Application Support/PureStudio/Workspaces/<name>/`. Parent secrets, queues and credentials are excluded. Configure the correct site and connections before scheduling work. Snapshots stay at their creation version. Back up the workspace and update its code separately when applying fixes.

This is application-level separation. The same OS account, local devices, host services and browser cookie domain remain shared. Use separate OS accounts or machines for mutually untrusted operators. Never expose the loopback dashboard on a public interface.
