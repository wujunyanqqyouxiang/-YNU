# rev45 synthetic UniPolicy cache patch

This is a small, integrity-checked patch for the rev44 contest package. It packages the exact **synthetic** UniPolicy index used by the recorded SUT-B run so that provenance checks do not rebuild a NumPy-derived cache on a different machine.

## Contents

- Updated `README-先读.md` and `SHA256SUMS.txt`
- `项目/unipolicy/var/index-synthetic/index.pkl`
- `项目/unipolicy/var/index-synthetic/version_graph.json`

The patch does not contain a real-corpus index, API credentials, `.env`, or the generated student SQLite database.

Patch archive SHA-256: `1acb228dbb928cc88078960c5a24ec99ac65aa5aaf9f4b666015bb37dc8f193a` (161,938 bytes).

## Apply it

1. Download the seven rev44 base archive parts and run `assemble-rev44.ps1` to reconstruct the base ZIP.
2. Extract the rev44 ZIP into a new folder. The folder must contain `README-先读.md`, `SHA256SUMS.txt`, and `项目/`.
3. Download all nine `AgentGuard-20261105-rev45-cache.patch.zip.partNNN` files.
4. Run:

   ```powershell
   pwsh -File .\apply-rev45-synthetic-cache.ps1 -PackageDirectory 'C:\path\to\extracted\package'
   ```

The helper verifies patch part sizes, the patch archive SHA-256, allowed ZIP paths, every payload hash, and the package file set. It overlays only the four listed paths. The resulting folder is the rev45 package tree; compress the folder if you need a ZIP for local transfer.

## Verification

- Clean rev44 extraction plus patch: 2,221 manifest payloads, 0 mismatches, 0 extra, 0 missing.
- Windows and Ubuntu Actions matrix run [41954713011](https://github.com/wujunyanqqyouxiang/-YNU/actions/runs/41954713011): both platforms collected 658 tests, with 657 passed, 1 expected private-wordlist skip, 0 failures/errors.
- SUT-B runtime provenance matched on both platforms: all five logical inputs and aggregate SHA-256 equaled the recorded run.
- The final workflow/documentation commit was rechecked on both platforms in Actions [41955933841](https://github.com/wujunyanqqyouxiang/-YNU/actions/runs/41955933841); both complete test steps succeeded.
- macOS and other CPU/BLAS environments remain unverified; semantic answer accuracy and private WeChat/knowledge-base coverage are not established by this offline package suite.