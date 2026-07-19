# Changelog

All notable changes to the Pipecat x402 Payment Processor will be
documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] — 2026-07-19

### Added

- Initial release as a Pipecat community integration.
- `X402PaymentProcessor` — a `FrameProcessor` subclass that gates
  `LLMRunFrame` on x402 cryptocurrency payment.
- `PaymentConfig` data class with configurable amount, token, chain,
  recipient address, and optional session expiry.
- `PaymentState` enum (`UNPAID`, `PENDING`, `PAID`, `EXPIRED`).
- Per-session payment state tracking with manual `set_paid()` and
  `reset_session()` helpers.
- `PaymentChecker` async callback protocol for custom payment verification
  backends.
- Error handling: checker exceptions are caught and pushed upstream via
  `self.push_error()`.
- Foundational example (`examples/basic_usage.py`) with a mock payment
  gateway demonstrating blocked→paid→allowed flow.
- Full documentation, BSD-2-Clause license, and package metadata.
