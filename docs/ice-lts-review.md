# ICE LTS conflict — 0.1.0-dev
Evidence: run 47656348007, artifact 15990767429. Verified all three index-stage blob hashes against pinned source contents. Reproduced one conflict using git merge-file --diff3.

OEM already moves first descriptor initialization above the early drop and resets first->type on out_drop, just like ACK. OEM omits ipv6_hopopt_jumbo_remove(skb); ACK retains it after initialization. The helper exists in OEM include/net/ipv6.h and is used by net/ipv6/ip6_offload.c. ACK delta also touches those IPv6 paths. Restoring this call after initialization preserves the upstream IPv6 handling and avoids using an uninitialized descriptor at out_drop. The precise one-hunk reconstruction matched ACK blob 0139c393980aa55459c9d2c010896173082e2600. This is a proposed audit-only resolution, not a source merge; reason for historical OEM omission and target build/runtime compatibility still require review.

Default audit remains fail-closed; explicitly opted-in trial verifies all three stage hashes, requires ICE as sole conflict, and validates the reconstructed blob. Original failure evidence is retained. No source commit/push, no version change, no release.
