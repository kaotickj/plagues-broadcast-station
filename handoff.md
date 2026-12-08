# Application continuity handoff

## Windows native private recognition storage

Added fixed-local-NTFS, handle-relative recognition draft and failed-recognition evidence I/O while retaining the existing Linux path. Reparse and hard-link targets fail closed. The separate data files use pinned ancestors, bounded opened-handle identity checks, protected ACLs for new entries, exclusive draft locking and flushed atomic same-directory commits. See [the security and validation boundary](docs/WINDOWS_RECOGNITION_STORAGE.md). No private failure evidence, timing claims or model files are in this commit.

Clean model-free Linux validation without owner evidence: 1,426 passed, 21 skipped, 2 private owner replays explicitly excluded, and 85 subtests passed. Three of the skips are new native-Windows tests that must run before a Windows release. Native Win32 behavior, including actual kernel locks, junction enforcement and atomic rename, has not been validated locally. No installation, deployment, GPU execution or academic result. AI assistance: ChatGPT.

## Make hosted model-free review checks portable

- Hosted Linux exposed one mock that depended on an installed Whisper tokenizer. The independent-review test now supplies its own minimal tokenizer and checks offline-only runtime arguments. No model is loaded or fetched.
- Hosted Windows exposed unconditional POSIX dependencies. Review memory diagnostics are optional, review receipts retain file flush and atomic replacement without requiring a POSIX directory descriptor, and review uses the platform's private nonblocking job lock. Linux installer/hotfix tests run only on their supported platform; Qwen and model-policy tests remain active.
- Clean source-only Linux run with an empty home: 1,413 passed, 18 optional local-evidence replays skipped, and 85 subtests passed. Fresh hosted Windows test/package validation is still required. No private fixtures are committed, and no GPU run or deployment was performed.

## Preserve word highlights during text-only lyric editing

- Based on the original application’s main revision `2b7240454f72066ece6a69a82a5974cd997cf69e`. Lyrics review and timing review remain separate; unchanged words keep supported timings, changed or ambiguous words stay visible without invented highlighting, and approval explicitly acknowledges remaining untimed words when required.
- Isolated offscreen Linux suite: 1,426 tests and 85 subtests passed. Verified revisions, explicit line timing, undo/redo and save/reopen. No new GPU run, package, deployment, new research result or academic synchronization submission. AI assistance: ChatGPT.
- Clean source-only build validation: 1,409 tests passed and 85 subtests passed, with 18 optional local evidence replays skipped. Generic approval and save preflight tests use synthetic fixtures; historical owner replays use only explicitly named local files. No private fixture is packaged or checked in.

## Reporting onboarding checkpoint (2026-11-27)

Added mandatory incremental reporting instructions in AGENTS.md at commit 7106a83564598cf6b9fdc1c5603432d254b849e7. This is documentation-only maintenance. No application code, runtime, research results or deployment changed. Prior application state is not certified by this checkpoint. Consult existing project records before substantive work; maintain this handoff after each meaningful increment. Keep restricted research evidence in authorized private records. Academic policy integration remains separately coordinated; no publication or deployment authorization is implied.
